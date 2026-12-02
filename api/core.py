"""Shared pieces of the REST API (D91): errors and the current site.

The API sits on the same domain as the pages and uses Django's session cookie,
so 2FA, session expiry, CSRF and the audit log work exactly as on the pages.
Every view calls the service layer, which checks permission and site again.
"""
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from clients.services import ClientDataError
from core.current_site import get_current_site
from followup.services import FollowUpError
from lab.workflow import LabError
from reports.services import ReportConfigError
from visits.services import VisitError

# Errors whose message is Thai text written for staff: shown as they are.
RULE_ERRORS = (VisitError, FollowUpError, ClientDataError, LabError, ReportConfigError)


class SiteNotSelected(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "เลือกสาขาที่ทำงานก่อน"
    default_code = "site_not_selected"


def current_site(request):
    """The site the user is working at, as on the pages. Required by most endpoints."""
    site = get_current_site(request._request if hasattr(request, "_request") else request)
    if site is None:
        raise SiteNotSelected()
    return site


def handle_exception(exc, context):
    """Rule errors become 400 with their Thai message; missing or hidden rows 404."""
    if isinstance(exc, RULE_ERRORS):
        return Response({"detail": str(exc), "code": "rule"}, status=status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, ObjectDoesNotExist):
        return Response({"detail": "ไม่พบข้อมูล", "code": "not_found"}, status=status.HTTP_404_NOT_FOUND)
    if isinstance(exc, PermissionDenied):
        exc = exceptions.PermissionDenied("ไม่มีสิทธิ์ทำรายการนี้")
    return exception_handler(exc, context)
