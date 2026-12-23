"""Guichê Web — o CloudFront deles barra cliente que não seja navegador.

A página de busca é um Vue simples: em vez de raspar os cards, lê a lista que
ela já carregou em `app_gw.eventos`.
"""
from .datas import parse_periodo
from .evento import Evento
from .helpers import canonizar_cidade, slug
from .navegador import esperar
from .rede import LayoutMudou

NOME = "Guichê Web"
BASE_URL = "https://www.guicheweb.com.br"
IMAGENS = "https://s3.guicheweb.com.br/imagenseventos/"


def termo(cidade: str) -> str:
    """Termo de busca. "balneario-camboriu" não devolve nada no site, mas
    "camboriu" traz as duas cidades."""
    return "camboriu" if cidade == "Balneário Camboriú" else slug(cidade)


def buscar(driver, alvo, cancelar) -> list[Evento]:
    driver.get(f"{BASE_URL}/pesquisa/{alvo}")
    brutos = esperar(
        lambda: driver.execute_script("return window.app_gw && app_gw.loaded ? app_gw.eventos : null"),
        cancelar,
    )
    if brutos is None:
        if cancelar.is_set():
            return []
        raise LayoutMudou("a página não carregou a lista de eventos")

    eventos = []
    for e in brutos:
        continuo = e.get("evento_continuo") == "S"   # sem data fixa
        inicio, fim = (None, None) if continuo else parse_periodo(e.get("data") or "")
        eventos.append(Evento(
            nome=(e.get("nome") or "").strip(), site=NOME, link=e.get("url_amigavel") or "",
            data=inicio, data_fim=fim, local=(e.get("local") or "").strip(),
            cidade=canonizar_cidade(e.get("cidade") or ""),
            imagem=IMAGENS + e["img"] if e.get("img") else "",
        ))
    return eventos
