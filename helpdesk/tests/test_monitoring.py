from io import StringIO
from unittest.mock import AsyncMock, MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from helpdesk.models import CheckResult, Device, Ticket
from helpdesk.monitoring import Reading, record_probe, run_probe


class MonitoringTests(TestCase):
    def setUp(self):
        self.device = Device.objects.create(name="Servidor", kind=Device.Type.SERVER, host="app.test", port=443)

    @override_settings(MONITOR_DEMO=False)
    @patch("helpdesk.monitoring.socket.create_connection")
    def test_tcp_success_and_failure(self, tcp):
        reading = run_probe(self.device)
        tcp.assert_called_once_with(("app.test", 443), timeout=3)
        self.assertEqual(reading.status, CheckResult.Status.UP)
        self.assertGreaterEqual(reading.latency_ms, 0)
        tcp.side_effect = OSError("mensagem que não deve vazar")
        reading = run_probe(self.device)
        self.assertEqual(reading.status, CheckResult.Status.DOWN)
        self.assertNotIn("mensagem", reading.details["error"])

    @override_settings(MONITOR_DEMO=False)
    @patch("helpdesk.monitoring.UdpTransportTarget.create", new_callable=AsyncMock)
    @patch("helpdesk.monitoring.get_cmd", new_callable=AsyncMock)
    @patch("helpdesk.monitoring.walk_cmd")
    def test_switch_snmp_oids_and_interfaces(self, walk, get, target):
        self.device.kind = Device.Type.SWITCH
        self.device.port = 161
        self.device.snmp_community = "mock-only"
        system_name = MagicMock()
        system_name.prettyPrint.return_value = "sw-lab"
        get.return_value = (None, 0, 0, [("uptime", 720000), ("name", system_name)])

        async def read_interfaces():
            for index, state in enumerate([1, 2, 1, 3]):
                yield None, 0, 0, [(str(index), state)]

        walk.return_value = read_interfaces()
        reading = run_probe(self.device)
        target.assert_awaited_once_with(("app.test", 161), timeout=1, retries=1)
        self.assertEqual(reading.status, CheckResult.Status.UP)
        self.assertEqual(reading.details["system_name"], "sw-lab")
        self.assertEqual(reading.details["uptime_seconds"], 7200)
        self.assertEqual(reading.details["interfaces"], {"up": 2, "down": 1, "other": 1})

    @override_settings(MONITOR_DEMO=False)
    @patch("helpdesk.monitoring.socket.create_connection")
    def test_switch_without_community_uses_tcp_fallback(self, tcp):
        self.device.kind = Device.Type.SWITCH
        reading = run_probe(self.device)
        tcp.assert_called_once_with(("app.test", 443), timeout=3)
        self.assertEqual(reading.details["protocol"], "TCP")

    @override_settings(MONITOR_DEMO=False)
    @patch("helpdesk.monitoring.os.getenv")
    @patch("helpdesk.monitoring.psycopg.connect")
    def test_postgresql_checks_health_and_metrics(self, connect, getenv):
        self.device.kind = Device.Type.DATABASE
        self.device.credential_key = "ERP"
        self.device.port = 5432
        values = {"MONITOR_ERP_USER": "probe", "MONITOR_ERP_PASSWORD": "not-a-live-password",
                  "MONITOR_ERP_DBNAME": "helpdesk"}
        getenv.side_effect = lambda key, default=None: values.get(key, default)
        cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (1, "PostgreSQL 16", 4)
        reading = run_probe(self.device)
        self.assertEqual(connect.call_args.kwargs["sslmode"], "verify-full")
        self.assertIn("SELECT 1, version()", cursor.execute.call_args.args[0])
        self.assertEqual(reading.details, {"protocol": "PostgreSQL", "version": "PostgreSQL 16",
                                           "active_connections": 4})

    @override_settings(MONITOR_DEMO=True, MONITOR_AUTO_TICKET=True)
    @patch("helpdesk.monitoring.socket.create_connection")
    def test_monitor_demo_creates_one_ticket_per_outage(self, network):
        self.device.demo_status = "down"
        self.device.save()
        with StringIO() as output:
            call_command("monitorar", once=True, stdout=output)
            call_command("monitorar", once=True, stdout=output)
            self.assertIn("Chamado crítico", output.getvalue())
        network.assert_not_called()
        self.assertEqual(self.device.results.count(), 2)
        self.assertEqual(Ticket.objects.get().priority, Ticket.Priority.CRITICAL)
        record_probe(self.device, Reading(CheckResult.Status.UP))
        record_probe(self.device, Reading(CheckResult.Status.DOWN))
        self.assertEqual(Ticket.objects.count(), 2)

    @override_settings(MONITOR_DEMO=True, MONITOR_AUTO_TICKET=False)
    def test_status_api_requires_auth_and_returns_latest_matching_mode(self):
        url = reverse("status_api")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(get_user_model().objects.create_user("operador"))
        self.device.snmp_community = "não publicar"
        self.device.save()
        record_probe(self.device, Reading(CheckResult.Status.DOWN))
        latest, _ = record_probe(self.device, Reading(CheckResult.Status.UP, 4, {"protocol": "TCP"}))
        CheckResult.objects.create(device=self.device, status="down", simulated=False)
        Device.objects.create(name="Desabilitado", kind="switch", host="ignore.test", port=161, enabled=False)
        Device.objects.create(name="Novo", kind="switch", host="new.test", port=161)
        response = self.client.get(url)
        data = response.json()
        self.assertTrue(data["demo"])
        self.assertEqual([device["status"] for device in data["devices"]], ["up", "unknown"])
        self.assertEqual(data["devices"][0]["checked_at"], latest.checked_at.isoformat())
        self.assertEqual(data["devices"][0]["latency_ms"], 4)
        self.assertNotContains(response, self.device.host)
        self.assertNotIn("snmp_community", data["devices"][0])
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.post(url).status_code, 405)
