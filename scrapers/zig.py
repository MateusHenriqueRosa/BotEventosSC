"""Zig Tickets — a lista do Brasil todo vem embutida na página."""
import json
import re
from datetime import datetime

from .evento import Evento
from .helpers import canonizar_cidade
from .rede import LayoutMudou, baixar

NOME = "Zig"
BASE_URL = "https://zig.tickets"
_NEXT = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


async def buscar(http, _alvo) -> list[Evento]:
    m = _NEXT.search(await baixar(http, f"{BASE_URL}/eventos/sc"))
    lista = json.loads(m.group(1))["props"]["pageProps"].get("events") if m else None
    if isinstance(lista, dict):
        lista = lista.get("events")
    if not lista:
        raise LayoutMudou("a página não traz mais a lista de eventos")

    eventos = []
    for e in lista:
        onde = e.get("event_location") or {}
        if onde.get("state") != "SC":
            continue
        inicio = datetime.fromisoformat(e["start_date"])
        fim = datetime.fromisoformat(e.get("end_date") or e["start_date"])
        eventos.append(Evento(
            nome=e["name"].strip(), site=NOME, link=f"{BASE_URL}/evento/{e['slug']}",
            data=inicio.date(), data_fim=fim.date() if (fim.date() - inicio.date()).days > 1 else None,
            hora=inicio.strftime("%H:%M"),
            local=onde.get("name") or (e.get("organization") or {}).get("name") or "",
            cidade=canonizar_cidade(onde.get("city") or ""),
            categoria=", ".join(c["name"] for c in e.get("event_subcategories") or [])[:80],
            imagem=e.get("vertical_banner") or e.get("banner") or "",
        ))
    return eventos
