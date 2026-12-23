"""Roteiro BC — guia local, usado para o que nenhuma bilheteria acima cobre.

É como o bot enxerga festa anunciada só no Instagram e casas que vendem em
plataforma fechada para robôs (Pista Clube na Shotgun, Shed no PeoplePass): a
redação deles publica a agenda em dados estruturados (schema.org), com o link
oficial de venda. O robots.txt libera a leitura, e o crédito vai no rodapé.

O agregador trata este guia como segunda fonte: se a festa já veio direto da
bilheteria, a versão do guia é descartada.
"""
import asyncio
import re
from datetime import date

from .evento import Evento
from .helpers import canonizar_cidade, normalizar_texto
from .rede import LayoutMudou, baixar, eventos_schema

NOME = "Roteiro BC"
BASE_URL = "https://www.roteirobc.com.br"

# Brusque não tem página própria no guia; os eventos de lá só saem no sitemap.
_BRUSQUE = re.compile(rf"{re.escape(BASE_URL)}/e/[a-z0-9-]*brusque[a-z0-9-]*")
_HORA = re.compile(r"(?:a partir das?|das|às)\s+(\d{1,2})h(\d{2})?")


def _evento(e: dict) -> Evento | None:
    onde = e.get("location") or {}
    endereco = onde.get("address") or {}
    if not isinstance(endereco, dict) or endereco.get("addressRegion") != "SC" or not e.get("startDate"):
        return None
    if str(e.get("eventStatus", "")).endswith("Cancelled"):
        return None
    oferta = e.get("offers") or {}
    if isinstance(oferta, list):
        oferta = oferta[0] if oferta else {}
    hora = _HORA.search(e.get("description") or "")
    imagem = e.get("image") or ""
    fim = date.fromisoformat(e["endDate"][:10]) if e.get("endDate") else None
    return Evento(
        nome=e["name"].strip(), site=NOME, link=oferta.get("url") or e.get("url") or "",
        data=date.fromisoformat(e["startDate"][:10]), data_fim=fim,
        hora=f"{int(hora.group(1)):02d}:{hora.group(2) or '00'}" if hora else "",
        local=onde.get("name") or "", cidade=canonizar_cidade(endereco.get("addressLocality") or ""),
        imagem=imagem[0] if isinstance(imagem, list) else imagem,
        preco_min=float(oferta["price"]) if float(oferta.get("price") or 0) > 0 else None,
        guia=True,
    )


async def buscar(http, _alvo) -> list[Evento]:
    noite, sitemap = await asyncio.gather(
        baixar(http, f"{BASE_URL}/vida-noturna"), baixar(http, f"{BASE_URL}/sitemap-eventos.xml")
    )
    brutos = eventos_schema(noite)
    if not brutos:
        raise LayoutMudou("a página de vida noturna não traz mais os dados estruturados")
    for html in await asyncio.gather(
        *(baixar(http, u) for u in dict.fromkeys(_BRUSQUE.findall(sitemap))), return_exceptions=True
    ):
        if isinstance(html, str):
            brutos += eventos_schema(html)
    # "Comedy" vem no nome da casa, não do evento: o guia mistura bar de comédia
    return [ev for ev in map(_evento, brutos) if ev and "comedy" not in normalizar_texto(ev.local)]
