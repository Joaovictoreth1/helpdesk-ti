from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


class Ticket(models.Model):
    class Sector(models.TextChoices):
        OPERACOES = "operacoes", "Operações"
        TI = "ti", "Tecnologia"
        RH = "rh", "Recursos Humanos"
        FINANCEIRO = "financeiro", "Financeiro"
        ADMINISTRATIVO = "administrativo", "Administrativo"

    class Category(models.TextChoices):
        ACESSO = "acesso", "Acesso"
        HARDWARE = "hardware", "Hardware"
        SOFTWARE = "software", "Software"
        REDE = "rede", "Rede"
        INFRA = "infra", "Infraestrutura"

    class Priority(models.TextChoices):
        LOW = "baixa", "Baixa"
        MEDIUM = "media", "Média"
        HIGH = "alta", "Alta"
        CRITICAL = "critica", "Crítica"

    class Status(models.TextChoices):
        OPEN = "aberto", "Aberto"
        IN_PROGRESS = "andamento", "Em andamento"
        WAITING = "aguardando", "Aguardando"
        RESOLVED = "resolvido", "Resolvido"
        CLOSED = "fechado", "Fechado"

    SLA_HOURS = {Priority.LOW: 72, Priority.MEDIUM: 24, Priority.HIGH: 8, Priority.CRITICAL: 2}
    FINAL_STATUSES = (Status.RESOLVED, Status.CLOSED)

    title = models.CharField("título", max_length=180)
    description = models.TextField("descrição")
    sector = models.CharField("setor", max_length=20, choices=Sector)
    category = models.CharField("categoria", max_length=20, choices=Category)
    priority = models.CharField("prioridade", max_length=10, choices=Priority, default=Priority.MEDIUM)
    status = models.CharField("status", max_length=12, choices=Status, default=Status.OPEN)
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requested_tickets",
        verbose_name="solicitante",
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="assigned_tickets", verbose_name="responsável",
    )
    created_at = models.DateTimeField("criado em", default=timezone.now, editable=False, db_index=True)
    updated_at = models.DateTimeField("atualizado em", auto_now=True)
    resolved_at = models.DateTimeField("resolvido em", null=True, blank=True, editable=False)
    sla_deadline = models.DateTimeField("prazo de SLA", editable=False, db_index=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        verbose_name = "chamado"

    def __str__(self):
        return self.title

    @property
    def overdue(self):
        return self.status not in self.FINAL_STATUSES and self.sla_deadline < timezone.now()

    def save(self, *args, **kwargs):
        self.sla_deadline = self.created_at + timedelta(hours=self.SLA_HOURS[self.priority])
        if self.status in self.FINAL_STATUSES:
            self.resolved_at = self.resolved_at or timezone.now()
        else:
            self.resolved_at = None
        if (fields := kwargs.get("update_fields")):
            fields = set(fields) | {"updated_at"}
            if "priority" in fields:
                fields.add("sla_deadline")
            if "status" in fields:
                fields.add("resolved_at")
            kwargs["update_fields"] = fields
        return super().save(*args, **kwargs)


class Comment(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name="autor")
    body = models.TextField("comentário", max_length=4000)
    created_at = models.DateTimeField("criado em", auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = "comentário"

    def __str__(self):
        return f"Comentário no chamado #{self.ticket_id}"
