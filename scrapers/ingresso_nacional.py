"""Ingresso Nacional — um JSON público com todos os eventos do site.

É o mesmo arquivo que a página inicial carrega (o campo de busca só filtra
essa lista no navegador), então uma requisição cobre todas as cidades. O
servidor redireciona quem chega sem Referer do próprio site.
"""
from datetime import datetime

from .datas import parse_periodo
from .evento import Evento
from .helpers import canonizar_cidade
from .rede import LayoutMudou, baixar_json

NOME = "Ingresso Nacional"
BASE_URL = "https://www.ingressonacional.com.br"
CDN_URL = "https://cdnin.blob.core.windows.net/cdn"

# IDCategoria do site. As ausentes (3 e 4: esporte, curso, feira, exposição)
# ficam de fora: o bot é de balada, festa e show.
CATEGORIAS = {"0": "Casa", "1": "Show", "2": "Balada", "7": "Réveillon"}

# Casa que preenche o campo "local" com slogan em vez do nome
LOCAIS = {"Entre o sol e a lua, você": "Isla Praia Brava"}


def link_do_evento(e: dict) -> str:
    """Monta a URL como a função direcionar() do site.

    IDCategoria 0 é a página de uma CASA (/{UrlCasa}); o resto é evento
    (/evento/{id}/{slug}). Usar a rota de casa para um evento cai na home.
    """
    if e["IDCategoria"] == "0":
        return f"{BASE_URL}/{e['UrlCasa']}" if e.get("UrlCasa") else ""
    return f"{BASE_URL}/evento/{e['IDEvento']}/{e.get('urlEvento') or ''}"


async def buscar(http, _alvo) -> list[Evento]:
    dados = await baixar_json(
        http, f"{BASE_URL}/api/paginas/eventos.php", headers={"Referer": f"{BASE_URL}/"}
    )
    brutos = (dados.get("sucesso") or {}).get("eventos")
    if not brutos:
        raise LayoutMudou("JSON sem a lista de eventos")

    eventos = []
    for e in brutos:
        if e.get("Estado") != "SC" or e.get("IDCategoria") not in CATEGORIAS or e.get("Cancelado"):
            continue
        # "Mes" traz o intervalo ("23 à 24 Set"); DataOrdem, o 1º dia com o ano certo.
        inicio, fim = parse_periodo(e.get("Mes") or "")
        if e.get("DataOrdem"):
            inicio = datetime.strptime(e["DataOrdem"], "%Y%m%d").date()
        local = (e.get("Local") or "").strip()
        eventos.append(Evento(
            nome=e["Nome"].strip(),
            site=NOME,
            link=link_do_evento(e),
            data=inicio,
            data_fim=fim,
            local=LOCAIS.get(local, local) or (e["Nome"].strip() if e["IDCategoria"] == "0" else ""),
            cidade=canonizar_cidade(e.get("Cidade") or ""),
            categoria=CATEGORIAS[e["IDCategoria"]],
            imagem=f"{CDN_URL}/{e['ImagemEvento']}" if e.get("ImagemEvento") else "",
        ))
    return eventos
