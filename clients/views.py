from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from clients.forms import ClientRegistrationForm
from clients.models import Client
from clients.services import (
    UnconfirmedMatches,
    can_reveal_pii,
    find_matches,
    link_existing_client,
    nickname_visible_ids,
    register_client,
    reveal_pii,
    viewable_clients,
)
from core.current_site import site_required
from core.permissions import FULL, Perm, require_site_permission, site_levels
from visits.services import open_sessions, unfinished_visit
from visits.views import visit_sources

PAGE_SIZE = 50


@site_required
def client_list(request):
    query = request.GET.get("q", "").strip()
    clients = viewable_clients()
    if query:
        clients = clients.filter(uic__istartswith=query)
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


@site_required
def client_detail(request, client_id):
    client = _viewable_client(client_id)
    context = {
        "client": client,
        "nickname": client.nickname if client.pk in nickname_visible_ids([client.pk]) else "",
        "can_reveal": can_reveal_pii(),
    }
    if site_levels(Perm.QUEUE_MANAGE).get(request.site.pk) == FULL:
        context.update(
            can_start_visit=True,
            sessions=open_sessions(request.site),
            sources=visit_sources(),
            unfinished=unfinished_visit(client.pk),
        )
    return render(request, "clients/detail.html", context)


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
