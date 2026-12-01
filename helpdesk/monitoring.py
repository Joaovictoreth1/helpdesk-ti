import asyncio
import ipaddress
import os
import socket
from contextlib import aclosing
from dataclasses import dataclass, field
from time import perf_counter

import psycopg
from asgiref.sync import async_to_sync
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from pyasn1.error import PyAsn1Error
from pysnmp.error import PySnmpError
from pysnmp.hlapi.v3arch.asyncio import (
    CommunityData, ContextData, ObjectIdentity, ObjectType, SnmpEngine,
    Udp6TransportTarget, UdpTransportTarget, get_cmd, walk_cmd,
)

from .models import CheckResult, Device, Ticket

TIMEOUT = 3
UPTIME_OID = "1.3.6.1.2.1.1.3.0"
NAME_OID = "1.3.6.1.2.1.1.5.0"
OPER_STATUS_OID = "1.3.6.1.2.1.2.2.1.8"
INTERFACE_LIMIT = 32


@dataclass(frozen=True)
class Reading:
    status: str
    latency_ms: float | None = None
    details: dict = field(default_factory=dict)


class ProbeError(Exception):
    pass


def tcp_details(device):
    with socket.create_connection((device.host, device.port), timeout=TIMEOUT):
        return {"protocol": "TCP"}


async def snmp_query(device, community):
    engine = SnmpEngine()
    try:
        try:
            ipv6 = ipaddress.ip_address(device.host).version == 6
        except ValueError:
            ipv6 = False
        transport = Udp6TransportTarget if ipv6 else UdpTransportTarget
        target = await transport.create((device.host, device.port), timeout=1, retries=1)
        args = (engine, CommunityData(community), target, ContextData())
        error, status, _, values = await get_cmd(
            *args, ObjectType(ObjectIdentity(UPTIME_OID)), ObjectType(ObjectIdentity(NAME_OID)),
            lookupMib=False,
        )
        if error or status or len(values) != 2:
            raise ProbeError("O switch não respondeu aos OIDs básicos de SNMP.")
        try:
            uptime = round(int(values[0][1]) / 100)
        except (TypeError, ValueError) as exc:
            raise ProbeError("O switch não informou o tempo ativo.") from exc
        details = {
            "protocol": "SNMP v2c", "uptime_seconds": uptime,
            "system_name": values[1][1].prettyPrint()[:128],
        }
        interfaces = {"up": 0, "down": 0, "other": 0}
        walk = walk_cmd(
            *args, ObjectType(ObjectIdentity(OPER_STATUS_OID)),
            lexicographicMode=False, maxRows=INTERFACE_LIMIT, lookupMib=False,
        )
        async with aclosing(walk):
            async for error, status, _, values in walk:
                if error or status:
                    details["interfaces_partial"] = True
                    break
                for _, value in values:
                    code = int(value)
                    interfaces[{1: "up", 2: "down"}.get(code, "other")] += 1
        details["interfaces"] = interfaces
        if sum(interfaces.values()) >= INTERFACE_LIMIT:
            details["interfaces_partial"] = True
        return details
    finally:
        engine.close_dispatcher()


async def timed_snmp(device, community):
    return await asyncio.wait_for(snmp_query(device, community), timeout=8)


def switch_details(device):
    community = device.snmp_community
    if device.credential_key:
        community = os.getenv(f"MONITOR_{device.credential_key}_COMMUNITY", community)
    if not community:
        return tcp_details(device)
    return async_to_sync(timed_snmp)(device, community)


def database_details(device):
    if not device.credential_key:
        raise ProbeError("Configure a referência de credenciais do banco.")
    prefix = f"MONITOR_{device.credential_key}_"
    user = os.getenv(prefix + "USER")
    password = os.getenv(prefix + "PASSWORD")
    database = os.getenv(prefix + "DBNAME")
    if not all((user, password, database)):
        raise ProbeError("Configure usuário, senha e nome do banco no ambiente.")
    with psycopg.connect(
        host=device.host, port=device.port, user=user, password=password,
        dbname=database, connect_timeout=TIMEOUT, options="-c statement_timeout=3000",
        sslmode=os.getenv(prefix + "SSLMODE", "verify-full"),
        sslrootcert=os.getenv(prefix + "SSLROOTCERT", "") or None,
    ) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT 1, version(), (SELECT count(*) FROM pg_stat_activity "
                       "WHERE state = 'active' AND datname = current_database())")
        health, version, active = cursor.fetchone()
    if health != 1:
        raise ProbeError("A consulta de saúde do banco não retornou o valor esperado.")
    return {"protocol": "PostgreSQL", "version": version, "active_connections": active}


def demo_reading(device):
    if device.demo_status == CheckResult.Status.DOWN:
        return Reading(CheckResult.Status.DOWN, details={"error": "Conexão indisponível (simulação)."})
    minute = timezone.now().minute
    latency = (3, 8, 12)[(device.pk or 0) % 3] + minute % 4
    details = {
        Device.Type.SERVER: {"protocol": "TCP"},
        Device.Type.SWITCH: {
            "protocol": "SNMP v2c", "uptime_seconds": 691200, "system_name": "sw-core-demo",
            "interfaces": {"up": 22, "down": 2, "other": 0},
        },
        Device.Type.DATABASE: {"protocol": "PostgreSQL", "version": "PostgreSQL 16 (simulado)",
                               "active_connections": 4},
    }
    return Reading(CheckResult.Status.UP, latency, details[device.kind])


def run_probe(device):
    if settings.MONITOR_DEMO:
        return demo_reading(device)
    start = perf_counter()
    try:
        details = {
            Device.Type.SERVER: tcp_details,
            Device.Type.SWITCH: switch_details,
            Device.Type.DATABASE: database_details,
        }[device.kind](device)
    except ProbeError as exc:
        return Reading(CheckResult.Status.DOWN, details={"error": str(exc)})
    except (OSError, ValueError, psycopg.Error, PySnmpError, PyAsn1Error):
        return Reading(CheckResult.Status.DOWN, details={"error": "Falha na verificação de conectividade."})
    return Reading(CheckResult.Status.UP, round((perf_counter() - start) * 1000, 1), details)


def record_probe(device, reading):
    with transaction.atomic():
        locked = Device.objects.select_for_update().filter(pk=device.pk, enabled=True).first()
        if locked is None:
            return None, None
        previous = locked.results.filter(simulated=settings.MONITOR_DEMO).first()
        result = locked.results.create(status=reading.status, latency_ms=reading.latency_ms,
                                       details=reading.details, simulated=settings.MONITOR_DEMO)
        ticket = None
        if (settings.MONITOR_AUTO_TICKET and reading.status == CheckResult.Status.DOWN
                and (previous is None or previous.status != CheckResult.Status.DOWN)):
            requester, created = get_user_model().objects.get_or_create(
                username="monitor-infra", defaults={"is_active": False},
            )
            if created:
                requester.set_unusable_password()
                requester.save(update_fields=["password"])
            ticket = Ticket.objects.create(
                title=f"[{'Simulação' if settings.MONITOR_DEMO else 'Incidente'}] {locked.name} indisponível",
                description=f"O monitor detectou indisponibilidade em {locked.name}. "
                            "Valide a conectividade e registre o diagnóstico neste chamado.",
                sector=Ticket.Sector.TI, category=Ticket.Category.INFRA,
                priority=Ticket.Priority.CRITICAL, requester=requester,
            )
        return result, ticket
