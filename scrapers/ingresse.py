"""Ingresse — API pública do site (Surreal Park, P12...)."""
from datetime import datetime

from .datas import FUSO_BR
from .evento import Evento
from .helpers import canonizar_cidade
from .rede import LayoutMudou, baixar_json

NOME = "Ingresse"
API_URL = "https://api-site.ingresse.com/events/search"
MAX_PAGINAS = 5
POR_PAGINA = 100


async def buscar(http, _alvo) -> list[Evento]:
    eventos = {}
    for pagina in range(MAX_PAGINAS):
        dados = await baixar_json(http, API_URL, params={
            "company_id": 1, "iso_code": "BRA-SC", "order_by_date": "true",
            "size": POR_PAGINA, "offset": pagina * POR_PAGINA,
        })
        if "events" not in dados:
            raise LayoutMudou("a API não devolveu a lista de eventos")
        for e in dados["events"]:
            local = e.get("place") or {}
            # A API manda em UTC: 22h de Brasília vira 1h do dia seguinte
            quando = datetime.fromisoformat(e["session"]["dateTime"]).astimezone(FUSO_BR)
            eventos.setdefault(e["id"], Evento(
                nome=e["title"].strip(), site=NOME, link=f"https://www.ingresse.com/{e['slug']}/",
                data=quando.date(), hora=quando.strftime("%H:%M"),
                local=local.get("name") or "", cidade=canonizar_cidade(local.get("city") or ""),
                categoria=", ".join(c["name"] for c in e.get("categories") or [])[:80],
                imagem=(e.get("poster") or {}).get("large") or "",
            ))
        if len(dados["events"]) < POR_PAGINA:
            break
    return list(eventos.values())
