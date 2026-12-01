from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from helpdesk.models import Comment, Ticket
from helpdesk.access import TECHNICIAN


class TicketTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("operador")

    def create_ticket(self, **kwargs):
        fields = {
            "title": "Acesso ao portal", "description": "Conta indisponível", "sector": Ticket.Sector.RH,
            "category": Ticket.Category.ACESSO, "requester": self.user,
        }
        return Ticket.objects.create(**(fields | kwargs))

    def test_sla_by_priority_and_resolved_timestamp(self):
        for priority, hours in [(Ticket.Priority.LOW, 72), (Ticket.Priority.MEDIUM, 24),
                                (Ticket.Priority.HIGH, 8), (Ticket.Priority.CRITICAL, 2)]:
            with self.subTest(priority=priority):
                ticket = self.create_ticket(priority=priority, created_at=timezone.now() - timedelta(days=4))
                self.assertEqual(ticket.sla_deadline - ticket.created_at, timedelta(hours=hours))
                self.assertTrue(ticket.overdue)
                ticket.status = Ticket.Status.RESOLVED
                ticket.save(update_fields=["status"])
                ticket.refresh_from_db()
                resolved = ticket.resolved_at
                self.assertIsNotNone(resolved)
                self.assertFalse(ticket.overdue)
                ticket.status = Ticket.Status.CLOSED
                ticket.save()
                self.assertEqual(ticket.resolved_at, resolved)
                ticket.status = Ticket.Status.OPEN
                ticket.save()
                self.assertIsNone(ticket.resolved_at)

    def test_private_views_redirect_to_login(self):
        for name in ("dashboard", "ticket_list", "ticket_create"):
            url = reverse(name)
            self.assertRedirects(self.client.get(url), reverse("login") + "?next=" + url)

    def test_create_find_update_and_comment(self):
        self.user.groups.add(Group.objects.get(name=TECHNICIAN))
        self.client.force_login(self.user)
        response = self.client.post(reverse("ticket_create"), {
            "title": "Notebook sem áudio", "description": "Som intermitente", "sector": Ticket.Sector.TI,
            "category": Ticket.Category.HARDWARE, "priority": Ticket.Priority.HIGH,
        })
        ticket = Ticket.objects.get()
        detail = reverse("ticket_detail", args=[ticket.pk])
        self.assertRedirects(response, detail)
        self.assertEqual(ticket.requester, self.user)
        self.create_ticket()
        listing = self.client.get(reverse("ticket_list"), {"q": "áudio", "priority": "alta"})
        self.assertContains(listing, "Notebook sem áudio")
        self.assertNotContains(listing, "Acesso ao portal")
        by_id = self.client.get(reverse("ticket_list"), {"q": f"#{ticket.pk}", "sector": "ti"})
        self.assertEqual(list(by_id.context["page_obj"]), [ticket])
        self.assertRedirects(self.client.post(detail, {"action": "status", "status": "resolvido",
                                                        "assignee": self.user.pk}), detail)
        self.assertRedirects(self.client.post(detail, {"action": "comment", "body": "Driver atualizado."}), detail)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.RESOLVED)
        self.assertEqual(ticket.assignee, self.user)
        self.assertEqual(Comment.objects.get().author, self.user)
        self.assertContains(self.client.get(detail), "Driver atualizado.")

    def test_dashboard_counts_and_series(self):
        now = timezone.now()
        self.create_ticket(created_at=now - timedelta(days=3), priority=Ticket.Priority.CRITICAL)
        self.create_ticket(status=Ticket.Status.WAITING)
        self.create_ticket(status=Ticket.Status.RESOLVED, created_at=now - timedelta(hours=1), resolved_at=now)
        self.create_ticket(status=Ticket.Status.CLOSED, created_at=now - timedelta(days=20),
                           resolved_at=now - timedelta(days=2))
        self.client.force_login(self.user)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        metrics = {key: value for _, _, _, value, _, key in response.context["kpis"]}
        self.assertEqual(metrics, {"open": 2, "overdue": 1, "resolved": 1, "average": "216h 30m"})
        self.assertEqual(response.context["charts"]["status"], [1, 0, 1, 1, 1])
        self.assertEqual(sum(response.context["charts"]["trend"]), 3)
        self.assertEqual(len(response.context["charts"]["days"]), 14)

    def test_ticket_count_uses_singular_only_for_one_result(self):
        self.client.force_login(self.user)
        self.create_ticket()
        self.create_ticket(title="Instalação de programa")
        url = reverse("ticket_list")
        self.assertContains(self.client.get(url, {"q": "sem resultados"}), "· 0 chamados")
        singular = self.client.get(url, {"q": "portal"})
        self.assertContains(singular, "<span>Página 1 de 1 · 1 chamado</span>", html=True)
        self.assertContains(self.client.get(url), "· 2 chamados")

    def test_requester_cannot_access_other_tickets_or_change_status(self):
        self.client.force_login(self.user)
        own = self.create_ticket()
        other = self.create_ticket(title="Privado", requester=get_user_model().objects.create_user("outra"))
        self.assertNotContains(self.client.get(reverse("ticket_list")), other.title)
        self.assertEqual(self.client.get(reverse("ticket_detail", args=[other.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("ticket_detail", args=[own.pk]),
                                          {"action": "status", "status": "fechado"}).status_code, 403)

    def test_waiting_freezes_resolution_and_changes_are_audited(self):
        ticket = self.create_ticket()
        deadline = ticket.sla_deadline
        paused_at = timezone.now()
        with self.settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            from unittest.mock import patch
            with patch("helpdesk.models.timezone.now", return_value=paused_at):
                ticket.status = Ticket.Status.WAITING
                ticket.save(actor=self.user, update_fields=["status"])
            with patch("helpdesk.models.timezone.now", return_value=paused_at + timedelta(hours=30)):
                self.assertEqual(ticket.sla_state, "pausado")
                ticket.status = Ticket.Status.IN_PROGRESS
                ticket.save(actor=self.user, update_fields=["status"])
        self.assertEqual(ticket.sla_deadline, deadline + timedelta(hours=30))
        audit = ticket.audit_trail.first()
        self.assertEqual(audit.actor, self.user)
        self.assertEqual(audit.changes["status"], {"de": "aguardando", "para": "andamento"})
