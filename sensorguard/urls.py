"""URL routing for SensorGuard."""

from django.contrib import admin
from django.urls import path

from sensorguard import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.live_dashboard, name="live"),
    path("api/live/", views.api_live_state, name="api_live"),
    path("api/runs/generate/", views.api_generate_sample_run, name="api_generate_run"),
    path("api/alerts/<int:alert_id>/acknowledge/", views.api_acknowledge_alert, name="api_acknowledge_alert"),
    path("api/alerts/acknowledge-all/", views.api_acknowledge_all_alerts, name="api_acknowledge_all"),
    path("alerts/", views.alerts_view, name="alerts"),
    path("rules/", views.rules_view, name="rules"),
    path("rules/reset/", views.rules_reset_view, name="rules_reset"),
    path("experiments/", views.experiments_view, name="experiments"),
    path("experiments/export/", views.export_results_csv, name="export_results_csv"),
]
