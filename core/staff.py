"""Staff and site administration. Every action is permission checked and audited."""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils.crypto import get_random_string

from core.context import get_actor_id
from core.models import Role, Site, User, UserSite
from core.permissions import Perm, has_permission_at_any_site, require_site_permission

SUPER_ADMIN = "SU"
ADMIN_ROLES = {"SA", SUPER_ADMIN}
LAB_CONFIRMER = "MT"
LAB_REPORTERS = {"LAB", LAB_CONFIRMER}
TEMP_PASSWORD_LENGTH = 16


class StaffError(Exception):
    """A rule was broken. The message is Thai text safe to show to the user."""


def _is_super_admin_at(site_id):
    return UserSite.objects.filter(
        user_id=get_actor_id(), site_id=site_id, role__code=SUPER_ADMIN
    ).exists()


def _check_role_change(target, site, role_code):
    """Admins cannot change their own roles, or grant anything above their level."""
    require_site_permission(Perm.USER_MANAGE, site.pk)
    if target.pk == get_actor_id():
        raise PermissionDenied("Administrators cannot change their own roles")
    if role_code in ADMIN_ROLES and not _is_super_admin_at(site.pk):
        raise PermissionDenied("Only a Super admin can change administrator roles")


def grant_role(target, site, role_code):
    _check_role_change(target, site, role_code)
    if role_code == LAB_CONFIRMER and not target.license_number:
        raise StaffError("ผู้ยืนยันผล Lab ต้องมีเลขใบอนุญาตประกอบวิชาชีพ")
    role = Role.objects.get(code=role_code)
    membership, _ = UserSite.objects.get_or_create(user=target, site=site, role=role)
    return membership


def revoke_role(target, site, role_code):
    _check_role_change(target, site, role_code)
    for membership in UserSite.objects.filter(user=target, site=site, role__code=role_code):
        membership.delete()


def issue_temporary_password(user):
    """Set a one-time password. The user must replace it before setting up 2FA."""
    password = get_random_string(TEMP_PASSWORD_LENGTH)
    user.set_password(password)
    user.must_change_password = True
    user.save()
    return password


def add_staff(username, site, role_codes, first_name="", last_name="", license_number=""):
    """Create an account, or add an existing one to this site.

    Returns the user and a temporary password, which is None for an existing account.
    """
    require_site_permission(Perm.USER_MANAGE, site.pk)
    username = username.strip()
    with transaction.atomic():
        user = User.objects.filter(username=username).first()
        password = None
        if user is None:
            user = User(
                username=username,
                first_name=first_name,
                last_name=last_name,
                license_number=license_number,
            )
            password = issue_temporary_password(user)
        for role_code in role_codes:
            grant_role(user, site, role_code)
    return user, password


def deactivate_staff(target):
    """Close an account at every site. Only a Super admin at a shared site can do this."""
    if target.pk == get_actor_id():
        raise PermissionDenied("Administrators cannot deactivate themselves")
    site_ids = UserSite.objects.filter(user=target).values_list("site_id", flat=True)
    if not any(_is_super_admin_at(site_id) for site_id in site_ids):
        raise PermissionDenied("Only a Super admin at a shared site can deactivate staff")
    target.is_active = False
    target.save()


def create_site(code, name, address="", license_number="", nhso_code=""):
    """Open a site in preparation. The creator becomes its Super admin."""
    if not has_permission_at_any_site(Perm.SYSTEM_MANAGE):
        raise PermissionDenied("Missing permission: system.manage")
    with transaction.atomic():
        site = Site.objects.create(
            code=code.strip(),
            name=name.strip(),
            address=address,
            license_number=license_number,
            nhso_code=nhso_code,
        )
        role = Role.objects.get(code=SUPER_ADMIN)
        UserSite.objects.create(user_id=get_actor_id(), site=site, role=role)
    return site


def managed_sites():
    """Sites the actor is Super admin of, including suspended and closed ones."""
    return Site.objects.filter(
        user_roles__user_id=get_actor_id(),
        user_roles__role__code=SUPER_ADMIN,
        user_roles__deleted_at__isnull=True,
    ).order_by("code")


def _check_ready_to_open(site):
    members = UserSite.objects.filter(site=site)
    confirmers = set(
        members.filter(role__code=LAB_CONFIRMER)
        .exclude(user__license_number="")
        .values_list("user_id", flat=True)
    )
    reporters = set(
        members.filter(role__code__in=LAB_REPORTERS).values_list("user_id", flat=True)
    )
    if not confirmers:
        raise StaffError("ต้องมีผู้ยืนยันผล Lab ที่มีเลขใบอนุญาตอย่างน้อย 1 คน")
    if len(confirmers | reporters) < 2:
        raise StaffError("ต้องมีผู้รายงานผล Lab อีกคน เพราะผู้ยืนยันต้องเป็นคนละคน")


def set_site_status(site, status):
    if not _is_super_admin_at(site.pk):
        raise PermissionDenied("Only this site's Super admin can change its status")
    if status == Site.Status.ACTIVE:
        _check_ready_to_open(site)
    site.status = status
    site.save()
