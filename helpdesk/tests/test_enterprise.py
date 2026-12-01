import tempfile
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from helpdesk.access import MANAGER, TECHNICIAN
from helpdesk.models import Article, Feedback, Ticket, TicketAttachment


class EnterpriseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.requester = users.create_user("solicitante", email="solicitante@example.test")
        cls.tech = users.create_user("tecnico", email="tecnico@example.test")
        cls.manager = users.create_user("gestor", email="gestor@example.test")
        cls.tech.groups.add(Group.objects.get(name=TECHNICIAN))
        cls.manager.groups.add(Group.objects.get(name=MANAGER))

    def ticket(self, **fields):
        return Ticket.objects.create(**({"title": "Acesso ao portal", "description": "Novo acesso",
                                        "sector": "ti", "category": "acesso", "requester": self.requester} | fields))

    def test_staff_can_move_board_card_and_requester_cannot(self):
        ticket = self.ticket()
        url = reverse("board_status", args=[ticket.pk])
        self.client.force_login(self.requester)
        self.assertNotContains(self.client.get(reverse("board")), 'draggable="true"')
        self.assertEqual(self.client.post(url, {"status": "andamento"}).status_code, 403)
        self.client.force_login(self.tech)
        self.assertContains(self.client.get(reverse("board")), 'draggable="true"')
        self.assertEqual(self.client.post(url, {"status": "inválido"}).status_code, 400)
        response = self.client.post(url, {"status": "andamento"}, HTTP_ACCEPT="application/json")
        self.assertEqual(response.json()["status"], "andamento")
        ticket.refresh_from_db()
        self.assertEqual(ticket.audit_trail.first().actor, self.tech)
        self.assertIsNotNone(ticket.first_response_at)

    def test_status_notifications_and_sla_escalation_once(self):
        with self.captureOnCommitCallbacks(execute=True):
            ticket = self.ticket(priority="critica", created_at=timezone.now() - timedelta(hours=3))
            ticket.assignee = self.tech
            ticket.save(actor=self.tech, update_fields=["assignee"])
            call_command("escalar_sla", stdout=StringIO())
            call_command("escalar_sla", stdout=StringIO())
            ticket.status = Ticket.Status.RESOLVED
            ticket.save(actor=self.tech, update_fields=["status"])
        self.assertEqual([message.to for message in mail.outbox], [
            [self.requester.email], [self.tech.email], [self.manager.email], [self.requester.email],
        ])
        self.assertIsNotNone(ticket.escalated_at)
        risk = self.ticket(priority="critica", created_at=timezone.now() - timedelta(minutes=25))
        self.assertEqual(risk.sla_state, "risco")

    def test_upload_validation_and_internal_download_permission(self):
        ticket = self.ticket()
        url = reverse("ticket_detail", args=[ticket.pk])
        self.client.force_login(self.tech)
        with tempfile.TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            result = self.client.post(url, {"action": "comment", "body": "Anotação interna", "internal": "on",
                                           "attachment": SimpleUploadedFile("falso.pdf", b"not a pdf")})
            self.assertContains(result, "O conteúdo não corresponde")
            self.assertEqual(TicketAttachment.objects.count(), 0)
            response = self.client.post(url, {"action": "comment", "body": "Anotação interna", "internal": "on",
                                             "attachment": SimpleUploadedFile("notas.txt", b"privado")})
            self.assertEqual(response.status_code, 302)
            download = reverse("download_attachment", args=[TicketAttachment.objects.get().pk])
            response = self.client.get(download)
            try:
                self.assertEqual(b"".join(response.streaming_content), b"privado")
                self.assertIn("attachment", response["Content-Disposition"])
            finally:
                response.close()
            self.client.force_login(self.requester)
            self.assertNotContains(self.client.get(url), "Anotação interna")
            self.assertEqual(self.client.get(download).status_code, 404)

    def test_knowledge_csat_dashboard_and_reports(self):
        article = Article.objects.create(title="Recuperar acesso", category="acesso", body="Confira a identidade")
        ticket = self.ticket()
        url = reverse("ticket_detail", args=[ticket.pk])
        self.client.force_login(self.requester)
        self.assertContains(self.client.get(reverse("knowledge"), {"q": "identidade"}), article.title)
        self.assertContains(self.client.get(reverse("ticket_create")), article.title)
        self.assertEqual(self.client.post(url, {"action": "feedback", "score": 5}).status_code, 403)
        ticket.status = Ticket.Status.RESOLVED
        ticket.save(actor=self.tech, update_fields=["status"])
        self.assertEqual(self.client.post(url, {"action": "feedback", "score": 5, "body": "Ótimo"}).status_code, 302)
        self.assertEqual(Feedback.objects.get().score, 5)
        self.assertEqual(self.client.get(reverse("dashboard")).context["csat"], 5)
        self.client.force_login(self.tech)
        self.assertEqual(self.client.get(reverse("reports")).status_code, 403)
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("reports")), "Desempenho por responsável")
        csv = self.client.get(reverse("reports"), {"format": "csv", "start": "2100-01-01"})
        self.assertEqual(csv["Content-Type"], "text/csv; charset=utf-8")
        self.assertContains(csv, "Equipe,0,0")

    def test_api_token_scopes_and_soft_delete(self):
        ticket = self.ticket()
        other = self.ticket(requester=self.manager)
        api = APIClient()
        listing = reverse("ticket-list")
        self.assertEqual(api.get(listing).status_code, 401)
        api.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=self.requester).key)
        self.assertEqual([row["id"] for row in api.get(listing).json()["results"]], [ticket.pk])
        self.assertEqual(api.get(reverse("ticket-detail", args=[other.pk])).status_code, 404)
        self.assertEqual(api.patch(reverse("ticket-change-status", args=[ticket.pk]),
                                   {"status": "andamento"}, format="json").status_code, 403)
        self.assertEqual(api.post(reverse("ticket-comments", args=[ticket.pk]),
                                  {"body": "Mensagem", "internal": True}, format="json").status_code, 403)
        self.assertEqual(api.post(listing, {"title": "Nova", "description": "Teste", "sector": "ti", "category": "acesso"},
                                  format="json").status_code, 201)
        api.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=self.manager).key)
        self.assertEqual(api.delete(reverse("ticket-detail", args=[ticket.pk])).status_code, 204)
        ticket.refresh_from_db()
        self.assertIsNotNone(ticket.archived_at)
        self.assertEqual(api.get(reverse("ticket-detail", args=[ticket.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("api_docs")).status_code, 200)
        schema = self.client.get(reverse("api_schema"), HTTP_ACCEPT="application/vnd.oai.openapi+json")
        self.assertIn("/api/v1/tickets/{id}/status/", schema.json()["paths"])

    @override_settings(DEBUG=False, SECURE_SSL_REDIRECT=False, LOGIN_RATE_LIMIT=2)
    def test_content_security_and_login_limit(self):
        cache.clear()
        try:
            url = reverse("login")
            self.assertIn("frame-ancestors 'none'", self.client.get(url)["Content-Security-Policy"])
            for _ in range(2):
                self.assertEqual(self.client.post(url, {"username": "inválido", "password": "teste"}).status_code, 200)
            response = self.client.post(url)
            self.assertEqual(response.status_code, 429)
            self.assertIn("Retry-After", response)
        finally:
            cache.clear()
