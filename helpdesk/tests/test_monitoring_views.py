from datetime import datetime, timezone

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from helpdesk.models import CheckResult, Device


@override_settings(MONITOR_DEMO=True)
class MonitoringViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("operador")
        cls.device = Device.objects.create(name="Switch Core", kind="switch", host="core.test", port=161)
        cls.unchecked = Device.objects.create(name="Servidor novo", kind="servidor", host="new.test", port=443)
        cls.disabled = Device.objects.create(name="Dispositivo desativado", kind="switch", host="old.test",
                                             port=161, enabled=False)

    def history_url(self, device):
        return reverse("device_history", args=[device.pk])

    def test_monitoring_pages_require_login(self):
        for url in (reverse("monitoring_list"), self.history_url(self.device)):
            self.assertRedirects(self.client.get(url), reverse("login") + "?next=" + url)

    def test_regular_user_sees_latest_status_and_history_links(self):
        self.client.force_login(self.user)
        CheckResult.objects.create(device=self.device, status="down", simulated=True)
        CheckResult.objects.create(device=self.device, status="up", latency_ms=5, simulated=True)
        CheckResult.objects.create(device=self.device, status="down", simulated=False)
        url = reverse("monitoring_list")
        self.assertContains(self.client.get(reverse("dashboard")), f'href="{url}"')
        response = self.client.get(url)
        self.assertContains(response, f'href="{self.history_url(self.device)}"')
        self.assertContains(response, "Operacional")
        self.assertContains(response, "Sem verificação")
        self.assertNotContains(response, "Indisponível")
        self.assertNotContains(response, self.disabled.name)

    def test_history_paginates_only_this_devices_readings_in_current_mode(self):
        self.client.force_login(self.user)
        older = CheckResult.objects.bulk_create([
            CheckResult(device=self.device, status="up", latency_ms=i, simulated=True) for i in range(20)
        ])
        latest = CheckResult.objects.create(device=self.device, status="down", simulated=True)
        CheckResult.objects.filter(pk=latest.pk).update(checked_at=datetime(2100, 6, 1, 15, tzinfo=timezone.utc))
        CheckResult.objects.create(device=self.device, status="up", latency_ms=999, simulated=False)
        CheckResult.objects.create(device=self.unchecked, status="up", latency_ms=999, simulated=True)
        url = self.history_url(self.device)
        response = self.client.get(url)
        self.assertEqual([result.pk for result in response.context["page_obj"]],
                         [latest.pk] + [result.pk for result in reversed(older[1:])])
        self.assertContains(response, "01/06/2100 12:00:00")
        self.assertContains(response, "Indisponível")
        self.assertContains(response, "19 ms")
        self.assertContains(response, '<td>—</td>', html=True)
        self.assertContains(response, 'href="?page=2"')
        page_two = self.client.get(url, {"page": 2})
        self.assertEqual(list(page_two.context["page_obj"]), [older[0]])
        self.assertContains(page_two, "0 ms")

    def test_empty_history_and_inaccessible_devices(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.history_url(self.unchecked)), "Nenhuma verificação registrada")
        self.assertEqual(self.client.get(self.history_url(self.disabled)).status_code, 404)
        self.assertEqual(self.client.get(reverse("device_history", args=[99999])).status_code, 404)
