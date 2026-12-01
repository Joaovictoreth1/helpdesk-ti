from django.contrib import admin

from .models import Comment, Ticket


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "sector", "priority", "status", "assignee", "sla_deadline")
    list_filter = ("status", "priority", "sector", "category")
    search_fields = ("title", "description")
    readonly_fields = ("created_at", "updated_at", "resolved_at", "sla_deadline")


admin.site.register(Comment)
