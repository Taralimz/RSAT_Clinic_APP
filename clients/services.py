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

from clients.models import Client, ClientPII, ClientSite
from clients.uic import (
    candidate_uics,
    first_available_uic,
    generate_separate_code,
    name_letters,
)
from core import audit
from core.crypto import keyed_hash
from core.fields import Sealed

VIEW_MATCH = "view_match"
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
    if client_id not in _match_layers(identity):
        raise PermissionDenied("This client does not match the details entered")
    client = Client.all_sites.get(pk=client_id)
    if client.site_id != site.pk:
        ClientSite.objects.get_or_create(client=client, site=site)
    return client


def update_client_identity(client_id, identity):
    """Correct details at the client's home site. The UIC never changes."""
    client = Client.objects.get(pk=client_id)
    pii = ClientPII.objects.filter(client=client).first()
    if pii is None:
        raise PermissionDenied("Only the home site can change client details")
    with transaction.atomic():
        _apply_client(client, identity)
        client.save()
        _apply_pii(pii, identity)
        pii.save()
    return client


def reveal_pii(client_id, reason=""):
    """Decrypt PII for a client this site may access. The audit entry is written first."""
    client = Client.objects.get(pk=client_id)
    pii = ClientPII.all_sites.get(client=client)
    audit.log_access(pii, detail=reason)
    return {
        name: value.reveal() if isinstance(value, Sealed) else value
        for name, value in ((name, getattr(pii, name)) for name in ClientPII.ENCRYPTED_FIELDS)
    }
