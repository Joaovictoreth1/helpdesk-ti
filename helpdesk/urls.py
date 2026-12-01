from django.urls import path

from . import views

urlpatterns = [
    path("chamados/", views.ticket_list, name="ticket_list"),
    path("chamados/novo/", views.ticket_create, name="ticket_create"),
    path("chamados/<int:pk>/", views.ticket_detail, name="ticket_detail"),
]
