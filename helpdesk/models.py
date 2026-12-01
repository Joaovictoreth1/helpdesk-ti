from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models, transaction
from django.utils import timezone

from .attachments import attachment_path, validate_upload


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
    RESPONSE_HOURS = {Priority.LOW: 8, Priority.MEDIUM: 4, Priority.HIGH: 2, Priority.CRITICAL: 0.5}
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
    response_deadline = models.DateTimeField("prazo de primeira resposta", editable=False, null=True)
    first_response_at = models.DateTimeField("primeira resposta em", editable=False, null=True)
    sla_paused_at = models.DateTimeField("SLA pausado em", editable=False, null=True)
    paused_duration = models.DurationField(default=timedelta, editable=False)
    response_pause = models.DurationField(default=timedelta, editable=False)
    escalated_at = models.DateTimeField("escalado em", editable=False, null=True)
    archived_at = models.DateTimeField("arquivado em", editable=False, null=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        verbose_name = "chamado"

    def __str__(self):
        return self.title

    @property
    def overdue(self):
        return self.sla_state == "vencido"

    @property
    def sla_state(self):
        if self.status in self.FINAL_STATUSES:
            return "concluido"
        now = self.sla_paused_at or timezone.now()
        deadlines = [(self.sla_deadline, self.SLA_HOURS[self.priority])]
        if self.response_deadline and self.first_response_at and self.first_response_at > self.response_deadline:
            return "vencido"
        if self.response_deadline and not self.first_response_at:
            deadlines.append((self.response_deadline, self.RESPONSE_HOURS[self.priority]))
        if any(now >= deadline for deadline, _ in deadlines):
            return "vencido"
        if self.sla_paused_at:
            return "pausado"
        if any(now >= deadline - timedelta(hours=hours * 0.2) for deadline, hours in deadlines):
            return "risco"
        return "normal"

    def _refresh_sla(self, old, actor, now):
        previous = old.status if old else None
        if self.status == self.Status.WAITING and not self.sla_paused_at:
            self.sla_paused_at = now
        elif self.status != self.Status.WAITING and self.sla_paused_at:
            pause = now - self.sla_paused_at
            self.paused_duration += pause
            if not self.first_response_at or self.first_response_at >= self.sla_paused_at:
                self.response_pause += min(self.first_response_at or now, now) - self.sla_paused_at
            self.sla_paused_at = None
        if actor and old and previous != self.status:
            self.first_response_at = self.first_response_at or now
        response_pause = self.response_pause
        if self.sla_paused_at and self.first_response_at and self.first_response_at >= self.sla_paused_at:
            response_pause += self.first_response_at - self.sla_paused_at
        self.response_deadline = self.created_at + timedelta(hours=self.RESPONSE_HOURS[self.priority]) + response_pause
        self.sla_deadline = self.created_at + timedelta(hours=self.SLA_HOURS[self.priority]) + self.paused_duration
        if self.status in self.FINAL_STATUSES:
            self.resolved_at = self.resolved_at or now
        else:
            self.resolved_at = None

    def save(self, *args, actor=None, notifications=True, **kwargs):
        from .notifications import notify

        with transaction.atomic():
            old = type(self).objects.select_for_update().filter(pk=self.pk).first() if self.pk else None
            fields = kwargs.get("update_fields")
            tracked = [field for field in self._meta.concrete_fields if not field.primary_key]
            if fields is not None:
                if not fields:
                    return
                for field in tracked:
                    if old and not ({field.name, field.attname} & set(fields)):
                        setattr(self, field.attname, getattr(old, field.attname))
                kwargs["update_fields"] = set(fields) | {
                    "updated_at", "sla_deadline", "response_deadline", "paused_duration", "response_pause",
                    "sla_paused_at", "first_response_at", "resolved_at",
                }
            self._refresh_sla(old, actor, timezone.now())
            super().save(*args, **kwargs)
            changes = {}
            for field in tracked:
                before = getattr(old, field.attname) if old else None
                after = getattr(self, field.attname)
                if before != after:
                    changes[field.name] = {"de": str(before) if before is not None else None,
                                           "para": str(after) if after is not None else None}
            if changes:
                TicketAudit.objects.create(ticket=self, actor=actor, changes=changes)
            if notifications:
                if not old:
                    notify(self, "Chamado aberto", [self.requester.email])
                elif old.status != self.status:
                    notify(self, "Status atualizado", [self.requester.email])
                if self.assignee_id and (not old or old.assignee_id != self.assignee_id):
                    notify(self, "Chamado atribuído", [self.assignee.email])


class TicketAudit(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="audit_trail")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    changes = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-pk")


class Comment(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name="autor")
    body = models.TextField("comentário", max_length=4000)
    internal = models.BooleanField("comentário interno", default=False)
    created_at = models.DateTimeField("criado em", auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = "comentário"

    def __str__(self):
        return f"Comentário no chamado #{self.ticket_id}"


class TicketAttachment(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="attachments")
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name="attachments", null=True, blank=True)
    file = models.FileField(upload_to=attachment_path, validators=[validate_upload])
    name = models.CharField(max_length=255)


class Feedback(models.Model):
    ticket = models.OneToOneField(Ticket, on_delete=models.CASCADE, related_name="feedback")
    score = models.PositiveSmallIntegerField("nota", choices=[(i, str(i)) for i in range(1, 6)])
    body = models.TextField("comentário da avaliação", max_length=2000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Article(models.Model):
    title = models.CharField("título", max_length=160)
    category = models.CharField("categoria", max_length=20, choices=Ticket.Category)
    body = models.TextField("conteúdo")

    class Meta:
        ordering = ("title", "pk")
        verbose_name = "artigo"

    def __str__(self):
        return self.title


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
