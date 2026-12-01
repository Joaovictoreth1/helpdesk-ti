from time import sleep

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from helpdesk.models import Device
from helpdesk.monitoring import record_probe, run_probe


class Command(BaseCommand):
    help = "Verifica os dispositivos habilitados e salva o histórico de disponibilidade."

    def add_arguments(self, parser):
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument("--once", action="store_true", help="Executa uma rodada (padrão).")
        modes.add_argument("--loop", action="store_true", help="Executa periodicamente.")
        parser.add_argument("--interval", type=int, default=30, help="Intervalo em segundos no modo contínuo.")

    def handle(self, *args, **options):
        if options["interval"] < 1:
            raise CommandError("O intervalo deve ser de pelo menos um segundo.")
        try:
            while True:
                if options["loop"]:
                    close_old_connections()
                for device in Device.objects.filter(enabled=True):
                    reading = run_probe(device)
                    result, ticket = record_probe(device, reading)
                    if result:
                        self.stdout.write(f"{device.name}: {result.get_status_display()}")
                    if ticket:
                        self.stdout.write(f"Chamado crítico #{ticket.pk} aberto.")
                if not options["loop"]:
                    return
                sleep(options["interval"])
        except KeyboardInterrupt:
            self.stdout.write("Monitoramento encerrado.")
