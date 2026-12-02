"""Authentication and permission for the REST API (D91).

Kept apart from api.core because DRF imports these classes while loading its own
views module, so this file must not import rest_framework.views.
"""
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission


class StaffSession(SessionAuthentication):
    """Django session with CSRF checks. Answers 401 instead of 403 when signed out,
    so the frontend knows to send the user to the sign-in page."""

    def authenticate_header(self, request):
        return 'Session realm="rsat"'


class IsVerifiedStaff(BasePermission):
    """Signed in, past 2FA, and not holding a temporary password."""

    message = "ต้องเข้าระบบและยืนยันตัวตน 2 ขั้นก่อน"

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_verified()
            and not getattr(user, "must_change_password", False)
        )
