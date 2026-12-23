"""Pensa no Evento — uma página por cidade, já com baladas, shows e eventos."""
import re

from bs4 import BeautifulSoup

from .datas import parse_periodo
from .evento import Evento
from .helpers import canonizar_cidade, slug
from .rede import LayoutMudou, baixar

NOME = "Pensa no Evento"
BASE_URL = "https://www.pensanoevento.com.br"
MAX_PAGINAS = 5


async def buscar(http, cidade) -> list[Evento]:
    eventos, vistos = [], set()
    for pagina in range(1, MAX_PAGINAS + 1):
        html = await baixar(http, f"{BASE_URL}/eventos/busca/{slug(cidade)}-sc", params={"page": pagina})
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select("a.eventoCard")
        if not cards and pagina == 1 and "nenhum evento" not in html.lower():
            raise LayoutMudou("nenhum card na página da cidade")

        novos = 0
        for c in cards:
            titulo = c.select_one(".eventoCard__title")
            if not titulo or c["href"] in vistos:
                continue
            vistos.add(c["href"])
            novos += 1
            # "27/12/2026 - Domingo - 20:00"
            quando = c.select_one(".eventoCard__content > div")
            quando = quando.get_text(" ", strip=True) if quando else ""
            hora = re.search(r"\b\d{1,2}:\d{2}\b", quando)
            local = c.select_one(".eventoCard__local")
            local = local.get_text(" ", strip=True) if local else ""
            casa, _, cid = local.rpartition(" - ")
            img = c.select_one("img")
            inicio, fim = parse_periodo(quando)
            eventos.append(Evento(
                nome=titulo.get_text(" ", strip=True), site=NOME, link=c["href"],
                data=inicio, data_fim=fim, hora=hora.group(0) if hora else "",
                local=casa, cidade=canonizar_cidade(cid or cidade),
                imagem=img.get("src", "") if img else "",
            ))
        if not novos:   # a paginação repete a última página quando acaba
            break
    return eventos
