from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction


def notify(ticket, event, emails):
    recipients = list({email for email in emails if email})
    if not recipients:
        return
    subject = f"[Helpdesk TI #{ticket.pk}] {event}"
    body = f"{ticket.title}\nChamado #{ticket.pk} · {ticket.get_status_display()}."
    transaction.on_commit(
        lambda: send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, recipients, fail_silently=True)
    )
