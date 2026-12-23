"""Acesso HTTP dos scrapers.

A maioria dos sites entrega os eventos no HTML ou num JSON público, então não
precisa de navegador: um GET leva décimos de segundo e vários rodam ao mesmo
tempo. Chrome fica só para quem recusa cliente que não seja navegador
(ver `navegador.py`).
"""
import asyncio
import json
import re

import aiohttp

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
)
_TIMEOUT = aiohttp.ClientTimeout(total=20, connect=8)
_LD_JSON = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S | re.I)


class LayoutMudou(Exception):
    """A página abriu, mas nada do que o scraper procura está lá.

    Separa "não há eventos" de "o site mudou e o scraper quebrou" — sem isso
    um scraper quebrado passa meses devolvendo zero sem ninguém perceber.
    """


def criar_sessao() -> aiohttp.ClientSession:
    return aiohttp.ClientSession(
        timeout=_TIMEOUT,
        headers={"User-Agent": USER_AGENT, "Accept-Language": "pt-BR,pt;q=0.9"},
        connector=aiohttp.TCPConnector(limit=30, limit_per_host=8),
    )


async def baixar(http, url, *, params=None, headers=None, max_bytes=None) -> str:
    """GET com uma nova tentativa em falha de rede ou erro 5xx.

    `max_bytes` lê só o começo da resposta — útil quando o que interessa está
    no <head> de uma página de 1 MB.
    """
    for tentativa in (1, 2):
        try:
            async with http.get(url, params=params, headers=headers) as r:
                if r.status >= 500 and tentativa == 1:
                    await asyncio.sleep(0.5)
                    continue
                r.raise_for_status()
                if max_bytes is None:
                    corpo = await r.read()
                else:
                    corpo = b""
                    while len(corpo) < max_bytes:
                        parte = await r.content.read(max_bytes - len(corpo))
                        if not parte:
                            break
                        corpo += parte
                return corpo.decode(r.charset or "utf-8", errors="replace")
        except (aiohttp.ClientConnectionError, asyncio.TimeoutError):
            if tentativa == 2:
                raise
            await asyncio.sleep(0.5)


async def baixar_json(http, url, *, params=None, headers=None):
    return json.loads((await baixar(http, url, params=params, headers=headers)).lstrip("\ufeff"))


def eventos_schema(html: str) -> list[dict]:
    """Todos os objetos schema.org do tipo Event embutidos na página."""
    achados = []

    def varrer(obj):
        if isinstance(obj, dict):
            if str(obj.get("@type", "")).endswith("Event"):
                achados.append(obj)
            for v in obj.values():
                varrer(v)
        elif isinstance(obj, list):
            for v in obj:
                varrer(v)

    for bloco in _LD_JSON.findall(html):
        try:
            varrer(json.loads(bloco, strict=False))
        except json.JSONDecodeError:
            continue
    return achados
