"""Descobre casas/baladas consultando os sites e atualiza casas.json.

O mapa faz o !buscar/!recentes irem direto na cidade certa quando o usuário
digita o nome de uma casa. Rode de vez em quando para pegar casa nova.

Uso:
    python mapear_casas.py                       # todas as cidades, só mostra
    python mapear_casas.py Itajaí "Porto Belo"   # algumas cidades
    python mapear_casas.py --gravar              # grava as novas no JSON
"""
import asyncio
import json
import sys
from collections import Counter

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from scrapers import canonizar_cidade, coletar  # noqa: E402
from scrapers.casas import ARQUIVO_CASAS, ja_mapeada, serve_de_nome  # noqa: E402
from scrapers.helpers import casa_match, tokens_casa  # noqa: E402

CIDADES = ["Florianópolis", "Brusque", "Blumenau", "Balneário Camboriú", "Camboriú", "Itapema", "Porto Belo", "Itajaí"]


def juntar_variacoes(contagem: Counter) -> list[tuple[str, str, int]]:
    """"Panda Bar" e "Panda Bar BC" são a mesma casa: fica o nome mais curto,
    que é o que casa com as duas grafias."""
    unicas: list[list] = []
    for (cidade, nome), n in sorted(contagem.items(), key=lambda x: len(x[0][1])):
        igual = next((u for u in unicas if u[0] == cidade and casa_match(nome, tokens_casa(u[1]))), None)
        if igual:
            igual[2] += n
        else:
            unicas.append([cidade, nome, n])
    return sorted(map(tuple, unicas), key=lambda u: (u[0], -u[2], u[1]))


def gravar(novas):
    dados = json.loads(ARQUIVO_CASAS.read_text(encoding="utf-8"))
    dados["casas"] += [{"nome": nome, "cidade": cidade, "aliases": []} for cidade, nome, _ in novas]
    dados["casas"].sort(key=lambda c: (c["cidade"], c["nome"]))
    ARQUIVO_CASAS.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


async def main():
    alvos = [canonizar_cidade(a) for a in sys.argv[1:] if not a.startswith("--")] or CIDADES
    r = await coletar(alvos, asyncio.Event())
    print(f"{len(r.eventos)} eventos em {r.segundos:.0f}s")
    for site, erro in r.erros.items():
        print(f"  ❌ {site}: {erro}")

    contagem = Counter((e.cidade, e.local.strip()) for e in r.eventos if serve_de_nome(e.local.strip()))
    novas = [c for c in juntar_variacoes(contagem) if not ja_mapeada(c[1], c[0])]
    print(f"\n{len(contagem)} locais encontrados, {len(novas)} fora do mapa:")
    for cidade, nome, n in novas:
        print(f"  ＋ {cidade:20} {nome}  ({n} evento(s))")

    if novas and "--gravar" in sys.argv:
        gravar(novas)
        print(f"\n💾 Gravado em {ARQUIVO_CASAS} — revise os nomes e adicione aliases onde fizer sentido.")
    elif novas:
        print("\n(só mostrando: rode com --gravar para salvar)")


if __name__ == "__main__":
    asyncio.run(main())
