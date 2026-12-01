from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, F, Q
from django.db.models.functions import Coalesce, TruncDate
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .access import visible_tickets, works_queue
from .forms import CommentForm, FeedbackForm, TicketForm, TicketUpdateForm
from .models import Article, Device, Feedback, Ticket, TicketAttachment
from .status import status_snapshot


@login_required
def dashboard(request):
    today = timezone.localdate()
    start = today - timedelta(days=13)
    now = timezone.now()
    active = ~Q(status__in=Ticket.FINAL_STATUSES)
    tickets = visible_tickets(request.user).annotate(sla_now=Coalesce("sla_paused_at", now))
    totals = tickets.aggregate(
        active=Count("pk", filter=active),
        overdue=Count("pk", filter=active & (
            Q(sla_deadline__lte=F("sla_now")) | Q(first_response_at__isnull=True, response_deadline__lte=F("sla_now"))
            | Q(first_response_at__gt=F("response_deadline"))
        )),
        resolved_today=Count("pk", filter=Q(resolved_at__date=today)),
        avg_resolution=Avg(F("resolved_at") - F("created_at")),
        csat=Avg("feedback__score"),
        feedback_count=Count("feedback"),
    )
    duration = totals.pop("avg_resolution")
    average = "—"
    if duration is not None:
        hours, minutes = divmod(max(0, round(duration.total_seconds() / 60)), 60)
        average = f"{hours}h {minutes:02d}m"
    by_status = dict(tickets.values("status").annotate(count=Count("pk")).values_list("status", "count"))
    by_sector = dict(tickets.values("sector").annotate(count=Count("pk")).values_list("sector", "count"))
    days = [start + timedelta(days=offset) for offset in range(14)]
    trend = dict(tickets.filter(created_at__date__range=(start, today))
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
        "recent_tickets": tickets.select_related("assignee")[:5],
        "initial_devices": status_snapshot(),
        "monitor_demo": settings.MONITOR_DEMO,
        "csat": totals["csat"],
        "feedback_count": totals["feedback_count"],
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
    tickets = visible_tickets(request.user).select_related("requester", "assignee")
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
    form = TicketForm(request.POST if request.method == "POST" else None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            ticket = form.save(commit=False)
            ticket.requester = request.user
            ticket.save(actor=request.user)
            save_attachment(form, ticket)
        messages.success(request, "Chamado registrado.")
        return redirect("ticket_detail", pk=ticket.pk)
    suggestions = {code: [{"title": article.title, "url": reverse("article_detail", args=[article.pk])}
                          for article in Article.objects.filter(category=code)[:3]]
                   for code in Ticket.Category.values}
    return render(request, "helpdesk/ticket_form.html", {"form": form, "suggestions": suggestions})


@login_required
def ticket_detail(request, pk):
    ticket = get_object_or_404(visible_tickets(request.user).select_related("requester", "assignee", "feedback"), pk=pk)
    operator = works_queue(request.user)
    update_form = TicketUpdateForm(instance=ticket)
    comment_form = CommentForm(operator=operator)
    feedback_form = FeedbackForm()
    can_rate = request.user.pk == ticket.requester_id and ticket.status in Ticket.FINAL_STATUSES
    if request.method == "POST":
        if request.POST.get("action") == "status":
            if not operator:
                raise PermissionDenied
            update_form = TicketUpdateForm(request.POST, instance=ticket)
            if update_form.is_valid():
                update_form.save(commit=False).save(actor=request.user, update_fields=["status", "assignee"])
                messages.success(request, "Chamado atualizado.")
                return redirect("ticket_detail", pk=pk)
        elif request.POST.get("action") == "comment":
            if request.POST.get("internal") and not operator:
                raise PermissionDenied
            comment_form = CommentForm(request.POST, request.FILES, operator=operator)
            if comment_form.is_valid():
                with transaction.atomic():
                    comment = comment_form.save(commit=False)
                    comment.ticket = ticket
                    comment.author = request.user
                    comment.save()
                    save_attachment(comment_form, ticket, comment)
                    if operator and not comment.internal:
                        register_response(ticket, request.user, comment.created_at)
                messages.success(request, "Comentário publicado.")
                return redirect("ticket_detail", pk=pk)
        elif request.POST.get("action") == "feedback":
            if not can_rate:
                raise PermissionDenied
            feedback_form = FeedbackForm(request.POST)
            if feedback_form.is_valid():
                with transaction.atomic():
                    current = Ticket.objects.select_for_update().get(pk=ticket.pk)
                    if current.status not in Ticket.FINAL_STATUSES:
                        raise PermissionDenied
                    Feedback.objects.get_or_create(ticket=ticket, defaults=feedback_form.cleaned_data)
                messages.success(request, "Avaliação registrada.")
                return redirect("ticket_detail", pk=pk)
    comments = ticket.comments.select_related("author").prefetch_related("attachments")
    return render(request, "helpdesk/ticket_detail.html", {
        "ticket": ticket,
        "comments": comments if operator else comments.filter(internal=False),
        "operator": operator,
        "update_form": update_form,
        "comment_form": comment_form,
        "feedback_form": feedback_form,
        "can_rate": can_rate and not hasattr(ticket, "feedback"),
        "attachments": ticket.attachments.filter(comment__isnull=True),
        "audit_trail": ticket.audit_trail.select_related("actor"),
        "articles": Article.objects.filter(category=ticket.category)[:3],
    })


def register_response(ticket, actor, responded_at):
    locked = Ticket.objects.select_for_update().get(pk=ticket.pk)
    if not locked.first_response_at:
        locked.first_response_at = responded_at
        locked.save(actor=actor, update_fields=["first_response_at"])


def save_attachment(form, ticket, comment=None):
    if upload := form.cleaned_data.get("attachment"):
        TicketAttachment.objects.create(ticket=ticket, comment=comment, file=upload, name=upload.name)


@login_required
def download_attachment(request, pk):
    attachment = get_object_or_404(TicketAttachment.objects.select_related("comment"),
                                   pk=pk, ticket__in=visible_tickets(request.user))
    if attachment.comment and attachment.comment.internal and not works_queue(request.user):
        raise Http404
    try:
        file = attachment.file.open("rb")
    except FileNotFoundError as exc:
        raise Http404 from exc
    return FileResponse(file, as_attachment=True, filename=attachment.name,
                        content_type="application/octet-stream", headers={"Cache-Control": "private, no-store"})


@login_required
def knowledge(request):
    search = request.GET.get("q", "").strip()[:160]
    category = request.GET.get("categoria", "")
    articles = Article.objects.all()
    if search:
        articles = articles.filter(Q(title__icontains=search) | Q(body__icontains=search))
    if category in Ticket.Category.values:
        articles = articles.filter(category=category)
    return render(request, "helpdesk/knowledge.html", {
        "articles": articles, "search": search, "category": category, "categories": Ticket.Category.choices,
    })


@login_required
def article_detail(request, pk):
    return render(request, "helpdesk/article_detail.html", {"article": get_object_or_404(Article, pk=pk)})


@login_required
def board(request):
    columns = {code: [] for code in Ticket.Status.values}
    for ticket in visible_tickets(request.user):
        columns[ticket.status].append(ticket)
    return render(request, "helpdesk/board.html", {
        "columns": [(code, label, columns[code]) for code, label in Ticket.Status.choices],
        "statuses": Ticket.Status.choices, "operator": works_queue(request.user),
    })


@login_required
@require_POST
def board_status(request, pk):
    ticket = get_object_or_404(visible_tickets(request.user), pk=pk)
    if not works_queue(request.user):
        raise PermissionDenied
    status = request.POST.get("status")
    if status not in Ticket.Status.values:
        return JsonResponse({"erro": "Status inválido."}, status=400)
    ticket.status = status
    ticket.save(actor=request.user, update_fields=["status"])
    if request.headers.get("Accept") == "application/json":
        state = ticket.sla_state
        return JsonResponse({"status": status, "sla_state": state, "sla_label": {
            "risco": "SLA em risco", "vencido": "SLA vencido", "pausado": "SLA pausado",
        }.get(state)})
    messages.success(request, "Status atualizado.")
    return redirect("board")
