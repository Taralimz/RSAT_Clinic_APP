from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import include, path
from django.views.generic import RedirectView

from client360 import views as client360_views
from clients import views as client_views
from core import admin_views, audit_views, settings_views
from core.auth_views import (
    RsatLoginView,
    RsatPasswordChangeView,
    home,
    two_factor_setup,
    two_factor_verify,
)
from core.views import healthz
from followup import views as followup_views
from lab import views as lab_views
from modules.testing import views as testing_views
from reports import views as report_views
from visits import views as visit_views

urlpatterns = [
    path("api/v1/", include("api.urls")),
    path("", home, name="home"),
    path("login/", RsatLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("password/change/", RsatPasswordChangeView.as_view(), name="password_change"),
    path("2fa/setup/", two_factor_setup, name="two_factor_setup"),
    path("2fa/verify/", two_factor_verify, name="two_factor_verify"),
    path("site/select/", admin_views.site_select, name="site_select"),
    path("staff/", admin_views.staff_list, name="staff_list"),
    path("staff/new/", admin_views.staff_new, name="staff_new"),
    path("staff/<int:user_id>/", admin_views.staff_detail, name="staff_detail"),
    path("sites/", admin_views.site_list, name="site_list"),
    path("sites/<int:site_id>/status/", admin_views.site_status, name="site_status"),
    path("clients/", client_views.client_list, name="client_list"),
    path("clients/new/", client_views.client_new, name="client_new"),
    path("clients/<int:client_id>/", client360_views.client_profile, name="client_detail"),
    path(
        "clients/<int:client_id>/services/",
        client360_views.client_add_service,
        name="client_add_service",
    ),
    path("clients/<int:client_id>/referrals/", client360_views.client_refer, name="client_refer"),
    path(
        "clients/<int:client_id>/appointments/",
        client360_views.client_appointment,
        name="client_appointment",
    ),
    path("appointments/", followup_views.appointment_list, name="appointment_list"),
    path("reports/", report_views.report, name="report"),
    path("audit/", audit_views.audit_log, name="audit_log"),
    path("reports/export.csv", report_views.report_csv, name="report_csv"),
    path("reports/cases/", report_views.case_list, name="report_cases"),
    path("reports/today/", report_views.today, name="report_today"),
    path(
        "appointments/<int:appointment_id>/",
        followup_views.appointment_detail,
        name="appointment_detail",
    ),
    path("clients/<int:client_id>/reveal/", client_views.client_reveal, name="client_reveal"),
    path(
        "clients/<int:client_id>/identifier/",
        client_views.client_identifier,
        name="client_identifier",
    ),
    path(
        "clients/<int:client_id>/insurance/", client_views.client_insurance, name="client_insurance"
    ),
    path("clients/<int:client_id>/visit/", visit_views.visit_start, name="visit_start"),
    path("sessions/", visit_views.session_list, name="session_list"),
    path("sessions/<int:session_id>/close/", visit_views.session_close, name="session_close"),
    path("queue/", visit_views.queue_board, name="queue_board"),
    path("visits/<int:visit_id>/move/", visit_views.visit_move, name="visit_move"),
    path("visits/<int:visit_id>/services/", visit_views.service_start, name="service_start"),
    path("services/<int:record_id>/step/", visit_views.service_step, name="service_step"),
    path("services/<slug:code>/", visit_views.module_work, name="module_work"),
    path("visits/<int:visit_id>/pretest/", testing_views.pretest, name="pretest"),
    path("settings/options/", settings_views.option_list, name="option_list"),
    path("settings/tests/", settings_views.test_type_list, name="test_type_list"),
    path("settings/tests/<int:test_type_id>/", settings_views.test_type_detail, name="test_type_detail"),
    path("lab/", lab_views.worklist, name="lab_worklist"),
    path("lab/visits/<int:visit_id>/specimen/", lab_views.specimen_new, name="specimen_new"),
    path("lab/specimens/<int:specimen_id>/label/", lab_views.specimen_label, name="specimen_label"),
    path("lab/orders/<int:order_id>/report/", lab_views.order_report, name="order_report"),
    path("lab/results/<int:result_set_id>/", lab_views.result_review, name="result_review"),
    path("visits/<int:visit_id>/results/", lab_views.visit_results, name="visit_results"),
    path("visits/<int:visit_id>/slip/", lab_views.result_slip, name="result_slip"),
    path("visits/<int:visit_id>/posttest/", testing_views.posttest, name="posttest"),
    path("referrals/", followup_views.referral_list, name="referral_list"),
    path("referrals/<int:referral_id>/", followup_views.referral_detail, name="referral_detail"),
    path("settings/modules/", settings_views.service_module_list, name="service_module_list"),
    path("settings/facilities/", followup_views.facility_list, name="facility_list"),
    path("settings/appointment-types/", settings_views.appointment_type_list, name="appointment_type_list"),
    # Admin has its own password form, which must not sidestep the login flow above.
    path("admin/login/", RedirectView.as_view(pattern_name="login")),
    path("admin/", admin.site.urls),
    path("healthz", healthz, name="healthz"),
]
