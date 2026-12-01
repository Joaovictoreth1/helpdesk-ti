import csv
from collections import defaultdict
from datetime import timedelta
from statistics import mean

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from .access import is_manager
from .models import Ticket


class RangeForm(forms.Form):
    start = forms.DateField(label="Abertos a partir de", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    end = forms.DateField(label="Abertos até", required=False, widget=forms.DateInput(attrs={"type": "date"}))

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["start"] > data["end"]:
            raise forms.ValidationError("A data inicial deve ser anterior ou igual à final.")
        return data


def metrics(tickets):
    completed = [ticket for ticket in tickets if ticket.resolved_at]
    compliant = [ticket for ticket in completed if ticket.resolved_at <= ticket.sla_deadline and (
        ticket.first_response_at and ticket.first_response_at <= ticket.response_deadline
    )]
    durations = [(ticket.resolved_at - ticket.created_at).total_seconds() / 3600 for ticket in completed]
    ratings = [ticket.feedback.score for ticket in tickets if hasattr(ticket, "feedback")]
    return {
        "total": len(tickets), "resolved": len(completed),
        "sla": round(100 * len(compliant) / len(completed), 1) if completed else None,
        "mttr": round(mean(durations), 1) if durations else None,
        "csat": round(mean(ratings), 2) if ratings else None,
    }


def safe_cell(value):
    value = str(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


@login_required
def reports(request):
    if not is_manager(request.user):
        raise PermissionDenied
    form = RangeForm(request.GET)
    tickets = Ticket.objects.filter(archived_at__isnull=True).select_related("assignee", "feedback")
    if form.is_valid():
        if start := form.cleaned_data["start"]:
            tickets = tickets.filter(created_at__date__gte=start)
        if end := form.cleaned_data["end"]:
            tickets = tickets.filter(created_at__date__lte=end)
    else:
        tickets = tickets.none()
    tickets = list(tickets)
    summaries = defaultdict(list)
    aging = {"Até 24 h": 0, "1 a 3 dias": 0, "3 a 7 dias": 0, "7 dias ou mais": 0}
    now = timezone.now()
    for ticket in tickets:
        assignee = ticket.assignee
        summaries[(ticket.assignee_id or 0, assignee.get_full_name() or assignee.username
                   if assignee else "Sem responsável")].append(ticket)
        if not ticket.resolved_at:
            age = now - ticket.created_at
            label = ("Até 24 h" if age < timedelta(days=1) else "1 a 3 dias" if age < timedelta(days=3)
                     else "3 a 7 dias" if age < timedelta(days=7) else "7 dias ou mais")
            aging[label] += 1
    overview = metrics(tickets)
    performance = [(name, metrics(group)) for (_, name), group in sorted(summaries.items())]
    if request.GET.get("format") == "csv" and form.is_valid():
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="relatorio-helpdesk.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["Responsável", "Total", "Resolvidos", "SLA (%)", "MTTR (h)", "CSAT"])
        for name, summary in [("Equipe", overview), *performance]:
            writer.writerow([safe_cell(name), *(summary[key] for key in ("total", "resolved", "sla", "mttr", "csat"))])
        writer.writerow([])
        writer.writerow(["Idade do backlog", "Chamados"])
        writer.writerows(aging.items())
        return response
    return render(request, "helpdesk/reports.html", {
        "form": form, "overview": overview, "performance": performance, "aging": aging,
    })
