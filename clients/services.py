"""Client registration, duplicate checks and PII access.

Cross-site lookups happen only here. Other sites learn just enough to confirm
identity (UIC, nickname, home site), and every such lookup is audited.
"""
import re
from dataclasses import dataclass
from datetime import date
from typing import Optional

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q

from clients.models import Client, ClientAssignment, ClientPII, ClientSite
from clients.uic import (
    candidate_uics,
    first_available_uic,
    generate_separate_code,
    name_letters,
)
from core import audit
from core.context import get_actor_id, site_scope
from core.crypto import keyed_hash
from core.fields import Sealed
from core.models import UserSite
from core.permissions import (
    ASSIGNED,
    FULL,
    Perm,
    require_any_site_permission,
    require_site_permission,
    site_levels,
)

VIEW_MATCH = "view_match"
PII_DENIED = "pii_denied"
LAYER_UIC = 1
LAYER_NATIONAL_ID = 2
LAYER_NAME_OR_PHONE = 3
MAX_UIC_ATTEMPTS = 3


class UnconfirmedMatches(Exception):
    """Possible duplicates exist that staff have not ruled out."""

    def __init__(self, client_ids):
        super().__init__("Possible duplicates must be reviewed before saving")
        self.client_ids = client_ids


@dataclass(frozen=True)
class ClientIdentity:
    first_name: str = ""
    last_name: str = ""
    nickname: str = ""
    national_id: str = ""
    phone: str = ""
    line_id: str = ""
    address: str = ""
    birth_date: Optional[date] = None
    sex_at_birth: str = ""
    gender_identity: str = ""
    nationality: str = ""


@dataclass(frozen=True)
class ClientMatch:
    client_id: int
    uic: str
    layer: int
    nickname: str
    home_site_name: str


def _digits(value):
    return re.sub(r"\D", "", value)


def _normalized_phone(phone):
    digits = _digits(phone)
    return f"0{digits[2:]}" if digits.startswith("66") else digits


def _identity_hashes(identity):
    national_id = _digits(identity.national_id)
    phone = _normalized_phone(identity.phone)
    first = "".join(name_letters(identity.first_name))
    last = "".join(name_letters(identity.last_name))
    birth = identity.birth_date.isoformat() if identity.birth_date else ""
    return {
        "national_id_hash": keyed_hash("national_id", national_id) if national_id else "",
        "name_birth_hash": (
            keyed_hash("name_birth", f"{first}|{last}|{birth}")
            if first and last and birth
            else ""
        ),
        "phone_birth_hash": (
            keyed_hash("phone_birth", f"{phone}|{birth}") if phone and birth else ""
        ),
    }


def _candidates(identity):
    return candidate_uics(identity.first_name, identity.last_name, identity.birth_date)


def _match_layers(identity):
    hashes = _identity_hashes(identity)
    layers = {}
    uics = _candidates(identity)
    if uics:
        for client_id in Client.all_sites.filter(uic__in=uics).values_list("pk", flat=True):
            layers.setdefault(client_id, LAYER_UIC)
    if hashes["national_id_hash"]:
        same_id = ClientPII.all_sites.filter(national_id_hash=hashes["national_id_hash"])
        for client_id in same_id.values_list("client_id", flat=True):
            layers.setdefault(client_id, LAYER_NATIONAL_ID)
    similar = Q(pk__in=[])
    if hashes["name_birth_hash"]:
        similar |= Q(name_birth_hash=hashes["name_birth_hash"])
    if hashes["phone_birth_hash"]:
        similar |= Q(phone_birth_hash=hashes["phone_birth_hash"])
    for client_id in ClientPII.all_sites.filter(similar).values_list("client_id", flat=True):
        layers.setdefault(client_id, LAYER_NAME_OR_PHONE)
    return layers


def find_matches(identity):
    """Possible duplicates across all sites. A match never proves the same person."""
    require_any_site_permission(Perm.CLIENT_REGISTER)
    layers = _match_layers(identity)
    clients = Client.all_sites.filter(pk__in=layers).select_related("site")
    matches = []
    with transaction.atomic():
        for client in clients:
            audit.log_access(client, action=VIEW_MATCH)
            matches.append(
                ClientMatch(
                    client_id=client.pk,
                    uic=client.uic,
                    layer=layers[client.pk],
                    nickname=client.nickname,
                    home_site_name=client.site.name,
                )
            )
    return sorted(matches, key=lambda match: (match.layer, match.client_id))


def _assign_uic(identity):
    candidates = _candidates(identity)
    taken = set(
        Client.all_sites_with_deleted.filter(uic__in=candidates).values_list("uic", flat=True)
    )
    return first_available_uic(candidates, taken) or generate_separate_code()


def _apply_pii(pii, identity):
    pii.first_name = identity.first_name
    pii.last_name = identity.last_name
    pii.national_id = _digits(identity.national_id)
    pii.phone = _normalized_phone(identity.phone)
    pii.line_id = identity.line_id
    pii.address = identity.address
    pii.birth_date = identity.birth_date.isoformat() if identity.birth_date else None
    for name, value in _identity_hashes(identity).items():
        setattr(pii, name, value)


def _apply_client(client, identity):
    client.nickname = identity.nickname
    client.birth_year = identity.birth_date.year if identity.birth_date else None
    client.sex_at_birth = identity.sex_at_birth
    client.gender_identity = identity.gender_identity
    client.nationality = identity.nationality


def _create_client(identity, site):
    client = Client(site=site, uic=_assign_uic(identity))
    _apply_client(client, identity)
    client.save()
    pii = ClientPII(site=site, client=client)
    _apply_pii(pii, identity)
    pii.save()
    return client


def register_client(identity, site, distinct_from=()):
    """Create a client. Every possible match must first be ruled out by staff."""
    require_site_permission(Perm.CLIENT_REGISTER, site.pk)
    unresolved = {match.client_id for match in find_matches(identity)} - set(distinct_from)
    if unresolved:
        raise UnconfirmedMatches(unresolved)
    for attempt in range(MAX_UIC_ATTEMPTS):
        try:
            with transaction.atomic():
                return _create_client(identity, site)
        except IntegrityError:
            # Another registration took the same UIC at the same moment.
            if attempt == MAX_UIC_ATTEMPTS - 1:
                raise


def link_existing_client(identity, client_id, site):
    """Use an existing client at this site after staff confirm it is the same person.

    The client must match the identity entered, so an ID alone grants no access.
    """
    require_site_permission(Perm.CLIENT_LINK, site.pk)
    if client_id not in _match_layers(identity):
        raise PermissionDenied("This client does not match the details entered")
    client = Client.all_sites.get(pk=client_id)
    if client.site_id != site.pk:
        ClientSite.objects.get_or_create(client=client, site=site)
    return client


def update_client_identity(client_id, identity):
    """Correct details at the client's home site. The UIC never changes."""
    client = Client.objects.get(pk=client_id)
    require_site_permission(Perm.CLIENT_EDIT, client.site_id)
    pii = ClientPII.objects.get(client=client)
    with transaction.atomic():
        _apply_client(client, identity)
        client.save()
        _apply_pii(pii, identity)
        pii.save()
    return client


def _sites_at_level(levels, wanted):
    return {site_id for site_id, level in levels.items() if level == wanted}


def viewable_clients():
    """Clients the actor may list. Linkage staff get only their assigned clients."""
    named = site_levels(Perm.CLIENT_LIST)
    uic_only = site_levels(Perm.CLIENT_LIST_UIC_ONLY)
    if not named and not uic_only:
        raise PermissionDenied("Missing permission: client.list")
    full = _sites_at_level(named, FULL) | _sites_at_level(uic_only, FULL)
    assigned = _sites_at_level(named, ASSIGNED) - full
    with site_scope(full | assigned):
        visible = Q(pk__in=Client.objects.filter(site_id__in=full).values("pk"))
        if full:
            visible |= Q(pk__in=ClientSite.objects.filter(site_id__in=full).values("client_id"))
        if assigned:
            visible |= Q(
                pk__in=ClientAssignment.objects.filter(
                    user_id=get_actor_id(), site_id__in=assigned
                ).values("client_id")
            )
        return Client.objects.filter(visible)


def nickname_visible_ids(client_ids):
    """Which of these clients the actor may see by nickname. Lab-only sites may not."""
    levels = site_levels(Perm.CLIENT_LIST)
    if not levels:
        return set()
    with site_scope(levels):
        clients = viewable_clients().filter(pk__in=client_ids)
        return set(clients.values_list("pk", flat=True))


def can_reveal_pii():
    return bool(site_levels(Perm.PII_REVEAL))


def assign_client(client_id, user, site):
    """Give a staff member at this site access to a client as assigned work."""
    require_site_permission(Perm.LINKAGE_MANAGE, site.pk)
    client = Client.objects.get(pk=client_id)
    if not UserSite.objects.filter(user=user, site=site).exists():
        raise PermissionDenied("The assignee does not work at this site")
    assignment, _ = ClientAssignment.objects.get_or_create(client=client, user=user, site=site)
    return assignment


def _client_for_reveal(client_id):
    """The client, reached only through sites where the actor may reveal PII."""
    levels = site_levels(Perm.PII_REVEAL)
    full = {site_id for site_id, level in levels.items() if level == FULL}
    assigned = set(levels) - full
    with site_scope(full):
        client = Client.objects.filter(pk=client_id).first()
    if client is None and assigned:
        with site_scope(assigned):
            client = Client.objects.filter(
                pk=client_id,
                assignments__user_id=get_actor_id(),
                assignments__site_id__in=assigned,
                assignments__deleted_at__isnull=True,
            ).first()
    return client, bool(levels)


def reveal_pii(client_id, reason=""):
    """Decrypt PII for a client the actor may access. The audit entry is written first."""
    client, has_permission = _client_for_reveal(client_id)
    if client is None:
        audit.record(PII_DENIED, model_label="clients.Client", object_pk=client_id)
        if not has_permission:
            raise PermissionDenied("Missing permission: pii.reveal")
        raise Client.DoesNotExist("Client is not accessible")
    pii = ClientPII.all_sites.get(client=client)
    audit.log_access(pii, detail=reason)
    return {
        name: value.reveal() if isinstance(value, Sealed) else value
        for name, value in ((name, getattr(pii, name)) for name in ClientPII.ENCRYPTED_FIELDS)
    }
