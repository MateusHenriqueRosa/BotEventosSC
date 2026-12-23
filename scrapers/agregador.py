"""Consulta todos os sites ao mesmo tempo e devolve uma lista única, limpa.

Os sites HTTP rodam em paralelo; os que exigem Chrome dividem um navegador só,
numa thread à parte. O tempo total é o do site mais lento, não a soma.

Cada scraper expõe `buscar(...)` e recebe um "alvo", que é o menor pedido que
o site aceita: "*" (o site já devolve SC inteira), uma cidade ou uma região.
O resultado de cada alvo fica em cache por alguns minutos.
"""
import asyncio
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from . import (
    aquitemingressos, bilheteriadigital, blueticket, eticketcenter, guicheweb, gyt,
    ingresse, ingresso_nacional, ingressodigital, meaple, minhaentrada, pensanoevento,
    roteirobc, sympla, taonticket, zig,
)
from .datas import hoje_br
from .evento import Evento
from .helpers import canonizar_cidade, logger, nao_e_evento, normalizar_texto, titulo_bloqueado, tokens_casa
from .navegador import criar_driver, vaga_navegador
from .rede import LayoutMudou, criar_sessao

VALIDADE_CACHE = 10 * 60      # segundos
LIMITE_POR_SITE = 20          # segundos por alvo HTTP: site lento não segura a busca toda


@dataclass(frozen=True)
class Site:
    nome: str
    dominio: str
    modulo: object
    emoji: str
    cor: int
    alvo: Callable[[str], str] = lambda _cidade: "*"
    navegador: bool = False


_POR_CIDADE = lambda cidade: cidade  # noqa: E731

# A ordem importa: em festa repetida, vale o primeiro site da lista. O guia
# local fica por último para só completar o que as bilheterias não têm.
CATALOGO = [
    Site("Ingresso Nacional", "ingressonacional.com.br", ingresso_nacional, "🎭", 0x5865F2),
    Site("Blueticket", "blueticket.com.br", blueticket, "🪩", 0x1DA1F2, blueticket.regiao, navegador=True),
    Site("Guichê Web", "guicheweb.com.br", guicheweb, "🎟️", 0xE8431A, guicheweb.termo, navegador=True),
    Site("Pensa no Evento", "pensanoevento.com.br", pensanoevento, "🎉", 0xFF6B35, _POR_CIDADE),
    Site("GYT", "gyt.com.br", gyt, "🐼", 0xC2134A),
    Site("Tá On Ticket", "taonticket.com.br", taonticket, "🌊", 0x2563EB),
    Site("Ingresse", "ingresse.com", ingresse, "🔴", 0xFF1F2D),
    Site("Sympla", "sympla.com.br", sympla, "🔵", 0x0097FF, _POR_CIDADE),
    Site("Meaple", "meaple.com.br", meaple, "🍁", 0xF97316, _POR_CIDADE),
    Site("Zig", "zig.tickets", zig, "⚡", 0x7C3AED),
    Site("Aqui Tem Ingressos", "aquitemingressos.com.br", aquitemingressos, "🎫", 0xF5A623),
    Site("Minha Entrada", "minhaentrada.com.br", minhaentrada, "🎫", 0x00BFA5),
    Site("Bilheteria Digital", "bilheteriadigital.com", bilheteriadigital, "🎫", 0x6C3BF5),
    Site("Ingresso Digital", "ingressodigital.com", ingressodigital, "🎟️", 0x2196F3),
    Site("eTicket Center", "eticketcenter.com.br", eticketcenter, "🎫", 0xE91E63),
    Site("Roteiro BC", "roteirobc.com.br", roteirobc, "📰", 0x0EA5E9),
]
SITES = [(s.nome, s.dominio) for s in CATALOGO]
SITE_POR_NOME = {s.nome: s for s in CATALOGO}


@dataclass
class Resultado:
    eventos: list[Evento] = field(default_factory=list)
    lidos: dict[str, int] = field(default_factory=dict)     # site -> eventos lidos, antes dos filtros
    erros: dict[str, str] = field(default_factory=dict)     # site -> motivo da falha
    segundos: float = 0.0

    def por_site(self) -> dict[str, int]:
        contagem = dict.fromkeys(self.lidos, 0)
        for ev in self.eventos:
            contagem[ev.site] = contagem.get(ev.site, 0) + 1
        return contagem


# ── Cache ──────────────────────────────────────────────────────────────────
_cache: dict[tuple[str, str], tuple[float, list[Evento]]] = {}


def limpar_cache():
    _cache.clear()


def _do_cache(site: Site, alvo: str):
    guardado = _cache.get((site.nome, alvo))
    if guardado and time.monotonic() - guardado[0] < VALIDADE_CACHE:
        return guardado[1]
    return None


def _guardar(site: Site, alvo: str, eventos: list[Evento]):
    _cache[(site.nome, alvo)] = (time.monotonic(), eventos)


# ── Execução ───────────────────────────────────────────────────────────────
def _motivo(e: BaseException) -> str:
    if isinstance(e, LayoutMudou):
        return f"o site mudou ({e})"
    if isinstance(e, (asyncio.TimeoutError, TimeoutError)):
        return "demorou demais para responder"
    return (str(e).splitlines() or [""])[0][:120] or type(e).__name__


async def _alvo_http(http, site: Site, alvo: str) -> list[Evento]:
    eventos = _do_cache(site, alvo)
    if eventos is None:
        eventos = await asyncio.wait_for(site.modulo.buscar(http, alvo), LIMITE_POR_SITE)
        _guardar(site, alvo, eventos)
    return eventos


def _alvos_navegador(pedidos, cancelar) -> list:
    """Roda na thread. Devolve [(site, eventos | exceção)] para cada pedido."""
    driver = criar_driver()
    saida = []
    try:
        for site, alvo in pedidos:
            if cancelar.is_set():
                break
            try:
                eventos = site.modulo.buscar(driver, alvo, cancelar)
                if not cancelar.is_set():      # lista cortada no meio não vai pro cache
                    _guardar(site, alvo, eventos)
                saida.append((site, eventos))
            except Exception as e:             # um site fora do ar não derruba o outro
                saida.append((site, e))
    finally:
        driver.quit()
    return saida


async def _via_navegador(pedidos, cancelar) -> list:
    prontos, faltam = [], []
    for site, alvo in pedidos:
        eventos = _do_cache(site, alvo)
        prontos.append((site, eventos)) if eventos is not None else faltam.append((site, alvo))
    if faltam:
        async with vaga_navegador:
            try:
                prontos += await asyncio.to_thread(_alvos_navegador, faltam, cancelar)
            except Exception as e:             # o próprio Chrome não abriu
                prontos += [(site, e) for site in {s.nome: s for s, _ in faltam}.values()]
    return prontos


async def coletar(cidades: list[str], cancelar: asyncio.Event) -> Resultado:
    """Eventos futuros das cidades, sem repetição e em ordem de data."""
    inicio = time.monotonic()
    cidades = list(dict.fromkeys(canonizar_cidade(c) for c in cidades))
    pedidos = [
        (site, alvo) for site in CATALOGO for alvo in dict.fromkeys(site.alvo(c) for c in cidades)
    ]
    http_pedidos = [p for p in pedidos if not p[0].navegador]

    async def tudo():
        async with criar_sessao() as http:
            respostas, navegador = await asyncio.gather(
                asyncio.gather(*(_alvo_http(http, s, a) for s, a in http_pedidos), return_exceptions=True),
                _via_navegador([p for p in pedidos if p[0].navegador], cancelar),
            )
        return [(s, r) for (s, _), r in zip(http_pedidos, respostas)] + navegador

    trabalho, aviso = asyncio.create_task(tudo()), asyncio.create_task(cancelar.wait())
    try:
        await asyncio.wait({trabalho, aviso}, return_when=asyncio.FIRST_COMPLETED)
        if not trabalho.done():                # !parar no meio da busca
            trabalho.cancel()
            await asyncio.gather(trabalho, return_exceptions=True)
            return Resultado()
        respostas = trabalho.result()
    finally:
        aviso.cancel()

    r = Resultado()
    brutos: dict[str, list[Evento]] = {}
    for site, resposta in respostas:
        if isinstance(resposta, BaseException):
            r.erros[site.nome] = _motivo(resposta)
            logger.warning(f"{site.nome}: {_motivo(resposta)}")
        else:
            brutos.setdefault(site.nome, []).extend(resposta)
            r.lidos[site.nome] = r.lidos.get(site.nome, 0) + len(resposta)

    em_ordem = [ev for s in CATALOGO for ev in brutos.get(s.nome, [])]
    r.eventos = organizar(em_ordem, cidades)
    r.segundos = time.monotonic() - inicio
    logger.info(f"Coleta em {', '.join(cidades)}: {len(r.eventos)} eventos em {r.segundos:.1f}s")
    return r


# ── Limpeza ────────────────────────────────────────────────────────────────
def organizar(eventos: list[Evento], cidades: list[str]) -> list[Evento]:
    alvo = {normalizar_texto(c) for c in cidades}
    hoje = hoje_br()
    validos = [
        ev for ev in eventos
        if ev.nome
        and normalizar_texto(ev.cidade) in alvo
        and not titulo_bloqueado(ev.nome)
        and not nao_e_evento(ev.nome)
        and not (ev.data and (ev.data_fim or ev.data) < hoje)
    ]
    unicos = remover_repetidos(validos)
    # Sem data (página de casa, evento contínuo) vai para o fim
    return sorted(unicos, key=lambda e: (e.data is None, e.data or hoje, e.hora or "99", e.nome))


# Palavras que não ajudam a dizer se dois títulos são da mesma festa
_GENERICAS = set(
    "praia brava beach club balneario camboriu itajai brusque festa show noite apresenta verao summer "
    "dezembro janeiro fevereiro marco reveillon music park abre faz toca comanda casa bar 2026 2027".split()
)


def _palavras(texto: str) -> set[str]:
    return {t for t in tokens_casa(texto) if len(t) >= 4 and t not in _GENERICAS}


def _mesma_casa(a: str, b: str) -> bool:
    x, y = set(tokens_casa(a)), set(tokens_casa(b))
    return bool(x and y) and (x <= y or y <= x)


def _repete_no_guia(guia: Evento, ev: Evento) -> bool:
    """O guia dá manchete ("Heron Love comanda a segunda..."), a bilheteria dá
    o nome da festa. Conta como a mesma se casa e dia batem e há ao menos uma
    palavra forte em comum (em geral, o artista)."""
    return (
        guia.data == ev.data and _mesma_casa(guia.local, ev.local)
        and bool(_palavras(guia.nome) & _palavras(ev.nome))
    )


def remover_repetidos(eventos: list[Evento]) -> list[Evento]:
    unicos: list[Evento] = []
    por_chave: dict[str, Evento] = {}
    for ev in eventos:
        chaves = [k for k in (ev.chave_link(), ev.chave_nome()) if k]
        dono = next((por_chave[k] for k in chaves if k in por_chave), None)
        if dono is None and ev.guia:
            dono = next((u for u in unicos if not u.guia and _repete_no_guia(ev, u)), None)
        if dono is None:
            unicos.append(ev)
            dono = ev
        else:                                   # aproveita o que só a cópia traz
            dono.hora = dono.hora or ev.hora
            dono.preco_min = dono.preco_min or ev.preco_min
            dono.imagem = dono.imagem or ev.imagem
            dono.local = dono.local or ev.local
        for k in chaves:
            por_chave.setdefault(k, dono)
    return unicos


def site_do_link(link: str) -> str | None:
    """Nome do site se o link for de uma plataforma conhecida."""
    m = re.match(r"https?://([^/:?#@]+)(?:[/:?#]|$)", link.strip(), re.IGNORECASE)
    host = m.group(1).lower() if m else ""
    for nome, dominio in SITES + PLATAFORMAS_DO_GUIA:
        if host == dominio or host.endswith("." + dominio):
            return nome
    return None


# Bilheterias que o bot não raspa, mas que chegam pelos links do guia local —
# o !detalhes precisa aceitar todo link que o próprio bot manda.
PLATAFORMAS_DO_GUIA = [
    ("Panda Bar", "pandabar.com.br"),
    ("PeoplePass", "app.peoplepass.com.br"),
    ("Shotgun", "shotgun.live"),
    ("Articket", "articket.com.br"),
    ("Meu Ingresso", "meuingresso.com.br"),
    ("Vai de Ingresso", "vaideingresso.com.br"),
    ("Outgo", "outgo.com.br"),
    ("FS Tickets", "fstickets.app"),
    ("Q2 Ingressos", "q2ingressos.com.br"),
]
