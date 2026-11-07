"""All people, numbers and dates here are fictional."""
from datetime import date

import pytest

from clients.models import Client
from clients.services import ClientIdentity, assign_client, register_client
from core.context import actor_context, site_scope
from core.models import AuditLog

FORM = {
    "first_name": "กมล",
    "last_name": "รักดี",
    "nickname": "ก้อน",
    "birth_day": "5",
    "birth_month": "3",
    "birth_year_be": "2543",
    "phone": "0800000001",
    "sex_at_birth": "male",
    "gender_identity": "non_binary",
}
PERSON = ClientIdentity(
    first_name="กมล", last_name="รักดี", nickname="ก้อน", birth_date=date(2000, 3, 5)
)


@pytest.fixture
def reception(member, site_a):
    return member("fictional_rec", site_a, "REC")


@pytest.fixture
def client_a(reception, site_a):
    with actor_context(reception.pk), site_scope({site_a.pk}):
        return register_client(PERSON, site_a)


def all_clients():
    return Client._base_manager.all()


def test_register_without_duplicates_creates_client(login_as, reception):
    response = login_as(reception).post("/clients/new/", FORM)
    client = all_clients().get()
    assert client.uic == "กร050343"
    assert client.gender_identity == "non_binary"
    assert response.url == f"/clients/{client.pk}/"


def test_redirect_carries_no_personal_data(login_as, reception):
    response = login_as(reception).post("/clients/new/", FORM)
    assert "กมล" not in response.url
    assert "0800000001" not in response.url


def test_buddhist_year_is_required_so_uic_cannot_be_wrong(login_as, reception):
    response = login_as(reception).post("/clients/new/", {**FORM, "birth_year_be": "2000"})
    assert response.status_code == 200
    assert "birth_year_be" in response.context["form"].errors
    assert not all_clients().exists()


def test_future_birth_date_is_rejected(login_as, reception):
    response = login_as(reception).post("/clients/new/", {**FORM, "birth_year_be": "2900"})
    assert "birth_year_be" in response.context["form"].errors


def test_impossible_date_is_rejected(login_as, reception):
    data = {**FORM, "birth_day": "31", "birth_month": "2"}
    response = login_as(reception).post("/clients/new/", data)
    assert response.context["form"].non_field_errors()


def test_partial_birth_date_is_rejected(login_as, reception):
    response = login_as(reception).post("/clients/new/", {**FORM, "birth_month": ""})
    assert response.context["form"].non_field_errors()


def test_national_id_must_have_13_digits(login_as, reception):
    response = login_as(reception).post("/clients/new/", {**FORM, "national_id": "123"})
    assert "national_id" in response.context["form"].errors


def test_unknown_option_code_is_rejected(login_as, reception):
    response = login_as(reception).post("/clients/new/", {**FORM, "sex_at_birth": "forged"})
    assert "sex_at_birth" in response.context["form"].errors


def test_anonymous_registration_gets_separate_code(login_as, reception):
    data = {"sex_at_birth": "not_stated", "gender_identity": "not_stated"}
    login_as(reception).post("/clients/new/", data)
    assert all_clients().get().uic.startswith("R-")


def test_possible_duplicate_stops_and_shows_limited_details(login_as, reception, client_a):
    response = login_as(reception).post("/clients/new/", FORM)
    assert response.status_code == 200
    assert [m.client_id for m in response.context["matches"]] == [client_a.pk]
    assert all_clients().count() == 1


def test_confirming_same_person_at_other_site_links_without_new_client(
    member, login_as, site_b, client_a
):
    client = login_as(member("fictional_rec_b", site_b, "REC"))
    assert client.get(f"/clients/{client_a.pk}/").status_code == 404
    response = client.post("/clients/new/", {**FORM, "same_client": client_a.pk})
    assert response.url == f"/clients/{client_a.pk}/"
    assert all_clients().count() == 1
    assert client.get(f"/clients/{client_a.pk}/").status_code == 200


def test_forged_same_client_id_gives_no_access(member, login_as, site_b, client_a):
    client = login_as(member("fictional_rec_b", site_b, "REC"))
    stranger = {**FORM, "first_name": "ปอ", "last_name": "นา", "birth_year_be": "2533"}
    response = client.post("/clients/new/", {**stranger, "same_client": client_a.pk})
    assert response.status_code == 403
    assert client.get(f"/clients/{client_a.pk}/").status_code == 404


def test_confirming_different_people_moves_to_next_letter(login_as, reception, client_a):
    data = {**FORM, "last_name": "รับทราบ", "phone": ""}
    client = login_as(reception)
    client.post("/clients/new/", data)
    client.post("/clients/new/", {**data, "confirm_distinct": "1", "distinct": client_a.pk})
    assert set(all_clients().values_list("uic", flat=True)) == {"กร050343", "กบ050343"}


def test_skipping_review_cannot_create_a_duplicate(login_as, reception, client_a):
    response = login_as(reception).post("/clients/new/", {**FORM, "confirm_distinct": "1"})
    assert all_clients().count() == 1
    assert response.context["matches"]


def test_malformed_ids_are_rejected(login_as, reception):
    response = login_as(reception).post("/clients/new/", {**FORM, "same_client": "abc"})
    assert response.status_code == 404


@pytest.mark.parametrize("role", ["LAB", "MT", "LNK", "MD", "SA", "ME", "RES", "FA", "SU"])
def test_only_registering_roles_can_open_the_form(role, member, login_as, site_a):
    client = login_as(member("fictional_user", site_a, role))
    assert client.get("/clients/new/").status_code == 403


def test_list_shows_only_own_site(member, login_as, site_b, reception, client_a):
    assert b"050343" in login_as(reception).get("/clients/").content
    other = login_as(member("fictional_rec_b", site_b, "REC"))
    assert "กร050343".encode() not in other.get("/clients/").content


def test_list_search_finds_by_uic(login_as, reception, client_a):
    client = login_as(reception)
    assert len(client.get("/clients/", {"q": "กร05"}).context["rows"]) == 1
    assert len(client.get("/clients/", {"q": "ขข"}).context["rows"]) == 0


def test_list_never_contains_real_name(login_as, reception, client_a):
    assert "กมล".encode() not in login_as(reception).get("/clients/").content


def test_lab_sees_uic_but_not_nickname(member, login_as, site_a, client_a):
    client = login_as(member("fictional_lab", site_a, "LAB"))
    listing = client.get("/clients/").content.decode()
    detail = client.get(f"/clients/{client_a.pk}/").content.decode()
    assert "กร050343" in listing
    assert "ก้อน" not in listing
    assert "ก้อน" not in detail
    assert "เปิดดูข้อมูล" not in detail


def test_linkage_lists_only_assigned_clients(member, login_as, site_a, client_a):
    worker = member("fictional_linkage", site_a, "LNK")
    client = login_as(worker)
    assert len(client.get("/clients/").context["rows"]) == 0
    assert client.get(f"/clients/{client_a.pk}/").status_code == 404

    manager = member("fictional_cns", site_a, "CNS")
    with actor_context(manager.pk), site_scope({site_a.pk}):
        assign_client(client_a.pk, worker, site_a)
    assert len(client.get("/clients/").context["rows"]) == 1
    assert client.get(f"/clients/{client_a.pk}/").status_code == 200


@pytest.mark.parametrize("role", ["ME", "RES", "FA", "SU"])
def test_non_service_roles_cannot_list_clients(role, member, login_as, site_a, client_a):
    client = login_as(member("fictional_user", site_a, role))
    assert client.get("/clients/").status_code == 403


def test_detail_does_not_show_real_name_or_log_a_view(login_as, reception, client_a):
    response = login_as(reception).get(f"/clients/{client_a.pk}/")
    assert "กมล".encode() not in response.content
    assert not AuditLog.objects.filter(action="view_pii").exists()


def test_reveal_shows_pii_records_reason_and_blocks_caching(login_as, reception, client_a):
    response = login_as(reception).post(
        f"/clients/{client_a.pk}/reveal/", {"reason": "ยืนยันตัวตน"}
    )
    assert "กมล".encode() in response.content
    assert "no-store" in response["Cache-Control"]
    entry = AuditLog.objects.get(action="view_pii")
    assert entry.user == reception
    assert entry.detail == "ยืนยันตัวตน"


def test_reveal_cannot_be_triggered_by_a_link(login_as, reception, client_a):
    client = login_as(reception)
    assert client.get(f"/clients/{client_a.pk}/reveal/").status_code == 405
    assert not AuditLog.objects.filter(action="view_pii").exists()


def test_reveal_requires_csrf_token(reception, client_a, login_as):
    from django.test import Client as TestClient

    strict = TestClient(enforce_csrf_checks=True)
    strict.cookies = login_as(reception).cookies
    assert strict.post(f"/clients/{client_a.pk}/reveal/").status_code == 403


def test_lab_cannot_reveal_through_page(member, login_as, site_a, client_a):
    client = login_as(member("fictional_lab", site_a, "LAB"))
    assert client.post(f"/clients/{client_a.pk}/reveal/").status_code == 403
    assert AuditLog.objects.filter(action="pii_denied").exists()


def test_reveal_of_other_sites_client_is_not_found(member, login_as, site_b, client_a):
    client = login_as(member("fictional_rec_b", site_b, "REC"))
    assert client.post(f"/clients/{client_a.pk}/reveal/").status_code == 404


def test_menu_follows_role(member, login_as, site_a):
    client = login_as(member("fictional_lab", site_a, "LAB"))
    page = client.get("/").content.decode()
    assert "ผู้รับบริการ" in page
    assert "ลงทะเบียน" not in page
    assert "เจ้าหน้าที่</a>" not in page
