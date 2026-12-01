from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from helpdesk.access import MANAGER
from helpdesk.models import Ticket
from helpdesk.notifications import notify


class Command(BaseCommand):
    help = "Sinaliza SLAs em risco e escala violações ainda não notificadas."

    def handle(self, *args, **options):
        recipients = list(get_user_model().objects.filter(is_active=True, groups__name=MANAGER)
                          .values_list("email", flat=True))
        counts = {"risco": 0, "vencido": 0}
        queue = Ticket.objects.filter(archived_at__isnull=True).exclude(status__in=Ticket.FINAL_STATUSES)
        for pk in queue.values_list("pk", flat=True).iterator():
            with transaction.atomic():
                ticket = queue.select_for_update().filter(pk=pk).first()
                if ticket is None:
                    continue
                state = ticket.sla_state
                if state in counts:
                    counts[state] += 1
                if state == "vencido" and not ticket.escalated_at:
                    ticket.escalated_at = timezone.now()
                    ticket.save(update_fields=["escalated_at"])
                    notify(ticket, "SLA violado — escalado ao gestor", recipients)
        self.stdout.write(f"Em risco: {counts['risco']} · Violados: {counts['vencido']}")
