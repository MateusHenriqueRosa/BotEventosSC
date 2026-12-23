"""Aqui Tem Ingressos — bilheteria de Brusque e região, tudo numa página."""
import re

from bs4 import BeautifulSoup

from .datas import parse_periodo
from .evento import Evento
from .helpers import canonizar_cidade, normalizar_texto
from .rede import LayoutMudou, baixar

NOME = "Aqui Tem Ingressos"
BASE_URL = "https://www.aquitemingressos.com.br"


async def buscar(http, _alvo) -> list[Evento]:
    html = await baixar(http, f"{BASE_URL}/eventos/")
    cards = BeautifulSoup(html, "html.parser").select("div.product-card")
    if not cards and "eventos encontrados" not in html:
        raise LayoutMudou("nenhum card na lista de eventos")

    eventos = []
    for c in cards:
        a = c.select_one("a.card-link-title")
        # Card promocional fixo do site, não é um evento
        if not a or "seu evento" in normalizar_texto(a.get_text()):
            continue
        quando = c.select_one(".card-event-date")
        quando = quando.get_text(" ", strip=True) if quando else ""     # "Qui, 24/Dez às 22:30h"
        hora = re.search(r"às\s+(\d{1,2})(?::(\d{2}))?h", quando)
        onde = c.select_one("small")
        casa, _, cidade = (onde.get_text(" ", strip=True) if onde else "").rpartition(" - ")
        img = c.select_one("img")
        inicio, fim = parse_periodo(quando)
        eventos.append(Evento(
            nome=a.get_text(" ", strip=True), site=NOME, link=BASE_URL + a["href"],
            data=inicio, data_fim=fim, hora=f"{hora.group(1)}:{hora.group(2) or '00'}" if hora else "",
            local=casa, cidade=canonizar_cidade(cidade), imagem=img.get("src", "") if img else "",
        ))
    return eventos
