"""Per-request state: who is acting, from where, and which sites they may touch."""
from contextlib import contextmanager
from contextvars import ContextVar

_actor_id = ContextVar("actor_id", default=None)
_ip_address = ContextVar("ip_address", default=None)
_site_ids = ContextVar("site_ids", default=None)


class SiteScopeRequired(RuntimeError):
    """Service data was accessed with no site scope set. Fails closed."""


def get_actor_id():
    return _actor_id.get()


def get_ip_address():
    return _ip_address.get()


def current_site_ids():
    site_ids = _site_ids.get()
    if site_ids is None:
        raise SiteScopeRequired("No site scope is set for this operation")
    return site_ids


@contextmanager
def site_scope(site_ids):
    token = _site_ids.set(frozenset(site_ids))
    try:
        yield
    finally:
        _site_ids.reset(token)


@contextmanager
def actor_context(actor_id, ip_address=None):
    actor_token = _actor_id.set(actor_id)
    ip_token = _ip_address.set(ip_address)
    try:
        yield
    finally:
        _actor_id.reset(actor_token)
        _ip_address.reset(ip_token)
