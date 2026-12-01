from datetime import timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Avg, Count, F, Q
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .forms import CommentForm, TicketForm, TicketUpdateForm
from .models import Device, Ticket
from .status import status_snapshot


@login_required
def dashboard(request):
    today = timezone.localdate()
    start = today - timedelta(days=13)
    now = timezone.now()
    active = ~Q(status__in=Ticket.FINAL_STATUSES)
    totals = Ticket.objects.aggregate(
        active=Count("pk", filter=active),
        overdue=Count("pk", filter=active & Q(sla_deadline__lt=now)),
        resolved_today=Count("pk", filter=Q(resolved_at__date=today)),
        avg_resolution=Avg(F("resolved_at") - F("created_at")),
    )
    duration = totals.pop("avg_resolution")
    average = "—"
    if duration is not None:
        hours, minutes = divmod(max(0, round(duration.total_seconds() / 60)), 60)
        average = f"{hours}h {minutes:02d}m"
    by_status = dict(Ticket.objects.values("status").annotate(count=Count("pk")).values_list("status", "count"))
    by_sector = dict(Ticket.objects.values("sector").annotate(count=Count("pk")).values_list("sector", "count"))
    days = [start + timedelta(days=offset) for offset in range(14)]
    trend = dict(Ticket.objects.filter(created_at__date__range=(start, today))
                 .annotate(day=TruncDate("created_at")).values("day").annotate(count=Count("pk"))
                 .values_list("day", "count"))
    sectors = sorted(
        ((label, by_sector.get(code, 0)) for code, label in Ticket.Sector.choices),
        key=lambda item: -item[1],
    )
    peak = max((value for _, value in sectors), default=1) or 1
    return render(request, "helpdesk/dashboard.html", {
        "kpis": [
            ("activity", "blue", "Chamados em aberto", totals["active"], "Inclui chamados em atendimento", "open"),
            ("clock", "amber", "SLA vencido", totals["overdue"], "Chamados que passaram do prazo", "overdue"),
            ("check", "green", "Resolvidos hoje", totals["resolved_today"], "Concluídos desde as 00h", "resolved"),
            ("timer", "violet", "Tempo médio de resolução", average, "Média de todos os resolvidos", "average"),
        ],
        "charts": {
            "status": [by_status.get(code, 0) for code in Ticket.Status.values],
            "statusLabels": Ticket.Status.labels,
            "days": [day.strftime("%d/%m") for day in days],
            "trend": [trend.get(day, 0) for day in days],
        },
        "statuses": [(label, by_status.get(code, 0), code) for code, label in Ticket.Status.choices],
        "sectors": [(label, value, round(100 * value / peak)) for label, value in sectors],
        "total_tickets": sum(by_status.values()),
        "recent_tickets": Ticket.objects.select_related("assignee")[:5],
        "initial_devices": status_snapshot(),
        "monitor_demo": settings.MONITOR_DEMO,
    })


@login_required
def monitoring_list(request):
    return render(request, "helpdesk/monitoring_list.html", {
        "devices": status_snapshot(),
        "monitor_demo": settings.MONITOR_DEMO,
    })


@login_required
def device_history(request, pk):
    device = get_object_or_404(Device, pk=pk, enabled=True)
    results = device.results.filter(simulated=settings.MONITOR_DEMO)
    return render(request, "helpdesk/device_history.html", {
        "device": device,
        "monitor_demo": settings.MONITOR_DEMO,
        "page_obj": Paginator(results, 20).get_page(request.GET.get("page")),
    })


@login_required
def ticket_list(request):
    tickets = Ticket.objects.select_related("requester", "assignee")
    search = request.GET.get("q", "").strip()[:180]
    if search:
        matches = Q(title__icontains=search) | Q(description__icontains=search)
        number = search.removeprefix("#")
        if number.isascii() and number.isdigit() and len(number) <= 18:
            matches |= Q(pk=int(number))
        tickets = tickets.filter(matches)
    filters = []
    for field, options, label in (
        ("status", Ticket.Status, "Status"),
        ("priority", Ticket.Priority, "Prioridade"),
        ("sector", Ticket.Sector, "Setor"),
        ("category", Ticket.Category, "Categoria"),
    ):
        selected = request.GET.get(field, "")
        if selected in options.values:
            tickets = tickets.filter(**{field: selected})
        filters.append((field, options.choices, selected, label))
    return render(request, "helpdesk/ticket_list.html", {
        "page_obj": Paginator(tickets, 20).get_page(request.GET.get("page")),
        "filters": filters,
        "search": search,
    })


@login_required
def ticket_create(request):
    form = TicketForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        ticket = form.save(commit=False)
        ticket.requester = request.user
        ticket.save()
        return redirect("ticket_detail", pk=ticket.pk)
    return render(request, "helpdesk/ticket_form.html", {"form": form})


@login_required
def ticket_detail(request, pk):
    ticket = get_object_or_404(Ticket.objects.select_related("requester", "assignee"), pk=pk)
    update_form = TicketUpdateForm(instance=ticket)
    comment_form = CommentForm()
    if request.method == "POST":
        if request.POST.get("action") == "status":
            update_form = TicketUpdateForm(request.POST, instance=ticket)
            if update_form.is_valid():
                update_form.save()
                return redirect("ticket_detail", pk=pk)
        elif request.POST.get("action") == "comment":
            comment_form = CommentForm(request.POST)
            if comment_form.is_valid():
                comment = comment_form.save(commit=False)
                comment.ticket = ticket
                comment.author = request.user
                comment.save()
                return redirect("ticket_detail", pk=pk)
    return render(request, "helpdesk/ticket_detail.html", {
        "ticket": ticket,
        "comments": ticket.comments.select_related("author"),
        "update_form": update_form,
        "comment_form": comment_form,
    })
