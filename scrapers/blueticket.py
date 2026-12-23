"""Blueticket — SPA que só responde a navegador, então usa Chrome.

O filtro de cidade do site trabalha por REGIÃO: Itajaí, Brusque, BC, Blumenau
etc. devolvem exatamente a mesma lista. Por isso basta uma carga por região,
e não uma por cidade.
"""
import urllib.parse

from .datas import parse_periodo
from .evento import Evento
from .helpers import canonizar_cidade
from .navegador import esperar
from .rede import LayoutMudou

NOME = "Blueticket"
BASE_URL = "https://www.blueticket.com.br"
CATEGORIAS = ["Baladas", "Festivais", "Shows Nacionais"]

_JS_CARDS = """
const t = (c, s) => (c.querySelector(s)?.innerText || '').trim();
return {
  cards: [...document.querySelectorAll('a.event-card')].map(c => ({
    link: c.href, nome: t(c, '.event-card__title'), local: t(c, '.event-card__venue'),
    cidade: t(c, '.event-card__city'), data: t(c, '.event-card__date'), hora: t(c, '.event-card__time'),
    imagem: c.querySelector('img')?.src || '',
  })),
  vazio: document.body.innerText.includes('Nenhum evento'),
};
"""


def regiao(cidade: str) -> str:
    """Cidade que representa a região na busca do site."""
    return "Florianópolis" if cidade == "Florianópolis" else "Itajaí"


def buscar(driver, alvo, cancelar) -> list[Evento]:
    eventos = {}
    for categoria in CATEGORIAS:
        if cancelar.is_set():
            break
        params = urllib.parse.urlencode({"q": "", "category": categoria, "city": f"{alvo}, SC"})
        driver.get(f"{BASE_URL}/search?{params}")

        def pronto():
            r = driver.execute_script(_JS_CARDS)
            return r if r["cards"] or r["vazio"] else None

        r = esperar(pronto, cancelar)
        if r is None:
            if cancelar.is_set():
                break
            raise LayoutMudou(f"nenhum card em {categoria}")
        if r["cards"] and not any(c["nome"] for c in r["cards"]):
            raise LayoutMudou("os cards existem, mas o título mudou de lugar")

        for c in r["cards"]:
            inicio, fim = parse_periodo(c["data"])
            # O mesmo evento aparece em mais de uma categoria: fica a primeira
            eventos.setdefault(c["link"], Evento(
                nome=c["nome"], site=NOME, link=c["link"], data=inicio, data_fim=fim,
                hora=c["hora"], local=c["local"], cidade=canonizar_cidade(c["cidade"]),
                categoria=categoria, imagem=c["imagem"],
            ))
    return list(eventos.values())
