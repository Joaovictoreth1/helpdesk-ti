from django.contrib.auth import get_user_model
from django.db.models import Q

from .models import Ticket

REQUESTER = "solicitante"
TECHNICIAN = "técnico"
MANAGER = "gestor"


def is_manager(user):
    return user.is_superuser or user.groups.filter(name=MANAGER).exists()


def works_queue(user):
    return user.is_superuser or user.groups.filter(name__in=(TECHNICIAN, MANAGER)).exists()


def visible_tickets(user):
    tickets = Ticket.objects.all()
    return tickets if works_queue(user) else tickets.filter(requester=user)


def operators():
    return get_user_model().objects.filter(is_active=True).filter(
        Q(is_superuser=True) | Q(groups__name__in=(TECHNICIAN, MANAGER))
    ).distinct()
