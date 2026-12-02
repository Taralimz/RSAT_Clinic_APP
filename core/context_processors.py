from core.permissions import FULL, Perm, has_permission_at_any_site, site_levels


def nav(request):
    """Menu visibility only. Permissions are enforced in services, not here."""
    if not request.user.is_authenticated:
        return {}
    return {
        "nav": {
            "clients": bool(
                site_levels(Perm.CLIENT_LIST) or site_levels(Perm.CLIENT_LIST_UIC_ONLY)
            ),
            "register": bool(site_levels(Perm.CLIENT_REGISTER)),
            "queue": bool(site_levels(Perm.QUEUE_MANAGE)),
            "lab": bool(site_levels(Perm.LAB_REPORT) or site_levels(Perm.LAB_CONFIRM)),
            "referrals": bool(site_levels(Perm.LINKAGE_MANAGE)),
            "facilities": FULL in site_levels(Perm.SITE_SETTINGS).values(),
            "staff": bool(site_levels(Perm.USER_MANAGE)),
            "sites": has_permission_at_any_site(Perm.SYSTEM_MANAGE),
        }
    }
