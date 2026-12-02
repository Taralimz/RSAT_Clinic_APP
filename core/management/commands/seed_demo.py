"""Fictional demo data for trying the system locally. Refuses to run unless DEBUG is on."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.context import actor_context, site_scope
from core.models import Role, ServiceModule, Site, SiteServiceModule, User, UserSite
from core.staff import issue_temporary_password
from followup.models import AppointmentType, ResultFollowUp
from followup.services import add_result_follow_up
from lab.models import Assay
from lab.services import add_assay, add_assay_option, save_test_type, set_interpretation_rule
from rules.models import Rule

SITE_CODE = "DEMO"
RULE_CODE = "demo_fictional_three_step"
USERS = [
    ("demo_su", "SU", "", "ตั้งค่าระบบ แคตตาล็อก และเจ้าหน้าที่"),
    ("demo_cns", "CNS", "", "ลงทะเบียน คิว Pre-test แจ้งผล"),
    ("demo_lab", "LAB", "", "เก็บตัวอย่าง รายงานผล"),
    ("demo_mt", "MT", "DEMO-MT-001", "ยืนยันผล Lab"),
    ("demo_md", "MD", "DEMO-MD-001", "บันทึกการรักษา และอนุมัติกฎ"),
    ("demo_rec", "REC", "", "ลงทะเบียน คิว นัดหมาย"),
    ("demo_lnk", "LNK", "", "ติดตามส่งต่อเฉพาะเคสที่ได้รับมอบหมาย"),
    ("demo_sa", "SA", "", "ผู้ดูแลสาขา ภาพรวมวันนี้ Audit log"),
    ("demo_me", "ME", "", "รายงานและตัวชี้วัด"),
]
# Fictional logic for trying the screens. It is not a real testing algorithm.
LOGIC = {
    "if": [
        {"==": [{"var": "a1"}, "nonreactive"]},
        "negative",
        {"and": [{"==": [{"var": "a2"}, "reactive"]}, {"==": [{"var": "a3"}, "reactive"]}]},
        "positive",
        "inconclusive",
    ]
}
CASES = [
    {"facts": {"a1": "nonreactive"}, "expected": "negative"},
    {"facts": {"a1": "reactive", "a2": "reactive", "a3": "reactive"}, "expected": "positive"},
    {"facts": {"a1": "reactive", "a2": "nonreactive"}, "expected": "inconclusive"},
]


class Command(BaseCommand):
    help = "Create fictional demo staff, a demo test and a fictional rule. DEBUG only."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo runs only with DJANGO_DEBUG=true")
        if Site.objects.filter(code=SITE_CODE).exists():
            raise CommandError("Demo data already exists")
        with transaction.atomic():
            site = Site.objects.create(
                code=SITE_CODE, name="สาขาทดลอง (ข้อมูลสมมติ)", status=Site.Status.ACTIVE
            )
            with site_scope({site.pk}):
                SiteServiceModule.objects.create(
                    site=site, module=ServiceModule.objects.get(code="testing")
                )
            accounts = {}
            for username, role, license_number, purpose in USERS:
                user = User(username=username, license_number=license_number)
                password = issue_temporary_password(user)
                UserSite.objects.create(user=user, site=site, role=Role.objects.get(code=role))
                accounts[username] = (user, password, purpose)
            approver = accounts["demo_md"][0]
            approver.is_rule_approver = True
            approver.save()
            self._catalog(site, accounts["demo_su"][0], approver)
        self.stdout.write("Fictional demo accounts. Each must change password and set up 2FA:")
        for username, (_, password, purpose) in accounts.items():
            self.stdout.write(f"  {username:<10} {password}  {purpose}")

    def _catalog(self, site, admin, approver):
        with site_scope({site.pk}):
            with actor_context(admin.pk):
                test = save_test_type(
                    code="demo_hiv", name="HIV ทดลอง (ข้อมูลสมมติ)", window_days=14
                )
                for code in ("a1", "a2", "a3"):
                    assay = add_assay(test, code=code, name=code.upper(), kind=Assay.Kind.CHOICE)
                    add_assay_option(assay, code="reactive", label="Reactive")
                    add_assay_option(assay, code="nonreactive", label="Non-reactive")
                rule = Rule.objects.create(
                    code=RULE_CODE,
                    name="กฎสมมติสำหรับทดลอง ห้ามใช้กับเคสจริง",
                    category=Rule.Category.INTERPRETATION,
                )
                version = rule.new_draft(
                    logic=LOGIC,
                    allowed_results=["positive", "negative", "inconclusive"],
                    test_cases=CASES,
                )
            with actor_context(approver.pk):
                version.approve()
            with actor_context(admin.pk):
                set_interpretation_rule(test, RULE_CODE)
                add_result_follow_up(
                    test, result="positive", action=ResultFollowUp.Action.REFERRAL
                )
                add_result_follow_up(
                    test,
                    result="negative",
                    action=ResultFollowUp.Action.RETEST_IF_IN_WINDOW,
                    appointment_type=AppointmentType.objects.get(code="window_retest"),
                )
                add_result_follow_up(
                    test,
                    result="inconclusive",
                    action=ResultFollowUp.Action.APPOINTMENT,
                    appointment_type=AppointmentType.objects.get(code="inconclusive_retest"),
                )
