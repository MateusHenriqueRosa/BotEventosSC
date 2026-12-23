"""Check-up dos sites: consulta todos de verdade e mostra quem está quebrado.

Rode quando desconfiar de um site, ou depois de mexer num scraper. Sai com
código 1 se algum site falhou.

Uso:
    python test_scrapers.py                  # cidades-foco, só o resumo
    python test_scrapers.py Itajaí           # uma cidade
    python test_scrapers.py Itajaí gyt       # e lista os eventos de um site
"""
import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from scrapers import SITES, coletar  # noqa: E402
from scrapers.helpers import normalizar_texto  # noqa: E402

FOCO = ["Brusque", "Balneário Camboriú", "Camboriú", "Itajaí"]


async def main():
    cidades = [sys.argv[1]] if len(sys.argv) > 1 else FOCO
    site = normalizar_texto(sys.argv[2]) if len(sys.argv) > 2 else None
    r = await coletar(cidades, asyncio.Event())

    print(f"\n{', '.join(cidades)}: {len(r.eventos)} eventos em {r.segundos:.1f}s\n")
    print(f"{'site':20} {'lidos':>6} {'na lista':>9}")
    contagem = r.por_site()
    for nome, _ in SITES:
        if nome in r.erros:
            print(f"{nome:20} ❌ {r.erros[nome]}")
        else:
            print(f"{nome:20} {r.lidos.get(nome, 0):6} {contagem.get(nome, 0):9}")

    if site:
        print()
        for ev in r.eventos:
            if site in normalizar_texto(ev.site):
                print(f"{ev.quando()} | {ev.onde()} | {ev.nome}\n    {ev.link}")
    return 1 if r.erros else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
