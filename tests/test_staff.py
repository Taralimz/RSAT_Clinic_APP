"""All accounts and sites here are fictional."""
from io import StringIO

import pytest
from django.core.exceptions import PermissionDenied
from django.core.management import CommandError, call_command

from core.context import actor_context, site_scope
from core.models import AuditLog, Site, User, UserSite
from core.staff import (
    StaffError,
    add_staff,
    create_site,
    deactivate_staff,
    grant_role,
    revoke_role,
    set_site_status,
)

NEW_PASSWORD = "Harbor-Lantern-4821"


@pytest.fixture
def site_admin(member, site_a):
    return member("fictional_sa", site_a, "SA")


@pytest.fixture
def super_admin(member, site_a):
    return member("fictional_su", site_a, "SU")


def acting(user, site):
    class Both:
        def __enter__(self):
            self.actor = actor_context(user.pk)
            self.scope = site_scope({site.pk})
            self.actor.__enter__()
            self.scope.__enter__()

        def __exit__(self, *args):
            self.scope.__exit__(*args)
            self.actor.__exit__(*args)

    return Both()


def roles_of(user, site):
    return set(UserSite.objects.filter(user=user, site=site).values_list("role__code", flat=True))


def test_new_staff_gets_temporary_password(site_admin, site_a):
    with acting(site_admin, site_a):
        user, password = add_staff("fictional_new", site_a, ["REC"])
    assert user.check_password(password)
    assert user.must_change_password
    assert roles_of(user, site_a) == {"REC"}


def test_temporary_password_never_reaches_audit_log(site_admin, site_a):
    with acting(site_admin, site_a):
        _, password = add_staff("fictional_new", site_a, ["REC"])
    assert password not in str(list(AuditLog.objects.values()))


def test_existing_account_keeps_its_password(member, site_a, site_b):
    existing = member("fictional_existing", site_b, "REC")
    admin = member("fictional_sa", site_a, "SA")
    with acting(admin, site_a):
        user, password = add_staff("fictional_existing", site_a, ["CNS"])
    assert user == existing
    assert password is None
    assert roles_of(user, site_a) == {"CNS"}


def test_failed_grant_leaves_no_account_behind(site_admin, site_a):
    with acting(site_admin, site_a), pytest.raises(StaffError):
        add_staff("fictional_mt", site_a, ["MT"])
    assert not User.objects.filter(username="fictional_mt").exists()


def test_lab_confirmer_needs_license(site_admin, site_a):
    with acting(site_admin, site_a):
        user, _ = add_staff("fictional_mt", site_a, ["MT"], license_number="FICTION-010")
    assert roles_of(user, site_a) == {"MT"}


@pytest.mark.parametrize("role", ["SA", "SU"])
def test_site_admin_cannot_grant_admin_roles(role, member, site_a, site_admin):
    target = member("fictional_target", site_a, "REC")
    with acting(site_admin, site_a), pytest.raises(PermissionDenied):
        grant_role(target, site_a, role)


def test_site_admin_cannot_revoke_super_admin(site_admin, super_admin, site_a):
    with acting(site_admin, site_a), pytest.raises(PermissionDenied):
        revoke_role(super_admin, site_a, "SU")


def test_super_admin_can_grant_site_admin(member, super_admin, site_a):
    target = member("fictional_target", site_a, "REC")
    with acting(super_admin, site_a):
        grant_role(target, site_a, "SA")
    assert "SA" in roles_of(target, site_a)


def test_site_admin_cannot_give_self_a_service_role_to_see_pii(site_admin, site_a):
    with acting(site_admin, site_a), pytest.raises(PermissionDenied):
        grant_role(site_admin, site_a, "REC")


def test_admin_cannot_add_own_username_to_gain_roles(site_admin, site_a):
    with acting(site_admin, site_a), pytest.raises(PermissionDenied):
        add_staff("fictional_sa", site_a, ["REC"])


def test_cannot_manage_staff_at_another_site(member, site_admin, site_b):
    target = member("fictional_target", site_b, "REC")
    with acting(site_admin, site_b), pytest.raises(PermissionDenied):
        grant_role(target, site_b, "CNS")


@pytest.mark.parametrize("role", ["REC", "CNS", "LAB", "MT", "LNK", "MD", "ME", "RES", "FA"])
def test_ordinary_roles_cannot_add_staff(role, member, site_a):
    user = member("fictional_user", site_a, role)
    with acting(user, site_a), pytest.raises(PermissionDenied):
        add_staff("fictional_new", site_a, ["REC"])


def test_revoking_is_soft_and_audited(member, site_admin, site_a):
    target = member("fictional_target", site_a, "REC")
    with acting(site_admin, site_a):
        revoke_role(target, site_a, "REC")
    assert roles_of(target, site_a) == set()
    assert UserSite.all_objects.filter(user=target).exists()
    assert AuditLog.objects.filter(
        model_label="core.UserSite", action="delete", user=site_admin
    ).exists()


def test_super_admin_deactivates_account(member, super_admin, site_a):
    target = member("fictional_target", site_a, "REC")
    with acting(super_admin, site_a):
        deactivate_staff(target)
    target.refresh_from_db()
    assert not target.is_active
    entry = AuditLog.objects.filter(model_label="core.User", object_pk=str(target.pk)).last()
    assert entry.user == super_admin
    assert entry.changes["is_active"]["after"] is False


def test_site_admin_cannot_deactivate_account(member, site_admin, site_a):
    target = member("fictional_target", site_a, "REC")
    with acting(site_admin, site_a), pytest.raises(PermissionDenied):
        deactivate_staff(target)


def test_cannot_deactivate_self(super_admin, site_a):
    with acting(super_admin, site_a), pytest.raises(PermissionDenied):
        deactivate_staff(super_admin)


def test_creator_becomes_super_admin_of_new_site(super_admin, site_a):
    with acting(super_admin, site_a):
        site = create_site("TN", "สาขาสมมติใหม่")
    assert site.status == Site.Status.PREPARING
    assert roles_of(super_admin, site) == {"SU"}


def test_site_admin_cannot_create_site(site_admin, site_a):
    with acting(site_admin, site_a), pytest.raises(PermissionDenied):
        create_site("TN", "สาขาสมมติใหม่")


def staffed_site(member, super_admin, site_a):
    with acting(super_admin, site_a):
        return create_site("TN", "สาขาสมมติใหม่")


def test_site_cannot_open_without_lab_confirmer(member, super_admin, site_a):
    site = staffed_site(member, super_admin, site_a)
    with acting(super_admin, site_a), pytest.raises(StaffError):
        set_site_status(site, Site.Status.ACTIVE)


def test_site_cannot_open_with_only_one_lab_person(member, super_admin, site_a):
    site = staffed_site(member, super_admin, site_a)
    confirmer = member("fictional_mt", site, "MT")
    User.objects.filter(pk=confirmer.pk).update(license_number="FICTION-011")
    with acting(super_admin, site_a), pytest.raises(StaffError):
        set_site_status(site, Site.Status.ACTIVE)


def test_site_opens_with_confirmer_and_separate_reporter(member, super_admin, site_a):
    site = staffed_site(member, super_admin, site_a)
    confirmer = member("fictional_mt", site, "MT")
    User.objects.filter(pk=confirmer.pk).update(license_number="FICTION-012")
    member("fictional_lab", site, "LAB")
    with acting(super_admin, site_a):
        set_site_status(site, Site.Status.ACTIVE)
    site.refresh_from_db()
    assert site.status == Site.Status.ACTIVE


def test_bootstrap_creates_first_admin_once(db):
    output = StringIO()
    call_command(
        "bootstrap_admin",
        username="fictional_first",
        site_code="T0",
        site_name="สาขาสมมติแรก",
        stdout=output,
    )
    user = User.objects.get(username="fictional_first")
    assert user.must_change_password
    assert user.check_password(output.getvalue().rsplit(" ", 1)[1].strip())
    with pytest.raises(CommandError):
        call_command("bootstrap_admin", username="x", site_code="T1", site_name="y")


def test_temporary_password_must_be_replaced_before_2fa(client, site_admin, site_a):
    with acting(site_admin, site_a):
        _, password = add_staff("fictional_new", site_a, ["REC"])
    client.post("/login/", {"username": "fictional_new", "password": password})
    assert client.get("/").url == "/password/change/"
    assert client.get("/2fa/setup/").url == "/password/change/"
    assert client.get("/clients/").url == "/password/change/"

    response = client.post(
        "/password/change/",
        {
            "old_password": password,
            "new_password1": NEW_PASSWORD,
            "new_password2": NEW_PASSWORD,
        },
    )
    assert response.status_code == 302, response.context["form"].errors
    assert client.get("/").url == "/2fa/setup/"
    assert not User.objects.get(username="fictional_new").must_change_password


def test_staff_pages_are_forbidden_to_ordinary_roles(member, site_a, login_as):
    client = login_as(member("fictional_user", site_a, "CNS"))
    assert client.get("/staff/").status_code == 403
    assert client.get("/staff/new/").status_code == 403
    assert client.get("/sites/").status_code == 403


def test_site_admin_adds_staff_through_page(login_as, site_admin, site_a):
    client = login_as(site_admin)
    response = client.post("/staff/new/", {"username": "fictional_web", "roles": ["REC"]})
    assert response.context["password"]
    assert b"fictional_web" in client.get("/staff/").content


def test_staff_page_hides_people_from_other_sites(member, login_as, site_admin, site_b):
    outsider = member("fictional_outsider", site_b, "REC")
    client = login_as(site_admin)
    assert b"fictional_outsider" not in client.get("/staff/").content
    assert client.get(f"/staff/{outsider.pk}/").status_code == 404


def test_blocked_grant_through_page_is_forbidden(member, login_as, site_admin, site_a):
    target = member("fictional_target", site_a, "REC")
    client = login_as(site_admin)
    response = client.post(f"/staff/{target.pk}/", {"action": "grant", "role": "SU"})
    assert response.status_code == 403


def test_user_at_two_sites_must_choose_and_cannot_forge_choice(member, login_as, site_a, site_b):
    user = member("fictional_user", site_a, "CNS")
    member("fictional_user", site_b, "CNS")
    other = Site.objects.create(code="TX", name="สาขาอื่น", status=Site.Status.ACTIVE)
    client = login_as(user)
    assert client.get("/clients/").url == "/site/select/"
    assert client.post("/site/select/", {"site": other.pk}).status_code == 403
    client.post("/site/select/", {"site": site_a.pk})
    assert client.get("/clients/").status_code == 200


def test_user_with_no_site_sees_explanation(login_as, db):
    user = User.objects.create_user("fictional_nosite", password="fictional-pass-11")
    assert login_as(user).get("/clients/").status_code == 403
