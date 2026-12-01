from django.urls import path

from . import views
from .status import status_api
from .reports import reports

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("api/status/", status_api, name="status_api"),
    path("monitoramento/", views.monitoring_list, name="monitoring_list"),
    path("monitoramento/<int:pk>/", views.device_history, name="device_history"),
    path("conhecimento/", views.knowledge, name="knowledge"),
    path("conhecimento/<int:pk>/", views.article_detail, name="article_detail"),
    path("relatorios/", reports, name="reports"),
    path("anexos/<int:pk>/", views.download_attachment, name="download_attachment"),
    path("chamados/", views.ticket_list, name="ticket_list"),
    path("chamados/novo/", views.ticket_create, name="ticket_create"),
    path("chamados/quadro/", views.board, name="board"),
    path("chamados/quadro/<int:pk>/status/", views.board_status, name="board_status"),
    path("chamados/<int:pk>/", views.ticket_detail, name="ticket_detail"),
]
