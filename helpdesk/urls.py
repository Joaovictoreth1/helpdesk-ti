from django.urls import path

from . import views
from .status import status_api

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("api/status/", status_api, name="status_api"),
    path("monitoramento/", views.monitoring_list, name="monitoring_list"),
    path("monitoramento/<int:pk>/", views.device_history, name="device_history"),
    path("chamados/", views.ticket_list, name="ticket_list"),
    path("chamados/novo/", views.ticket_create, name="ticket_create"),
    path("chamados/<int:pk>/", views.ticket_detail, name="ticket_detail"),
]
