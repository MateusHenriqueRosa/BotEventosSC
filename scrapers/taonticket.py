"""Tá On Ticket — bilheteria do grupo da Aura e do Playa (Praia Brava)."""
import re
import urllib.parse

from bs4 import BeautifulSoup

from .datas import parse_periodo
from .evento import Evento
from .helpers import canonizar_cidade
from .rede import LayoutMudou, baixar

NOME = "Tá On Ticket"
BASE_URL = "https://www.taonticket.com.br/"


async def buscar(http, _alvo) -> list[Evento]:
    html = await baixar(http, BASE_URL)
    eventos = {}
    for a in BeautifulSoup(html, "html.parser").select("a[href*='evento/']"):
        img, ps = a.select_one("img[alt]"), a.select("p")
        texto = a.get_text(" ", strip=True)
        dia = re.match(r"(\d{1,2})\s+([A-Za-zç]{3,})", texto)         # "27 Dez AURA APRESENTA..."
        if not img or len(ps) < 2 or not dia:
            continue
        link = urllib.parse.urljoin(BASE_URL, a["href"])
        inicio, _ = parse_periodo(dia.group(0))
        eventos.setdefault(link, Evento(
            nome=img["alt"].strip(), site=NOME, link=link, data=inicio,
            local=ps[0].get_text(" ", strip=True), cidade=canonizar_cidade(ps[1].get_text(" ", strip=True)),
            imagem=urllib.parse.urljoin(BASE_URL, img.get("src", "")),
        ))
    if not eventos and "Ingressos" not in html:
        raise LayoutMudou("nenhum card na página inicial")
    return list(eventos.values())
