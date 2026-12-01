from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .forms import CommentForm, TicketForm, TicketUpdateForm
from .models import Ticket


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
