"""Meaple — API pública, com filtro por cidade."""
from datetime import datetime

from .datas import FUSO_BR
from .evento import Evento
from .helpers import canonizar_cidade
from .rede import LayoutMudou, baixar_json

NOME = "Meaple"
API_URL = "https://api.meaple.com.br/v1/events"


async def buscar(http, cidade) -> list[Evento]:
    dados = await baixar_json(http, API_URL, params={"q": "", "city": cidade, "limit": 50})
    if "events" not in dados:
        raise LayoutMudou("a API não devolveu a lista de eventos")
    eventos = []
    for e in dados["events"]:
        if e.get("canceledAt") or e.get("status") != "PUBLISHED":
            continue
        canal, endereco = e.get("channel") or {}, e.get("address") or {}
        quando = datetime.fromisoformat(e["startsAt"].replace("Z", "+00:00")).astimezone(FUSO_BR)
        eventos.append(Evento(
            nome=e["name"].strip(), site=NOME,
            link=f"https://meaple.com.br/{canal.get('slug')}/{e['slug']}",
            data=quando.date(), hora=quando.strftime("%H:%M"),
            local=endereco.get("name") or canal.get("name") or "",
            cidade=canonizar_cidade(endereco.get("city") or ""),
            categoria=", ".join(c["name"] for c in e.get("categories") or []),
            imagem=(e.get("image") or {}).get("url") or "",
        ))
    return eventos
