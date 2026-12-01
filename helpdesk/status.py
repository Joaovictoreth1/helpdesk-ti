from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models import OuterRef, Subquery
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .models import CheckResult, Device


def status_snapshot():
    latest = CheckResult.objects.filter(device=OuterRef("pk"), simulated=settings.MONITOR_DEMO)
    devices = Device.objects.filter(enabled=True).annotate(last_result=Subquery(latest.values("pk")[:1]))
    devices = list(devices)
    results = CheckResult.objects.in_bulk([device.last_result for device in devices if device.last_result])
    return [
        {
            "id": device.pk,
            "name": device.name,
            "type": device.kind,
            "type_label": device.get_kind_display(),
            "status": result.status if result else "unknown",
            "status_label": result.get_status_display() if result else "Sem verificação",
            "latency_ms": result.latency_ms if result else None,
            "checked_at": result.checked_at.isoformat() if result else None,
            "details": result.details if result else {},
        }
        for device in devices
        for result in [results.get(device.last_result)]
    ]


@never_cache
@login_required
@require_GET
def status_api(request):
    return JsonResponse({"demo": settings.MONITOR_DEMO, "devices": status_snapshot()})
