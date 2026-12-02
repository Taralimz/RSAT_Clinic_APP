"""Domain events between modules (docs/architecture.md section 5).

publish() writes the event to domain_event and runs every handler in the caller's
transaction. If a handler fails, the whole change rolls back, so no half-done work.
Payloads carry ids and codes only. PII must never go into an event.
"""
from collections import defaultdict

from django.db import transaction

from core.models import DomainEvent

_HANDLERS = defaultdict(list)
_SCALARS = (str, int, bool, type(None))


def subscribe(name, handler):
    if handler not in _HANDLERS[name]:
        _HANDLERS[name].append(handler)


def unsubscribe(name, handler):
    """For tests only."""
    if handler in _HANDLERS[name]:
        _HANDLERS[name].remove(handler)


def _check_payload(payload):
    for key, value in payload.items():
        if not isinstance(key, str) or not isinstance(value, _SCALARS):
            raise ValueError("Event payload must be a flat map of ids and codes")


def publish(name, *, site_id, **payload):
    _check_payload(payload)
    with transaction.atomic():
        event = DomainEvent.objects.create(site_id=site_id, name=name, payload=payload)
        for handler in list(_HANDLERS[name]):
            handler(event)
    return event
