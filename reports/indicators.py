"""M8 indicators (R5, D84-D87), read only from the reporting views.

Raw SQL here skips the site-scoped managers, so every query takes the site ids
from report_sites() and filters on them explicitly. Nothing here returns a UIC,
a name or a nickname: people appear only as person_ref (D36).
"""
import csv
import io
from dataclasses import dataclass, field
from datetime import date
from statistics import median

from django.core.exceptions import PermissionDenied
from django.db import connection

from core.models import ChoiceOption, ServiceModule, Site
from core.permissions import FULL, Perm, site_levels

# HTS_TST counts tests whose report group has this code (D84). The group itself is
# configuration: the clinic decides which tests belong to it.
HIV_GROUP = "hiv"
AGE_BANDS = (
    (0, 14, "<15"),
    (15, 19, "15–19"),
    (20, 24, "20–24"),
    (25, 29, "25–29"),
    (30, 34, "30–34"),
    (35, 39, "35–39"),
    (40, 49, "40–49"),
    (50, None, "50+"),
)
UNKNOWN = "ไม่ระบุ"


def report_sites(permission=Perm.REPORT_VIEW):
    """Sites where the actor may see reports. Raises when there are none."""
    sites = {site_id for site_id, level in site_levels(permission).items() if level == FULL}
    if not sites:
        raise PermissionDenied(f"Missing permission: {permission}")
    return sites


def allowed_sites(requested, permission=Perm.REPORT_VIEW):
    """The requested site ids, which must all be report sites. Empty means all of them."""
    sites = report_sites(permission)
    requested = set(requested)
    if not requested:
        return sites
    if not requested <= sites:
        raise PermissionDenied("Report requested for a site outside the user's report sites")
    return requested


def _rows(sql, params):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def _age_band(age):
    if age is None:
        return UNKNOWN
    for low, high, label in AGE_BANDS:
        if age >= low and (high is None or age <= high):
            return label
    return UNKNOWN


@dataclass
class GroupRow:
    code: str
    label: str
    tested: int
    positive: int

    @property
    def positivity(self):
        return round(100 * self.positive / self.tested, 1) if self.tested else None


@dataclass
class Breakdown:
    title: str
    rows: list  # [(label, tested, positive)]


@dataclass
class Linkage:
    positives: int
    started: int
    median_days: float | None

    @property
    def rate(self):
        return round(100 * self.started / self.positives, 1) if self.positives else None


@dataclass
class Summary:
    start: date
    end: date
    site_codes: list
    groups: list = field(default_factory=list)
    hts_tst: GroupRow | None = None
    breakdowns: list = field(default_factory=list)
    linkage: Linkage | None = None
    people: int = 0
    encounters: int = 0
    records_by_module: list = field(default_factory=list)
    active_episodes: list = field(default_factory=list)
    unnotified: int = 0
    pending_orders: int = 0


def summary(site_ids, start, end):
    """Indicators for the sites and dates. Results count on the day the client was told."""
    sites = sorted(site_ids)
    params = [sites, start, end]
    result = Summary(
        start=start,
        end=end,
        site_codes=list(Site.objects.filter(pk__in=sites).order_by("code").values_list("code", flat=True)),
    )
    labels = dict(
        ChoiceOption.objects.filter(group=ChoiceOption.Group.REPORT_TEST_GROUP).values_list(
            "code", "label"
        )
    )
    tested = _rows(
        """SELECT report_group,
                  COUNT(DISTINCT person_ref),
                  COUNT(DISTINCT person_ref) FILTER (WHERE category = 'positive')
           FROM reporting.test_result
           WHERE site_id = ANY(%s) AND notified_on BETWEEN %s AND %s AND report_group <> ''
           GROUP BY report_group ORDER BY report_group""",
        params,
    )
    for code, people, positive in tested:
        row = GroupRow(code, labels.get(code, code), people, positive)
        result.groups.append(row)
        if code == HIV_GROUP:
            result.hts_tst = row
    result.breakdowns = _hiv_breakdowns(params)
    result.linkage = _linkage(params)
    result.people, result.encounters = _rows(
        """SELECT COUNT(DISTINCT person_ref), COUNT(*) FROM reporting.encounter
           WHERE site_id = ANY(%s) AND service_date BETWEEN %s AND %s AND status <> 'left'""",
        params,
    )[0]
    names = dict(ServiceModule.objects.values_list("code", "name"))
    result.records_by_module = [
        (names.get(module, module), count)
        for module, count in _rows(
            """SELECT module, COUNT(*) FROM reporting.service_record
               WHERE site_id = ANY(%s) AND status = 'completed'
                 AND completed_on BETWEEN %s AND %s
               GROUP BY module ORDER BY module""",
            params,
        )
    ]
    result.active_episodes = [
        (names.get(module, module), count)
        for module, count in _rows(
            """SELECT module, COUNT(DISTINCT person_ref) FROM reporting.episode
               WHERE site_id = ANY(%s) AND started_on <= %s
                 AND (ended_on IS NULL OR ended_on > %s)
               GROUP BY module ORDER BY module""",
            [sites, end, end],
        )
    ]
    result.unnotified = _rows(
        """SELECT COUNT(*) FROM reporting.test_result
           WHERE site_id = ANY(%s) AND notified_on IS NULL AND confirmed_on <= %s""",
        [sites, end],
    )[0][0]
    result.pending_orders = _rows(
        "SELECT COUNT(*) FROM reporting.pending_order WHERE site_id = ANY(%s) AND ordered_on <= %s",
        [sites, end],
    )[0][0]
    return result


def _hiv_breakdowns(params):
    rows = _rows(
        """SELECT person_ref, kp, age, sex_at_birth, bool_or(category = 'positive')
           FROM reporting.test_result
           WHERE site_id = ANY(%s) AND notified_on BETWEEN %s AND %s AND report_group = %s
           GROUP BY person_ref, kp, age, sex_at_birth""",
        [*params, HIV_GROUP],
    )
    kp_labels = dict(ChoiceOption.objects.filter(group=ChoiceOption.Group.KP).values_list("code", "label"))
    sex_labels = dict(
        ChoiceOption.objects.filter(group=ChoiceOption.Group.SEX_AT_BIRTH).values_list("code", "label")
    )
    # A person tested twice in the period counts once, by their latest values.
    people = {}
    for person, kp, age, sex, positive in rows:
        previous = people.get(person)
        people[person] = (kp, age, sex, positive or (previous[3] if previous else False))

    def tally(title, key):
        counts = {}
        for kp, age, sex, positive in people.values():
            label = key(kp, age, sex)
            tested, pos = counts.get(label, (0, 0))
            counts[label] = (tested + 1, pos + int(positive))
        return Breakdown(title, sorted((label, t, p) for label, (t, p) in counts.items()))

    return [
        tally("กลุ่ม KP", lambda kp, age, sex: kp_labels.get(kp, kp) or UNKNOWN),
        tally("ช่วงอายุ", lambda kp, age, sex: _age_band(age)),
        tally("เพศกำเนิด", lambda kp, age, sex: sex_labels.get(sex, sex) or UNKNOWN),
    ]


def _linkage(params):
    rows = _rows(
        """SELECT t.diagnosis_id, r.status, r.known_on, r.treatment_started_on
           FROM reporting.test_result t
           LEFT JOIN reporting.referral r ON r.diagnosis_id = t.diagnosis_id
           WHERE t.site_id = ANY(%s) AND t.notified_on BETWEEN %s AND %s
             AND t.report_group = %s AND t.category = 'positive'""",
        [*params, HIV_GROUP],
    )
    positives = {row[0] for row in rows}
    started = {}
    for diagnosis_id, status, known_on, started_on in rows:
        if status == "treatment_started" and started_on and known_on:
            started[diagnosis_id] = (started_on - known_on).days
    days = list(started.values())
    return Linkage(len(positives), len(started), median(days) if days else None)


@dataclass(frozen=True)
class Case:
    person_ref: str
    site_code: str
    notified_on: date
    test_code: str
    result: str


def case_list(site_ids, start, end, group, category):
    """Cases counted in one cell of the report, by reference code only (D36)."""
    rows = _rows(
        """SELECT person_ref, site_code, notified_on, test_code, result
           FROM reporting.test_result
           WHERE site_id = ANY(%s) AND notified_on BETWEEN %s AND %s
             AND report_group = %s AND (%s = '' OR category = %s)
           ORDER BY notified_on, person_ref""",
        [sorted(site_ids), start, end, group, category, category],
    )
    return [Case(*row) for row in rows]


def to_csv(result):
    """The summary as CSV with a byte order mark, so Excel opens Thai text correctly."""
    buffer = io.StringIO()
    buffer.write("﻿")
    out = csv.writer(buffer)
    out.writerow(["รายงานตัวชี้วัด", f"{result.start:%Y-%m-%d} ถึง {result.end:%Y-%m-%d}"])
    out.writerow(["สาขา", ", ".join(result.site_codes)])
    out.writerow([])
    out.writerow(["กลุ่มการตรวจ", "ตรวจและทราบผล (คน)", "ผลบวก (คน)", "อัตราผลบวก (%)"])
    for row in result.groups:
        out.writerow([row.label, row.tested, row.positive, row.positivity])
    for breakdown in result.breakdowns:
        out.writerow([])
        out.writerow([f"HTS_TST ตาม{breakdown.title}", "ตรวจ", "บวก"])
        out.writerows(breakdown.rows)
    out.writerow([])
    link = result.linkage
    out.writerow(["ผลบวก HIV", "เริ่มรักษาแล้ว", "Linkage (%)", "มัธยฐานวันถึงเริ่มรักษา"])
    out.writerow([link.positives, link.started, link.rate, link.median_days])
    out.writerow([])
    out.writerow(["ผู้รับบริการ (คน)", result.people])
    out.writerow(["Visit (ครั้ง)", result.encounters])
    for name, count in result.records_by_module:
        out.writerow([f"บริการเสร็จ: {name}", count])
    for name, count in result.active_episodes:
        out.writerow([f"อยู่ในความดูแล ณ วันสุดท้าย: {name}", count])
    out.writerow(["ผลยืนยันแล้วยังไม่บันทึกการแจ้ง", result.unnotified])
    out.writerow(["รายการตรวจที่ผลยังไม่ยืนยัน", result.pending_orders])
    return buffer.getvalue()
