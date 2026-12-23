"""GYT (Get Your Ticket) — Hike, Panda Bar, Quina, Music Park BC, The Forest.

A home lista tudo, com data, preço e casa, mas sem a cidade. Ela sai do mapa
de casas; só para casa desconhecida abre a página do evento. São páginas de
~1 MB num servidor pequeno: abrir todas em paralelo levou o site a responder
em 35 segundos, então aqui é uma por vez.
"""
import re
from datetime import date

from bs4 import BeautifulSoup

from .casas import cidades_da_casa
from .evento import Evento
from .helpers import canonizar_cidade, logger, normalizar_texto, preco_para_float
from .rede import LayoutMudou, baixar, eventos_schema

NOME = "GYT"
BASE_URL = "https://gyt.com.br"
MAX_CONSULTAS = 4             # páginas de evento abertas por busca

# Produtores que cadastram só o endereço, sem o nome da casa
ENDERECOS = {
    "rua antonio lopes goncalves bast": ("The Forest", "Camboriú"),
    "r. jose francisco correia, 908": ("Music Park BC", "Balneário Camboriú"),
}
MESES = dict(zip("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), range(1, 13)))
_DATA = re.compile(r"(\d{1,2}) · ([A-Z]{3}) · (\d{4}) · (\d{1,2}:\d{2})")
# "..., Itajaí/SC - CEP 88306-800" ou "..., Camboriú, SC"
_CIDADE = re.compile(r"([^,—–]+?)\s*[/,]\s*SC\b")

_consultadas: dict[str, tuple[str, str]] = {}     # link -> (casa, cidade)


async def _consultar(http, link: str) -> tuple[str, str]:
    """(casa, cidade) lidos da página do evento, que traz o endereço inteiro."""
    if link not in _consultadas:
        # o JSON-LD está no <head>: não precisa baixar a página toda
        for e in eventos_schema(await baixar(http, link, max_bytes=60_000)):
            local = e.get("location") or {}
            m = _CIDADE.search(local.get("address") or "")
            casa = re.split(r"\s+[—–]\s+", local.get("name") or "")[0]
            _consultadas[link] = (casa, canonizar_cidade(m.group(1)) if m else "")
            break
    return _consultadas.get(link, ("", ""))


async def buscar(http, _alvo) -> list[Evento]:
    html = await baixar(http, f"{BASE_URL}/")
    eventos: dict[str, Evento] = {}
    consultas = 0
    for card in BeautifulSoup(html, "html.parser").select("a.gyt-card[href^='/e/']"):
        link = BASE_URL + card["href"]
        titulo, quando = card.select_one(".gyt-card-title"), _DATA.search(card.get_text(" ", strip=True))
        if link in eventos or not titulo or not quando:
            continue
        onde = card.select_one(".gyt-card-local")
        onde = onde.get_text(" ", strip=True) if onde else ""
        casa = re.split(r"\s+[—–]\s+", onde)[0].rstrip(". ")
        cidade = (cidades_da_casa(casa) or [""])[0]
        for trecho, conhecido in ENDERECOS.items():
            if normalizar_texto(onde).startswith(trecho):
                casa, cidade = conhecido
        if not cidade and (link in _consultadas or consultas < MAX_CONSULTAS):
            consultas += link not in _consultadas
            try:
                casa, cidade = await _consultar(http, link)
            except Exception as e:
                logger.info(f"GYT: não consegui a cidade de {link}: {e}")

        categoria, preco = card.select_one(".gyt-card-cat"), card.select_one(".gyt-card-selo")
        valor = preco.get_text(" ", strip=True) if preco else ""      # "a partir de R$ 60"
        valor = valor if "," in valor or not valor else f"{valor},00"
        imagem = re.search(r"url\('([^']+)'\)", str(card))
        eventos[link] = Evento(
            nome=titulo.get_text(" ", strip=True), site=NOME, link=link,
            data=date(int(quando[3]), MESES[quando[2]], int(quando[1])), hora=quando[4],
            local=casa, cidade=cidade,
            categoria=categoria.get_text(" ", strip=True) if categoria else "",
            imagem=BASE_URL + imagem.group(1).replace("&amp;", "&") if imagem else "",
            preco_min=preco_para_float(valor),
        )
    if not eventos:
        raise LayoutMudou("nenhum card na página inicial")
    return list(eventos.values())
