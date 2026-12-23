"""Bilheteria Digital — a página /SC lista o estado inteiro."""
from bs4 import BeautifulSoup

from .datas import parse_periodo
from .evento import Evento
from .helpers import canonizar_cidade
from .rede import LayoutMudou, baixar

NOME = "Bilheteria Digital"
BASE_URL = "https://www.bilheteriadigital.com"


async def buscar(http, _alvo) -> list[Evento]:
    html = await baixar(http, f"{BASE_URL}/SC")
    cards = BeautifulSoup(html, "html.parser").select("li.box-li-evento")
    if not cards and "Santa Catarina" not in html:
        raise LayoutMudou("a página do estado não é mais a mesma")

    def texto(card, seletor):
        el = card.select_one(seletor)
        return " ".join(el.get_text(" ", strip=True).split()) if el else ""

    eventos = []
    for c in cards:
        a, img = c.select_one("a[href]"), c.select_one("img")
        nome = texto(c, ".titulo-evento-thumb")
        if not a or not nome:
            continue
        inicio, fim = parse_periodo(texto(c, ".data-evento-div"))
        eventos.append(Evento(
            nome=nome, site=NOME, link=BASE_URL + a["href"], data=inicio, data_fim=fim,
            local=texto(c, ".local-box-evento"), cidade=canonizar_cidade(texto(c, ".cidade-box-evento")),
            imagem=(img.get("data-src") or img.get("src") or "") if img else "",
        ))
    return eventos
