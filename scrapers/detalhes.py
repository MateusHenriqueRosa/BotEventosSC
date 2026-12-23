"""Extrai lote, setores e preços da página de um ingresso.

Usado pelo !detalhes e pelo !recentes. A extração é genérica: procura padrões
de preço (R$), lote e palavras-chave de setor (pista, vip, feminino, masculino,
meia entrada, meia social...).

Quando o preço já vem no HTML, um GET resolve (`tiers_por_http`). Nos outros
sites o preço só aparece depois do JavaScript, e aí vai de Chrome
(`tiers_por_navegador`), lendo também iframes de mesma origem — o painel de
ingressos do Blueticket fica num iframe.
"""
import asyncio
import re
import time
import urllib.parse

from bs4 import BeautifulSoup
from selenium.webdriver.common.by import By

from .helpers import PRECO_RE, logger, preco_para_float
from .navegador import criar_driver, esperar, vaga_navegador
from .rede import baixar, baixar_json, criar_sessao

LOTE_RE = re.compile(r"\d+\s*[º°.]\s*lote|lote\s*:?\s*\d+|\d+[º°]\s*lote", re.IGNORECASE)
TAXA_RE = re.compile(r"\+\s*R\$\s*\d{1,3}(?:\.\d{3})*,\d{2}\s*(?:de\s*)?taxa", re.IGNORECASE)

# Marcadores que indicam o fim do nome do ingresso numa linha.
MARKER_RE = re.compile(
    r"(valor\s*:|saiba mais|lote\s*[:.]?\s*\d|\d+\s*[º°.]\s*lote|R\$|a partir de)",
    re.IGNORECASE,
)
# Ruído de UI a remover do nome.
NOISE_RE = re.compile(r"\b(comprar|esgotado|adicionar|selecione|indispon[íi]vel)\b", re.IGNORECASE)

# Palavras que indicam que a linha é um setor/tipo de ingresso.
KEYWORDS = re.compile(
    r"pista|vip|camarote|backstage|front\s?stage|feminin|masculin|"
    r"meia|inteira|social|open\s?bar|lounge|mesa|bistr|área|area|"
    r"passaporte|combo|day\s?use|cadeira|arquibancada|pel[uú]cia|"
    r"unissex|solidári|estudante|lote|setor|ingresso",
    re.IGNORECASE,
)

# JS que coleta linhas candidatas (com preço) no frame atual.
# Só aceita linhas com no máximo 2 ocorrências de preço (valor + taxa),
# para isolar UM tier por linha e não juntar vários setores num texto só.
_JS_COLETAR = r"""
const out = [];
const seen = new Set();
const els = document.querySelectorAll('body *');
for (const el of els) {
    let t = el.innerText;
    if (!t) continue;
    t = t.replace(/\s+/g, ' ').trim();
    if (t.length < 3 || t.length > 200) continue;
    const precos = t.match(/R\$\s*\d/g) || [];
    if (precos.length < 1 || precos.length > 2) continue;
    if (seen.has(t)) continue;
    seen.add(t);
    out.push(t);
}
return out;
"""

# Linhas que não são ingresso (carrinho, totais, etc.)
LIXO_RE = re.compile(r"^\s*(total|subtotal|valor\s*total|carrinho|frete|doa[çc][aã]o)\b", re.IGNORECASE)


def resumo_precos(tiers_por_evento) -> dict:
    """Estatísticas de preço a partir de listas de tiers.

    Recebe um iterável de listas de tiers e devolve
    {media, minimo, maximo, quantidade} — ou {} se não houver preço algum.
    """
    valores = []
    for tiers in tiers_por_evento:
        for t in tiers or []:
            v = preco_para_float(t.get("preco", ""))
            if v and v > 0:
                valores.append(v)
    if not valores:
        return {}
    return {
        "media": sum(valores) / len(valores),
        "minimo": min(valores),
        "maximo": max(valores),
        "quantidade": len(valores),
    }


def _coletar_linhas_frame(driver):
    try:
        return driver.execute_script(_JS_COLETAR) or []
    except Exception:
        return []


def _dedupe_substrings(linhas):
    """Remove linhas que são substring de outra maior (mantém a mais
    informativa, ex: a que tem o nome do setor além do preço)."""
    linhas = sorted(set(linhas), key=len, reverse=True)
    mantidas = []
    for l in linhas:
        if not any(l != m and l in m for m in mantidas):
            mantidas.append(l)
    return mantidas


def _parse_linha(linha):
    """Extrai (nome, preco, lote, taxa) de uma linha de ingresso."""
    precos = PRECO_RE.findall(linha)
    if not precos:
        return None
    preco = precos[0]

    taxa_m = TAXA_RE.search(linha)
    taxa = taxa_m.group(0) if taxa_m else ""

    lote_m = LOTE_RE.search(linha)
    lote = lote_m.group(0).strip() if lote_m else ""

    # nome = tudo antes do primeiro marcador (Lote/Valor/Saiba Mais/R$)
    m = MARKER_RE.search(linha)
    nome = linha[: m.start()] if m else linha[: linha.find(preco)]
    nome = re.sub(r"^\s*ingresso\s*:?\s*", "", nome, flags=re.IGNORECASE)
    nome = NOISE_RE.sub("", nome).strip(" -–—•·|:.")
    resumo = bool(re.search(r"a partir de", linha, re.IGNORECASE))
    return {"nome": nome, "preco": preco, "lote": lote, "taxa": taxa, "resumo": resumo}


def _linhas_para_tiers(linhas) -> list[dict]:
    """Transforma linhas de texto com preço em ingressos, sem repetição."""
    linhas = _dedupe_substrings(linhas)

    tiers = []
    vistos = set()
    for l in linhas:
        # só linhas que parecem tier de ingresso (tem keyword de setor/tipo)
        if not KEYWORDS.search(l):
            continue
        if LIXO_RE.match(l):
            continue
        parsed = _parse_linha(l)
        if not parsed:
            continue
        # ignora preço zerado (placeholders de carrinho)
        if parsed["preco"].replace(" ", "") in ("R$0,00",):
            continue
        chave = (parsed["nome"].lower(), parsed["preco"], parsed["lote"].lower())
        if chave in vistos:
            continue
        vistos.add(chave)
        tiers.append(parsed)

    # Descarta linhas-resumo ("a partir de R$ X") cujo preço já aparece
    # num tier detalhado (evita redundância), mas mantém quando o site só
    # oferece o resumo (ex: Bilheteria Digital).
    precos_detalhados = {t["preco"] for t in tiers if not t["resumo"]}
    tiers = [t for t in tiers if not (t["resumo"] and t["preco"] in precos_detalhados)]
    return tiers


# ── Pelo HTML ──────────────────────────────────────────────────────────────
# Sites em que o preço já vem na resposta do servidor
_PRECO_NO_HTML = ("gyt.com.br", "pandabar.com.br", "taonticket.com.br", "aquitemingressos.com.br")


def _tiers_gyt(soup) -> list[dict]:
    """GYT (e Panda Bar): "R$" e o valor ficam em elementos separados."""
    def texto(el, seletor):
        achado = el.select_one(seletor)
        return achado.get_text(" ", strip=True) if achado else ""

    tiers = []
    for lote in soup.select(".lote-card"):
        for linha in lote.select(".tipo-row"):
            valor = texto(linha, ".tipo-preco-valor")
            if not valor or preco_para_float(f"R$ {valor}") in (None, 0):
                continue
            nome, tipo = texto(lote, ".lote-title"), texto(linha, ".tipo-nome")
            taxa = PRECO_RE.search(texto(linha, ".tipo-preco-taxa"))
            tiers.append({
                "nome": nome if not tipo or tipo.lower() in ("ingresso", "geral") else f"{nome} - {tipo}",
                "preco": f"R$ {valor}",
                "lote": texto(lote, ".lote-subtitle"),
                "taxa": f"+ {taxa.group(0)} taxa" if taxa else "",
                "resumo": False,
            })
    return tiers


def tiers_do_html(html: str, host: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    if host.endswith(("gyt.com.br", "pandabar.com.br")):
        return _tiers_gyt(soup)
    linhas = []
    for el in soup.body.find_all(True) if soup.body else []:
        t = el.get_text(" ", strip=True)
        if 3 <= len(t) <= 200 and 1 <= len(re.findall(r"R\$\s*\d", t)) <= 2:
            linhas.append(re.sub(r"\s+", " ", t))
    return _linhas_para_tiers(linhas)


async def tiers_por_http(http, link: str) -> list[dict]:
    """Ingressos lidos do HTML; [] se o site não os entrega assim."""
    host = _host(link)
    if host not in _PRECO_NO_HTML:
        return []
    try:
        html = await baixar(http, link)
        return await asyncio.to_thread(tiers_do_html, html, host)
    except Exception as e:
        logger.info(f"Preço por HTTP falhou em {link}: {e}")
        return []


# ── Pelo navegador (bloqueante) ────────────────────────────────────────────
# Quem não adianta abrir: a Shotgun bloqueia robôs e o guia não vende ingresso
_SEM_PRECO = ("shotgun.live", "roteirobc.com.br")


def _host(link: str) -> str:
    return (urllib.parse.urlparse(link).hostname or "").removeprefix("www.")


# Carrinho da Ingresse: grupo > nome, data, "6º LOTE", "R$ 330,00", "+ taxa de serviço: R$ 42,90"
_INGRESSE = re.compile(
    r"^(?P<nome>[^\n]+)\n[^\n]*\d{2}/\d{2}/\d{2}[^\n]*\n(?:(?P<lote>[^\n]*lote[^\n]*)\n)?"
    r"(?:(?!R\$)[^\n]*\n){0,4}"            # nota do ingresso: "Necessário 1kg de alimento"
    r"(?P<preco>R\$ ?[\d.]+,\d{2})(?:\n\+ taxa de serviço: (?P<taxa>R\$ ?[\d.]+,\d{2}))?",
    re.IGNORECASE | re.MULTILINE,
)
# PeoplePass: "INGRESSO FEMININO PISTA" ... "Lote" / "3" ... "Pague R$ 105,00"
_PEOPLEPASS = re.compile(
    r"^(?P<nome>[^\n]+)\nCategoria\n(?:(?!\nCategoria\n).)*?\nLote\n(?P<lote>\d+)\n"
    r"(?:(?!\nCategoria\n).)*?Pague (?P<preco>R\$ ?[\d.]+,\d{2})",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)


def _tiers_da_regex(padrao, texto: str, grupo: str = "") -> list[dict]:
    # innerText traz linhas vazias no meio e espaço não separável em "R$ 160"
    texto = re.sub(r"\s*\n\s*", "\n", texto.replace("\xa0", " "))
    tiers = []
    for m in padrao.finditer(texto):
        campos = m.groupdict()
        lote, taxa = (campos.get("lote") or "").strip(), campos.get("taxa")
        tiers.append({
            "nome": f"{grupo} - {m['nome'].strip()}" if grupo else m["nome"].strip(),
            "preco": m["preco"],
            "lote": f"Lote {lote}" if lote.isdigit() else lote,
            "taxa": f"+ {taxa} taxa" if taxa else "",
            "resumo": False,
        })
    return tiers


def _ler_ingresse(driver) -> list[dict]:
    """O carrinho guarda cada grupo num painel recolhido: abre os fechados (só
    expande a lista, não põe nada no carrinho) e lê painel por painel."""
    tiers = []
    grupos = [b for b in driver.find_elements(By.CSS_SELECTOR, "button[aria-expanded]") if b.text.strip()]
    for botao in grupos:
        if botao.get_attribute("aria-expanded") == "false":
            driver.execute_script("arguments[0].click()", botao)
            time.sleep(0.6)
        # aria-controls só existe com o painel aberto
        texto = driver.execute_script(
            "return document.getElementById(arguments[0].getAttribute('aria-controls'))?.innerText || ''", botao
        )
        tiers += _tiers_da_regex(_INGRESSE, texto, botao.text.strip())
    return tiers


def _ler_peoplepass(driver) -> list[dict]:
    return _tiers_da_regex(_PEOPLEPASS, driver.find_element(By.TAG_NAME, "body").text)


_LEITORES = {"cart.ingresse.com": _ler_ingresse, "app.peoplepass.com.br": _ler_peoplepass}


async def _pagina_de_compra(http, link: str) -> str:
    """Endereço onde o preço aparece, quando não é o próprio link do evento."""
    host = _host(link)
    if host == "app.peoplepass.com.br":
        return re.sub(r"/sobre(?=$|\?)", "/ingressos", link)
    if host == "ingresse.com":
        slug = urllib.parse.urlparse(link).path.strip("/")
        try:
            dados = await baixar_json(http, f"https://api-site.ingresse.com/events/{slug}")
            return dados.get("externalLink") or link
        except Exception as e:
            logger.info(f"Ingresse: sem página de compra para {link}: {e}")
    return link


def _ler_pagina(driver) -> list[dict]:
    """Coleta linhas de ingresso do documento e de iframes same-origin."""
    linhas = _coletar_linhas_frame(driver)
    for i in range(len(driver.find_elements(By.TAG_NAME, "iframe"))):
        try:
            driver.switch_to.frame(i)
            linhas += _coletar_linhas_frame(driver)
        except Exception:
            pass                                 # iframe de outro domínio ou já removido
        finally:
            driver.switch_to.default_content()
    return _linhas_para_tiers(linhas)


# Página parada por este tempo e sem nenhum preço: não vai aparecer mais
_DESISTE_APOS = 2.5


def tiers_por_navegador(driver, link: str, cancelar, limite=9.0) -> list[dict]:
    """Abre a página e lê os ingressos assim que ela para de mudar.

    Sem pausa fixa: com preço na tela, bastam duas leituras iguais (~1s); sem
    preço, desiste quando o texto da página fica parado por um tempo.
    """
    driver.get(link)
    ler = _LEITORES.get(_host(link), _ler_pagina)
    anterior, texto, parado_desde = None, None, time.monotonic()

    def pronto():
        nonlocal anterior, texto, parado_desde
        atual = ler(driver)
        if atual and atual == anterior:
            return True
        novo = driver.execute_script("return document.readyState + document.body.innerText.length")
        if novo != texto or atual != anterior:
            parado_desde = time.monotonic()
        anterior, texto = atual, novo
        return time.monotonic() - parado_desde > _DESISTE_APOS

    esperar(pronto, cancelar, limite=limite, passo=0.4)
    return anterior or []


def ler_varios(paginas: dict[str, str], cancelar) -> dict[str, list[dict]]:
    """Preços de vários eventos num Chrome só ({link do evento: página a abrir}).
    Um link com erro não derruba os outros."""
    driver = criar_driver()
    achados = {}
    try:
        for link, pagina in paginas.items():
            if cancelar.is_set():
                break
            try:
                achados[link] = tiers_por_navegador(driver, pagina, cancelar)
            except Exception as e:
                logger.warning(f"Falha ao ler preços de {link}: {(str(e).splitlines() or [''])[0]}")
    finally:
        driver.quit()
    return achados


# ── Entrada única ──────────────────────────────────────────────────────────
VALIDADE_PRECO = 5 * 60       # segundos; lote vira rápido, então dura pouco
_precos: dict[str, tuple[float, list[dict]]] = {}


async def buscar_precos(links: list[str], cancelar, max_navegador: int = 12) -> dict[str, list[dict]]:
    """Ingressos de cada link: primeiro por HTTP (todos de uma vez), e só o
    que sobrar pelo Chrome — no máximo `max_navegador` páginas.

    Link que ficou de fora por causa do limite não aparece no resultado; o que
    foi lido e não tinha preço aparece com lista vazia.
    """
    agora = time.monotonic()
    links = [l for l in dict.fromkeys(links) if l]
    achados = {l: _precos[l][1] for l in links if l in _precos and agora - _precos[l][0] < VALIDADE_PRECO}
    faltam = [l for l in links if l not in achados]
    novos = {}

    async with criar_sessao() as http:
        for link, tiers in zip(faltam, await asyncio.gather(*(tiers_por_http(http, l) for l in faltam))):
            if tiers or _host(link) in _SEM_PRECO:
                novos[link] = tiers
        resto = [l for l in faltam if l not in novos][:max_navegador]
        resto = dict(zip(resto, await asyncio.gather(*(_pagina_de_compra(http, l) for l in resto))))

    if resto and not cancelar.is_set():
        async with vaga_navegador:
            novos |= await asyncio.to_thread(ler_varios, resto, cancelar)

    _precos.update({l: (agora, t) for l, t in novos.items() if t})
    return achados | novos
