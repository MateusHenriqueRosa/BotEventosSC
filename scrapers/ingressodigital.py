"""Ingresso Digital — busca paginada por estado, com o gênero em cada card."""
from bs4 import BeautifulSoup

from .datas import parse_periodo
from .evento import Evento
from .helpers import canonizar_cidade
from .rede import LayoutMudou, baixar

NOME = "Ingresso Digital"
URL = "https://www.ingressodigital.com/pesquisa.php"
GENEROS = {"show", "festival", "festa", "balada"}
MAX_PAGINAS = 5


async def buscar(http, _alvo) -> list[Evento]:
    eventos, vistos = [], set()
    for pg in range(1, MAX_PAGINAS + 1):
        html = await baixar(http, URL, params={"busca": "S", "pg": pg, "txt_estado": "SC"})
        cards = BeautifulSoup(html, "html.parser").select("div.card-evento")
        if not cards and pg == 1 and "resultado" not in html:
            raise LayoutMudou("nenhum card na busca")

        novos = 0
        for c in cards:
            a, titulo = c.select_one("a[href*='/evento/']"), c.select_one(".titulo-card")
            if not a or not titulo or a["href"] in vistos:
                continue
            vistos.add(a["href"])
            novos += 1
            genero = c.select_one(".genero-evento-card")
            genero = genero.get_text(strip=True) if genero else ""
            if genero and genero.lower() not in GENEROS:
                continue
            quando = c.select_one(".data-evento")
            quando = quando.get_text(" ", strip=True) if quando else ""  # "10 de Fev às 21:00"
            cidade = c.select(".area-cont-card > p")
            img = c.select_one("img.card-evento-img")
            inicio, fim = parse_periodo(quando)
            eventos.append(Evento(
                nome=titulo.get_text(" ", strip=True), site=NOME, link=a["href"],
                data=inicio, data_fim=fim, hora=quando.partition(" às ")[2],
                cidade=canonizar_cidade(cidade[-1].get_text(" ", strip=True)) if cidade else "",
                categoria=genero, imagem=(img.get("data-src") or "") if img else "",
            ))
        if not novos:
            break
    return eventos
