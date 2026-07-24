"""Teste de integração do !recentes: roda scrapers de verdade pelo ColetorCanal
e mostra a data que cada site devolveu, como ela foi interpretada e se cai na
janela de dias. Não precisa de Discord.

Uso:
    python test_recentes_real.py "Itajaí"
    python test_recentes_real.py "Itajaí" viva      # filtra por casa
"""
import asyncio
import sys
from datetime import date

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import discord


class MockEmbed:
    def __init__(self, **kw):
        self.title = kw.get("title", "")
        self.description = kw.get("description", "")
        self.url = kw.get("url", "")
        self.footer_text = ""
        self.fields = []

    def set_footer(self, text=""):
        self.footer_text = text

    def set_image(self, url=""):
        pass

    def add_field(self, name="", value="", inline=False):
        self.fields.append((name, value))


discord.Embed = MockEmbed

from scrapers import (  # noqa: E402
    JANELA_DIAS,
    ColetorCanal,
    buscar_blueticket,
    buscar_ingressonacional,
    buscar_pensanoevento,
    canonizar_cidade,
    casa_match,
    criar_driver,
    dentro_da_janela,
    fim_da_janela,
    formatar_data_br,
    parse_data_evento,
    resetar_driver,
    tokens_casa,
)


async def main():
    cidade = canonizar_cidade(sys.argv[1] if len(sys.argv) > 1 else "Itajaí")
    termo = sys.argv[2] if len(sys.argv) > 2 else None
    tokens = tokens_casa(termo) if termo else []

    hoje = date.today()
    print(f"🏙️  Cidade: {cidade}")
    if termo:
        print(f"🔎 Filtro de casa: {termo!r} -> tokens {tokens}")
    print(f"📅 Hoje: {hoje}   janela até {fim_da_janela(hoje)} ({JANELA_DIAS} dias)\n")

    driver = criar_driver()
    cancelar = asyncio.Event()
    coletor = ColetorCanal()

    try:
        for nome, fn in [
            ("Blueticket", buscar_blueticket),
            ("Pensa no Evento", buscar_pensanoevento),
            ("Ingresso Nacional", buscar_ingressonacional),
        ]:
            resetar_driver(driver)
            try:
                await fn(coletor, cidade, driver, cancelar, set())
            except Exception as e:
                print(f"  ⚠️ {nome} falhou: {e}")
    finally:
        driver.quit()

    eventos = coletor.eventos
    if tokens:
        eventos = [
            e for e in eventos
            if casa_match(e["nome"], tokens) or casa_match(e["local"], tokens)
        ]

    print(f"\n{'='*78}")
    print(f"{len(eventos)} evento(s) coletado(s)\n")

    na_janela, sem_data = [], 0
    for ev in eventos:
        d = parse_data_evento(ev["data_texto"], hoje=hoje)
        if d is None:
            sem_data += 1
            marca = "❓ sem data"
        elif dentro_da_janela(d, hoje, JANELA_DIAS):
            na_janela.append((d, ev))
            marca = f"✅ DENTRO  {formatar_data_br(d)}"
        else:
            marca = f"➖ fora    {d}"
        print(f"  {marca:38} | {ev['data_texto'][:26]:26} | {ev['nome'][:34]}")

    print(f"\n{'='*78}")
    print(f"✅ Na janela ({JANELA_DIAS} dias): {len(na_janela)}")
    print(f"➖ Fora: {len(eventos) - len(na_janela) - sem_data}")
    print(f"❓ Sem data legível: {sem_data}")

    if na_janela:
        print("\nEventos que o !recentes traria:")
        for d, ev in sorted(na_janela, key=lambda x: x[0]):
            print(f"  🎫 {formatar_data_br(d)} — {ev['nome']}")
            print(f"      {ev['local']}  ·  {ev['site']}")


if __name__ == "__main__":
    asyncio.run(main())
