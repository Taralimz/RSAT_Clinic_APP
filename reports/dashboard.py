"""Daily dashboard for the clinic head (D11, D87): counts only, for one site."""
from dataclasses import dataclass

from django.utils import timezone

from core.context import site_scope
from core.permissions import Perm, require_site_permission
from followup import linkage
from followup.models import Appointment, Referral
from lab.models import Diagnosis, LabOrder
from visits.models import Visit


@dataclass
class Today:
    day: object
    visits_by_status: list
    unnotified: int
    pending_orders: int
    referrals_waiting: int
    referrals_overdue: int
    appointments_due: int
    appointments_overdue: int


def today(site):
    require_site_permission(Perm.DASHBOARD_VIEW, site.pk)
    day = timezone.localdate()
    with site_scope({site.pk}):
        visits = Visit.objects.filter(site=site, session__service_date=day)
        labels = dict(Visit.Status.choices)
        by_status = [
            (labels[status], visits.filter(status=status).count()) for status in Visit.Status.values
        ]
        waiting = list(
            Referral.objects.filter(site=site, status__in=linkage.WAITING).select_related("diagnosis")
        )
        threshold = linkage.alert_days()
        overdue = sum(1 for referral in waiting if linkage.timing(referral, threshold).overdue)
        scheduled = Appointment.objects.filter(site=site, status=Appointment.Status.SCHEDULED)
        return Today(
            day=day,
            visits_by_status=by_status,
            unnotified=Diagnosis.objects.filter(
                site=site, status=Diagnosis.Status.CURRENT, notified_at__isnull=True
            ).count(),
            pending_orders=LabOrder.objects.filter(site=site)
            .exclude(status=LabOrder.Status.CONFIRMED)
            .count(),
            referrals_waiting=len(waiting),
            referrals_overdue=overdue,
            appointments_due=scheduled.filter(due_date=day).count(),
            appointments_overdue=scheduled.filter(due_date__lt=day).count(),
        )
