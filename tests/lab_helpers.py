"""Shared lab setup for tests. Every name, code and rule here is fictional."""
from django.utils import timezone

from core.context import actor_context
from core.models import Role, User, UserSite
from lab.models import Assay, AssayOption, LabOrder, TestType
from lab.workflow import ReportedValue, confirm_results, record_specimen, report_results


def staff(username, site, role_code, license_number=""):
    user, _ = User.objects.get_or_create(
        username=username, defaults={"license_number": license_number}
    )
    UserSite.objects.get_or_create(user=user, site=site, role=Role.objects.get(code=role_code))
    return user


def lab_users(site):
    reporter = staff("fictional_lab_reporter", site, "LAB")
    confirmer = staff("fictional_mt_confirmer", site, "MT", license_number="FICTION-MT")
    return reporter, confirmer


def choice_test(code="fictional_test", rule_code="", assay_codes=("t1",)):
    test_type, _ = TestType.objects.get_or_create(
        code=code,
        defaults={"name": f"การตรวจสมมติ {code}", "interpretation_rule_code": rule_code},
    )
    for order, assay_code in enumerate(assay_codes):
        assay, created = Assay.objects.get_or_create(
            test_type=test_type,
            code=assay_code,
            defaults={"name": assay_code.upper(), "kind": Assay.Kind.CHOICE, "sort_order": order},
        )
        if created:
            AssayOption.objects.create(assay=assay, code="reactive", label="Reactive")
            AssayOption.objects.create(assay=assay, code="nonreactive", label="Non-reactive")
    return test_type


def collect(visit):
    reporter, _ = lab_users(visit.site)
    with actor_context(reporter.pk):
        return record_specimen(visit.pk, "venous_blood", timezone.now())


def report(order, raw_by_code, correction_reason=""):
    reporter, _ = lab_users(order.site)
    values = [
        ReportedValue(Assay.objects.get(test_type=order.test_type, code=code).pk, None, raw)
        for code, raw in raw_by_code.items()
    ]
    with actor_context(reporter.pk):
        return report_results(order.pk, values, correction_reason)


def confirm(result_set):
    _, confirmer = lab_users(result_set.site)
    with actor_context(confirmer.pk):
        return confirm_results(result_set.pk)


def notify_all(visit):
    """Record every confirmed result as told, as the current actor."""
    from modules.testing.notification import record_notification
    from lab.models import ResultSet

    for result_set in ResultSet.objects.filter(
        order__visit=visit, status=ResultSet.Status.CONFIRMED
    ):
        record_notification(result_set.pk, True)


def confirm_all_orders(visit, raw="nonreactive"):
    for order in LabOrder.objects.filter(visit=visit):
        codes = order.test_type.assays.values_list("code", flat=True)
        confirm(report(order, {code: raw for code in codes}))


def to_step(visit, step):
    """Move the visit's testing service to a step through the queue, as the current actor."""
    from modules.testing.pretest import testing_record
    from visits.encounter import move_step, start_service

    if step == "pretest":
        start_service(visit.pk, "testing")
    else:
        move_step(testing_record(visit).pk, step)
    visit.refresh_from_db()
    return visit
