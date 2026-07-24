"""Descobre casas/baladas por cidade rodando os scrapers e atualiza casas.json.

O `casas.json` faz o !buscar/!recentes irem direto na cidade certa quando o
usuário digita o nome de uma casa. Este script mantém esse mapa vivo: roda os
scrapers de verdade, extrai o nome da casa do campo "local" de cada evento e
mostra o que ainda não está mapeado.

Uso:
    python mapear_casas.py                     # todas as cidades padrão (demorado)
    python mapear_casas.py Itajaí              # uma cidade
    python mapear_casas.py Itajaí Camboriú     # algumas cidades
    python mapear_casas.py Itajaí --gravar     # grava as novas casas no JSON

Sem --gravar ele só mostra o que encontrou (dry-run).
"""
import asyncio
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import discord


class MockEmbed:
    def __init__(self, **kw):
        self.title = kw.get("title", "")
        self.description = kw.get("description", "")
        self.url = kw.get("url", "")
        self.footer_text = ""

    def set_footer(self, text=""):
        self.footer_text = text

    def set_image(self, url=""):
        pass

    def add_field(self, name="", value="", inline=False):
        pass


discord.Embed = MockEmbed

from scrapers import (  # noqa: E402
    ColetorCanal,
    buscar_aquitemingressos,
    buscar_bilheteriadigital,
    buscar_blueticket,
    buscar_eticketcenter,
    buscar_guicheweb,
    buscar_ingressodigital,
    buscar_minhaentrada,
    buscar_pensanoevento,
    canonizar_cidade,
    criar_driver,
    nome_da_casa,
    resetar_driver,
)
from scrapers.casas import ARQUIVO_CASAS, ja_mapeada  # noqa: E402

CIDADES_PADRAO = [
    "Florianópolis", "Brusque", "Blumenau", "Balneário Camboriú",
    "Camboriú", "Itapema", "Porto Belo", "Itajaí",
]

POR_CIDADE = [
    ("Blueticket", buscar_blueticket),
    ("Guichê Web", buscar_guicheweb),
    ("Pensa no Evento", buscar_pensanoevento),
]
BULK = [
    ("Minha Entrada", buscar_minhaentrada),
    ("Bilheteria Digital", buscar_bilheteriadigital),
    ("Aqui Tem Ingressos", buscar_aquitemingressos),
    ("Ingresso Digital", buscar_ingressodigital),
    ("eTicket Center", buscar_eticketcenter),
]


async def casas_da_cidade(cidade, driver, cancelar):
    """Nomes de casa encontrados nos eventos daquela cidade."""
    coletor = ColetorCanal()

    for nome, fn in POR_CIDADE:
        resetar_driver(driver)
        try:
            await fn(coletor, cidade, driver, cancelar, set())
        except Exception as e:
            print(f"    ⚠️ {nome}: {e}")

    for nome, fn in BULK:
        resetar_driver(driver)
        try:
            await fn(coletor, [cidade], driver, cancelar, set())
        except Exception as e:
            print(f"    ⚠️ {nome}: {e}")

    encontradas = {}
    for ev in coletor.eventos:
        casa = nome_da_casa(ev.get("local", ""), cidade)
        if not casa or _descartar(casa):
            continue
        encontradas.setdefault(casa, 0)
        encontradas[casa] += 1
    return encontradas


def _descartar(nome: str) -> bool:
    """Nomes que não servem como chave do mapa."""
    # O próprio site corta nomes longos ("Centro de Convenções de F..."),
    # e um nome truncado casaria errado depois.
    if nome.rstrip().endswith(("...", "…")):
        return True
    # Sobra de formatação do embed que por acaso tenha escapado.
    if "**" in nome or "Categoria:" in nome:
        return True
    return False


def gravar(novas):
    """Acrescenta as casas novas ao casas.json, preservando o que já existe."""
    with open(ARQUIVO_CASAS, encoding="utf-8") as f:
        dados = json.load(f)

    # `ja_mapeada` consulta o JSON carregado no import, que não muda durante a
    # execução — sem isto, uma casa achada em duas cidades entraria duas vezes.
    existentes = {
        (c.get("nome", "").strip().lower(), c.get("cidade", ""))
        for c in dados["casas"]
    }
    for nome, cidade in novas:
        chave = (nome.strip().lower(), cidade)
        if chave in existentes:
            continue
        existentes.add(chave)
        dados["casas"].append({"nome": nome, "cidade": cidade, "aliases": []})

    dados["casas"].sort(key=lambda c: (c.get("cidade", ""), c.get("nome", "")))
    with open(ARQUIVO_CASAS, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
        f.write("\n")


async def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    deve_gravar = "--gravar" in sys.argv
    alvos = [canonizar_cidade(c) for c in args] if args else CIDADES_PADRAO

    print(f"🔎 Mapeando casas em: {', '.join(alvos)}")
    print(f"{'(dry-run — use --gravar para salvar)' if not deve_gravar else '(vai gravar no casas.json)'}\n")

    driver = criar_driver()
    cancelar = asyncio.Event()
    novas = []

    try:
        for cidade in alvos:
            print(f"\n{'='*70}\n🏙️  {cidade}\n{'='*70}")
            encontradas = await casas_da_cidade(cidade, driver, cancelar)
            if not encontradas:
                print("   (nenhuma casa identificada)")
                continue
            for casa, qtd in sorted(encontradas.items(), key=lambda x: -x[1]):
                conhecida = ja_mapeada(casa)
                marca = "✔ já mapeada" if conhecida else "＋ NOVA"
                print(f"   {marca:14} {casa}  ({qtd} evento(s))")
                if not conhecida:
                    novas.append((casa, cidade))
    finally:
        driver.quit()

    print(f"\n{'='*70}")
    if not novas:
        print("✅ Nada novo — o mapa já cobre as casas encontradas.")
        return

    print(f"＋ {len(novas)} casa(s) nova(s):")
    for nome, cidade in novas:
        print(f"   {nome}  ->  {cidade}")

    if deve_gravar:
        gravar(novas)
        print(f"\n💾 Gravado em {ARQUIVO_CASAS}")
        print("   Revise os nomes e adicione 'aliases' onde fizer sentido.")
    else:
        print("\n(dry-run: rode de novo com --gravar para salvar)")


if __name__ == "__main__":
    asyncio.run(main())
