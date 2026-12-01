import random
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from helpdesk.access import MANAGER, REQUESTER, TECHNICIAN
from helpdesk.models import Article, Comment, Device, Feedback, Ticket

DEMO_USERNAME = "demo"
DEMO_PASSWORD = "DemoHelpdesk2026!"

TITLES = [
    ("Impressora do administrativo sem conexão", "administrativo", "hardware"),
    ("Acesso ao portal de RH bloqueado", "rh", "acesso"),
    ("Falha de conexão no switch do 2º andar", "operacoes", "rede"),
    ("Instalação de cliente VPN", "ti", "software"),
    ("Sistema de ponto não carrega", "rh", "software"),
    ("Compartilhamento de rede não responde", "operacoes", "rede"),
    ("Segunda tela não reconhecida", "financeiro", "hardware"),
    ("Permissão para a pasta de relatórios", "financeiro", "acesso"),
    ("Inventário de notebooks da filial", "ti", "hardware"),
    ("Wi-Fi intermitente na recepção", "operacoes", "rede"),
    ("Criação de conta para nova contratação", "rh", "acesso"),
    ("Atualização do aplicativo de escalas", "operacoes", "software"),
    ("E-mail corporativo não sincroniza", "administrativo", "software"),
    ("Fila de documentos não processada", "financeiro", "software"),
    ("Leitor de crachá não reconhecido", "operacoes", "hardware"),
]

DEVICES = [
    ("Servidor de Aplicações", "servidor", "app-01.demo.invalid", 443, "up"),
    ("Switch Core", "switch", "sw-core.demo.invalid", 161, "up"),
    ("PostgreSQL Corporativo", "banco", "pg-01.demo.invalid", 5432, "up"),
    ("Switch do 2º Andar", "switch", "sw-02.demo.invalid", 161, "down"),
]

ARTICLES = [
    ("Como solicitar ou recuperar acessos", "acesso", "Informe o sistema, seu setor e a mensagem recebida. Nunca envie senhas."),
    ("O que verificar quando a VPN não conecta", "rede", "Confirme a conexão com a internet e anote o horário e o código do erro."),
    ("Notebook sem imagem no monitor externo", "hardware", "Confira a entrada no monitor, reconecte o cabo e teste a opção Duplicar."),
    ("Como pedir a instalação de um aplicativo", "software", "Informe o nome, a versão e a necessidade de negócio no chamado."),
    ("Dados para reportar indisponibilidade", "infra", "Informe o serviço, o horário aproximado e o impacto para os usuários."),
]


class Command(BaseCommand):
    help = "Cria dados fictícios em um banco local de demonstração."

    def handle(self, *args, **options):
        if not (settings.DEBUG and settings.MONITOR_DEMO):
            raise CommandError("Use apenas com DJANGO_DEBUG=1 e MONITOR_DEMO=1.")
        with transaction.atomic():
            demo = self.account(DEMO_USERNAME, "Equipe de TI", MANAGER)
            self.account("gestor", "Camila Santos", MANAGER)
            analyst = self.account("tecnico", "Marina Duarte", TECHNICIAN)
            requester = self.account("solicitante", "Rafael Costa", REQUESTER)
            if not Ticket.objects.filter(requester=demo).exists():
                self.seed_tickets(demo, analyst)
            if not requester.requested_tickets.exists():
                ticket = Ticket(title="Acesso ao portal de serviços", sector=Ticket.Sector.OPERACOES,
                                category=Ticket.Category.ACESSO, requester=requester,
                                description="Solicitação fictícia para demonstrar a jornada do solicitante.")
                ticket.save(actor=requester, notifications=False)
                ticket.assignee = analyst
                ticket.status = Ticket.Status.RESOLVED
                ticket.save(actor=analyst, notifications=False)
                Ticket(title="Configuração do acesso remoto", sector=Ticket.Sector.OPERACOES,
                       category=Ticket.Category.REDE, requester=requester, assignee=analyst,
                       description="Chamado fictício resolvido, disponível para avaliação na demo.",
                       status=Ticket.Status.RESOLVED, first_response_at=timezone.now()).save(
                    actor=analyst, notifications=False,
                )
            for ticket in Ticket.objects.filter(requester__in=[demo, requester], status__in=Ticket.FINAL_STATUSES):
                if ticket.title == "Configuração do acesso remoto" and ticket.requester_id == requester.pk:
                    continue
                Feedback.objects.get_or_create(ticket=ticket, defaults={"score": 4 + ticket.pk % 2,
                                                                         "body": "Atendimento registrado na demo."})
                if not ticket.audit_trail.exists():
                    ticket.save(actor=analyst, notifications=False)
            for title, category, body in ARTICLES:
                Article.objects.get_or_create(title=title, defaults={"category": category, "body": body})
            for name, kind, host, port, status in DEVICES:
                Device.objects.get_or_create(host=host, port=port, defaults={
                    "name": name, "kind": kind, "demo_status": status,
                })
        call_command("monitorar", once=True, stdout=self.stdout)
        self.stdout.write(self.style.SUCCESS("Ambiente de demonstração preparado."))

    def account(self, username, name, role):
        user, created = get_user_model().objects.get_or_create(username=username, defaults={"first_name": name})
        if created:
            user.set_password(DEMO_PASSWORD)
            user.save(update_fields=["password"])
        elif not user.check_password(DEMO_PASSWORD):
            raise CommandError(f"O usuário {username} já existe com outra senha; use uma base demo separada.")
        user.groups.add(Group.objects.get(name=role))
        return user

    def seed_tickets(self, demo, analyst):
        rng = random.Random(27)
        now = timezone.now()
        first = [
            (0, 0, Ticket.Status.OPEN, Ticket.Priority.MEDIUM),
            (1, 0, Ticket.Status.IN_PROGRESS, Ticket.Priority.HIGH),
            (2, 0, Ticket.Status.IN_PROGRESS, Ticket.Priority.CRITICAL),
            (3, 0, Ticket.Status.RESOLVED, Ticket.Priority.LOW),
            (4, 0, Ticket.Status.WAITING, Ticket.Priority.MEDIUM),
        ]
        data = first + [
            (rng.randrange(len(TITLES)), day,
             rng.choices(Ticket.Status.values, [2, 2, 1, 5, 4])[0], rng.choice(Ticket.Priority.values))
            for day in range(1, 14) for _ in range(rng.randint(2, 8))
        ]
        for index, (title_id, day, status, priority) in reversed(list(enumerate(data))):
            title, sector, category = TITLES[title_id]
            created = now - timedelta(days=day, minutes=min(index + 1, 140))
            if index == 2:
                created -= timedelta(hours=3)
            resolved = None
            if status in Ticket.FINAL_STATUSES:
                resolved = now if index == 3 else created + timedelta(minutes=rng.randint(25, 310))
            ticket = Ticket(
                title=title, sector=sector, category=category, priority=priority, status=status,
                requester=demo, assignee=analyst if status != Ticket.Status.OPEN else None,
                description="Solicitação fictícia registrada para demonstrar o fluxo de suporte de TI. "
                            "Validar o impacto com o solicitante e registrar o diagnóstico.",
                created_at=created, resolved_at=resolved,
                first_response_at=created + timedelta(minutes=20) if status != Ticket.Status.OPEN else None,
            )
            ticket.save(actor=demo, notifications=False)
            if index == 2:
                Comment.objects.create(ticket=ticket, author=demo, body="A equipe já iniciou a verificação.")
