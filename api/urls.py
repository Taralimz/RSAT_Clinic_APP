"""REST API v1 routes (D91). Mounted at /api/v1/."""
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from api import views

urlpatterns = [
    path("csrf/", views.csrf, name="api_csrf"),
    path("me/", views.me, name="api_me"),
    path("me/site/", views.select_site, name="api_select_site"),
    path("options/", views.options, name="api_options"),
    path("clients/", views.clients, name="api_clients"),
    path("clients/<int:client_id>/", views.client_profile, name="api_client_profile"),
    path("clients/<int:client_id>/visits/", views.client_start_visit, name="api_client_start_visit"),
    path("clients/<int:client_id>/services/", views.client_add_service, name="api_client_add_service"),
    path("queue/point/", views.queue_point, name="queue_point"),
    path("queue/", views.queue_board, name="api_queue"),
    path("visits/<int:visit_id>/services/", views.visit_start_service, name="api_visit_start_service"),
    path("visits/<int:visit_id>/move/", views.visit_move, name="api_visit_move"),
    path("service-records/<int:record_id>/step/", views.record_step, name="api_record_step"),
    path("sessions/", views.sessions, name="api_sessions"),
    path("sessions/<int:session_id>/summary/", views.session_close_summary, name="api_session_summary"),
    path("sessions/<int:session_id>/close/", views.session_close, name="api_session_close"),
    path("sessions/<int:session_id>/duty/", views.session_duty, name="api_session_duty"),
    path("schema/", SpectacularAPIView.as_view(), name="api_schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api_schema"), name="api_docs"),
]
