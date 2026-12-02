"""Registry of service modules (docs/architecture.md section 4).

A module is usable at a site only when all three hold:
1. its code registered a ModuleSpec here (from its AppConfig.ready),
2. its service_module row is active, and
3. the site has an active site_service_module row.

Core and shared apps talk to modules only through this registry and core.events.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from django.core.exceptions import PermissionDenied

from core.models import ServiceModule, SiteServiceModule
from core.context import get_actor_id
from core.permissions import (
    ASSIGNED,
    FULL,
    Perm,
    has_permission_at_any_site,
    require_site_permission,
    site_levels,
)


@dataclass(frozen=True)
class ModuleSpec:
    code: str
    # Permission a user needs at the site to add or run this service.
    record_permission: Perm
    # Called inside the transaction after a service record is created.
    on_start: Optional[Callable] = None
    # Called before the encounter finishes, as before_close(record, note). Raises an
    # error with a Thai message to block, or returns True when something is still
    # pending and the note explains it.
    before_close: Optional[Callable] = None
    # Ordered steps as ((code, Thai label), ...). A new record starts at the first.
    steps: tuple = ()
    # Called as check_step(record, target) before moving to a step. Raises an error
    # with a Thai message to block the move.
    check_step: Optional[Callable] = None
    # Page for each step on the queue board: {step: (button label, url name)}.
    # The URL takes the encounter id.
    step_links: dict = field(default_factory=dict)
    # Step at which the lab collects specimens for this module's orders.
    specimen_step: str = ""
    # Steps that may stay open after the service session closes (waiting for results).
    steps_after_session: frozenset = frozenset()
    # Client 360 hooks, called only for viewers allowed to see this module (D77):
    # panel(client, site_id) -> Panel, timeline(client, site_id) -> [TimelineItem].
    panel: Optional[Callable] = None
    timeline: Optional[Callable] = None

    def __hash__(self):
        return hash(self.code)

    def step_codes(self):
        return [code for code, _ in self.steps]

    def step_label(self, code):
        return dict(self.steps).get(code, code)

    def next_step(self, code):
        codes = self.step_codes()
        if code not in codes or code == codes[-1]:
            return None
        return codes[codes.index(code) + 1]


@dataclass(frozen=True)
class Alert:
    text: str
    url: str = ""


@dataclass(frozen=True)
class Panel:
    """A module's summary on the Client 360 page: (label, value) lines and alerts."""

    lines: tuple = ()
    alerts: tuple = ()
    links: tuple = ()  # ((label, url), ...)


@dataclass(frozen=True)
class TimelineItem:
    at: datetime
    title: str
    detail: str = ""
    url: str = ""


_REGISTRY: dict[str, ModuleSpec] = {}


def register(spec):
    existing = _REGISTRY.get(spec.code)
    if existing is not None and existing != spec:
        raise ValueError(f"Module {spec.code} is already registered")
    _REGISTRY[spec.code] = spec


def unregister(code):
    """For tests only."""
    _REGISTRY.pop(code, None)


def get_spec(code):
    return _REGISTRY.get(code)


def registered_codes():
    return frozenset(_REGISTRY)


def available_modules(site_id):
    """Modules this site offers, with registered code and an active catalog row."""
    enabled = SiteServiceModule.objects.filter(site_id=site_id).values("module_id")
    return ServiceModule.objects.filter(
        pk__in=enabled, is_active=True, code__in=registered_codes()
    )


def usable_modules(site_id):
    """Available modules the actor may record at this site."""
    return [
        module
        for module in available_modules(site_id).order_by("sort_order", "pk")
        if site_levels(_REGISTRY[module.code].record_permission).get(site_id) is not None
    ]


def viewable_modules(site_id, client_id):
    """Modules whose Client 360 sections this viewer may see for this client (D77).

    The viewer needs the module's record permission at the site. ASSIGNED level
    counts only for clients assigned to the viewer there. Highly sensitive modules
    need FULL level.
    """
    from clients.models import ClientAssignment

    allowed = []
    for module in available_modules(site_id).order_by("sort_order", "pk"):
        level = site_levels(_REGISTRY[module.code].record_permission).get(site_id)
        if level == FULL:
            allowed.append(module)
        elif (
            level == ASSIGNED
            and module.sensitivity != ServiceModule.Sensitivity.HIGH
            and ClientAssignment.objects.filter(
                client_id=client_id, site_id=site_id, user_id=get_actor_id()
            ).exists()
        ):
            allowed.append(module)
    return allowed


def require_module(site_id, code, *, full=True):
    """The module and its spec, if the site offers it and the actor may use it.

    full=False also lets ASSIGNED-level staff through; callers must then limit
    the records to their assigned clients.
    """
    module = available_modules(site_id).filter(code=code).first()
    if module is None:
        raise PermissionDenied(f"Service module {code} is not available at this site")
    spec = _REGISTRY[code]
    if full:
        require_site_permission(spec.record_permission, site_id)
    elif site_levels(spec.record_permission).get(site_id) is None:
        raise PermissionDenied(f"Missing permission: {spec.record_permission}")
    return module, spec


# Configuration


def save_service_module(*, code, name, kind, sensitivity, is_active=True, module=None):
    """Super admin keeps the central catalog. Codes never change once created."""
    if not has_permission_at_any_site(Perm.SYSTEM_MANAGE):
        raise PermissionDenied("Missing permission: system.manage")
    if not code.strip() or not name.strip():
        raise ValueError("Code and name are required")
    if kind not in ServiceModule.Kind.values or sensitivity not in ServiceModule.Sensitivity.values:
        raise ValueError("Unknown kind or sensitivity")
    if module is None:
        module = ServiceModule(code=code.strip(), kind=kind)
    elif module.kind != kind:
        # Existing records and episodes depend on the kind.
        raise ValueError("Kind cannot change after creation")
    module.name = name.strip()
    module.sensitivity = sensitivity
    module.is_active = is_active
    module.save()
    return module


def set_site_module(site, module, enabled):
    """Site admin turns a catalog module on or off for their own site."""
    require_site_permission(Perm.SITE_SETTINGS, site.pk)
    link = SiteServiceModule.objects.filter(site=site, module=module).first()
    if enabled and link is None:
        if not module.is_active:
            raise ValueError("Module is not active in the catalog")
        SiteServiceModule.objects.create(site=site, module=module)
    elif not enabled and link is not None:
        link.delete()
