from django.urls import path

from warehouse.views import (
    AuditorDashboardView,
    HealthCheckView,
    LoadPalletView,
    ShuttleStatusView,
    UnloadPalletView,
    WarehouseMapView,
)

urlpatterns = [
    path("health/", HealthCheckView.as_view(), name="api-health"),
    path("warehouse/map/", WarehouseMapView.as_view(), name="warehouse-map"),
    path("warehouse/load/", LoadPalletView.as_view(), name="warehouse-load"),
    path("warehouse/unload/", UnloadPalletView.as_view(), name="warehouse-unload"),
    path("shuttle/", ShuttleStatusView.as_view(), name="shuttle-status"),
    path("dashboard/auditor/", AuditorDashboardView.as_view(), name="auditor-dashboard"),
]