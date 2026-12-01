from django.contrib import admin
from django import forms

from .models import Article, CheckResult, Comment, Device, Feedback, Ticket, TicketAudit


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "sector", "priority", "status", "assignee", "sla_deadline")
    list_filter = ("status", "priority", "sector", "category")
    search_fields = ("title", "description")
    readonly_fields = ("created_at", "updated_at", "resolved_at", "sla_deadline")

    def save_model(self, request, obj, form, change):
        obj.save(actor=request.user)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TicketAudit)
class TicketAuditAdmin(admin.ModelAdmin):
    list_display = ("ticket", "actor", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Comment)
admin.site.register(Article)
admin.site.register(Feedback)


class DeviceAdminForm(forms.ModelForm):
    class Meta:
        model = Device
        fields = "__all__"
        widgets = {"snmp_community": forms.PasswordInput()}

    def clean_snmp_community(self):
        return self.cleaned_data["snmp_community"] or self.instance.snmp_community


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    form = DeviceAdminForm
    list_display = ("name", "kind", "host", "port", "enabled")
    list_filter = ("kind", "enabled")
    search_fields = ("name", "host")


@admin.register(CheckResult)
class CheckResultAdmin(admin.ModelAdmin):
    list_display = ("device", "status", "latency_ms", "checked_at", "simulated")
    list_filter = ("status", "simulated", "device")
    readonly_fields = ("device", "status", "latency_ms", "details", "checked_at", "simulated")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
