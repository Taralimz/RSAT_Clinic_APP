from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from clients.forms import ClientRegistrationForm
from clients.models import Client
from clients.services import (
    ClientDataError,
    UnconfirmedMatches,
    clients_with_identifier,
    find_matches,
    link_existing_client,
    nickname_visible_ids,
    register_client,
    reveal_pii,
    set_identifier,
    set_insurance_right,
    viewable_clients,
)
from core.current_site import site_required
from core.permissions import Perm, require_site_permission

PAGE_SIZE = 50


@site_required
def client_list(request):
    query = request.GET.get("q", "").strip()
    clients = viewable_clients()
    if query:
        # UIC prefix, or an exact identifier (HN) issued by the current site.
        clients = clients.filter(
            Q(uic__istartswith=query) | Q(pk__in=clients_with_identifier(request.site, query))
        )
    page = Paginator(clients.order_by("-pk"), PAGE_SIZE).get_page(request.GET.get("page"))
    named = nickname_visible_ids([client.pk for client in page])
    rows = [(client, client.nickname if client.pk in named else "") for client in page]
    return render(request, "clients/list.html", {"rows": rows, "page": page, "query": query})


def _posted_ids(request, name):
    values = request.POST.getlist(name)
    if not all(value.isdigit() for value in values):
        raise Http404
    return [int(value) for value in values]


@never_cache
@site_required
@require_http_methods(["GET", "POST"])
def client_new(request):
    """Check for duplicates first. Staff then choose: same person, or all different."""
    site = request.site
    require_site_permission(Perm.CLIENT_REGISTER, site.pk)
    form = ClientRegistrationForm(request.POST or None)
    matches = []
    if request.method == "POST" and form.is_valid():
        identity = form.to_identity()
        same = _posted_ids(request, "same_client")
        confirmed_distinct = "confirm_distinct" in request.POST
        if same:
            client = link_existing_client(identity, same[0], site)
            return redirect("client_detail", client_id=client.pk)
        matches = [] if confirmed_distinct else find_matches(identity)
        if not matches:
            distinct = _posted_ids(request, "distinct")
            try:
                client = register_client(identity, site, distinct_from=distinct)
            except UnconfirmedMatches:
                matches = find_matches(identity)
            else:
                return redirect("client_detail", client_id=client.pk)
    return render(request, "clients/new.html", {"form": form, "matches": matches})


def _viewable_client(client_id):
    client = viewable_clients().filter(pk=client_id).first()
    if client is None:
        raise Http404
    return client


@never_cache
@site_required
@require_POST
def client_reveal(request, client_id):
    """POST only, so links, prefetching and browser history cannot open PII."""
    try:
        pii = reveal_pii(client_id, reason=request.POST.get("reason", "").strip()[:200])
    except Client.DoesNotExist:
        raise Http404 from None
    return render(request, "clients/pii.html", {"client_id": client_id, "pii": pii})


@site_required
@require_POST
def client_identifier(request, client_id):
    try:
        set_identifier(
            client_id,
            request.site,
            request.POST.get("kind", ""),
            request.POST.get("value", "")[:50],
        )
    except Client.DoesNotExist:
        raise Http404 from None
    except ClientDataError as problem:
        messages.error(request, str(problem))
    else:
        messages.info(request, "บันทึกตัวระบุแล้ว")
    return redirect("client_detail", client_id=client_id)


@site_required
@require_POST
def client_insurance(request, client_id):
    try:
        set_insurance_right(client_id, request.site, request.POST.get("insurance_right", "")[:50])
    except (Client.DoesNotExist, PermissionDenied):
        raise Http404 from None
    except ClientDataError as problem:
        messages.error(request, str(problem))
    return redirect("client_detail", client_id=client_id)
