from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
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


class Device(models.Model):
    class Type(models.TextChoices):
        SERVER = "servidor", "Servidor"
        SWITCH = "switch", "Switch"
        DATABASE = "banco", "Banco de dados"

    name = models.CharField("nome", max_length=100)
    kind = models.CharField("tipo", max_length=10, choices=Type)
    host = models.CharField("host", max_length=253, validators=[
        RegexValidator(r"\A(?:[a-zA-Z0-9][a-zA-Z0-9.-]*|[a-fA-F0-9]*:[a-fA-F0-9:.]+)\Z",
                       "Informe um endereço IP ou nome DNS, sem protocolo ou porta."),
    ])
    port = models.PositiveIntegerField("porta", validators=[MinValueValidator(1), MaxValueValidator(65535)])
    snmp_community = models.CharField("comunidade SNMP", max_length=128, blank=True)
    credential_key = models.CharField("referência de credenciais", max_length=32, blank=True, validators=[
        RegexValidator(r"\A[A-Z][A-Z0-9_]*\Z", "Use letras maiúsculas, números e sublinhado."),
    ])
    enabled = models.BooleanField("habilitado", default=True)
    demo_status = models.CharField(
        "status simulado", max_length=10, choices=[("up", "Operacional"), ("down", "Indisponível")],
        default="up",
    )

    class Meta:
        ordering = ("pk",)
        verbose_name = "dispositivo"

    def __str__(self):
        return self.name


class CheckResult(models.Model):
    class Status(models.TextChoices):
        UP = "up", "Operacional"
        DOWN = "down", "Indisponível"

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="results")
    status = models.CharField("status", max_length=10, choices=Status)
    latency_ms = models.FloatField("latência (ms)", null=True, blank=True)
    details = models.JSONField("detalhes", default=dict, blank=True)
    checked_at = models.DateTimeField("verificado em", auto_now_add=True)
    simulated = models.BooleanField("simulado", default=False)

    class Meta:
        ordering = ("-checked_at", "-pk")
        indexes = [models.Index(fields=("device", "simulated", "-checked_at", "-id"))]
        verbose_name = "resultado de verificação"
        verbose_name_plural = "resultados de verificação"

    def __str__(self):
        return f"{self.device}: {self.get_status_display()}"
