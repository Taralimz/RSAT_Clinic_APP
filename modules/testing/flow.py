"""Steps of the HIV/STI testing service, kept on its service record (R2b).

Pre-test → specimen → waiting for results → Post-test. The queue moves a record
one step at a time through visits.encounter.move_step, which calls check_step.
"""
from lab.models import LabOrder
from lab.workflow import all_orders_have_specimens, has_confirmed_result
from visits.models import RiskAssessment
from visits.services import VisitError

PRETEST = "pretest"
SPECIMEN = "specimen"
WAITING_RESULT = "waiting_result"
POSTTEST = "posttest"

STEPS = (
    (PRETEST, "Pre-test"),
    (SPECIMEN, "เจาะเลือด"),
    (WAITING_RESULT, "รอผล"),
    (POSTTEST, "Post-test"),
)

STEP_LINKS = {
    PRETEST: ("บันทึก Pre-test", "pretest"),
    SPECIMEN: ("บันทึกตัวอย่าง", "specimen_new"),
    WAITING_RESULT: ("ดูผล", "visit_results"),
    POSTTEST: ("Post-test", "posttest"),
}


def check_step(record, target):
    visit = record.encounter
    if target == SPECIMEN:
        ready = (
            RiskAssessment.objects.filter(service_record=record).exists()
            and LabOrder.objects.filter(service_record=record).exists()
        )
        if not ready:
            raise VisitError("ต้องบันทึก Pre-test และเลือกรายการตรวจอย่างน้อย 1 รายการก่อน")
    elif target == WAITING_RESULT:
        if not all_orders_have_specimens(visit):
            raise VisitError("ต้องบันทึกตัวอย่างให้ครบทุกรายการตรวจก่อน")
    elif target == POSTTEST:
        if not has_confirmed_result(visit):
            raise VisitError("ต้องมีผลที่ยืนยันแล้วอย่างน้อย 1 รายการก่อน Post-test")
