"""End-to-end do comando !recentes, com um ctx falso no lugar do Discord.

Roda o comando de verdade (scrapers + filtro de data + leitura de preços +
média) e imprime tudo o que iria para o canal.

Uso:
    python test_recentes_e2e.py "Itajaí"
    python test_recentes_e2e.py viva
"""
import asyncio
import sys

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

import bot_discord  # noqa: E402

bot_discord.CANAL_ID = 0


class MockCanal:
    id = 1


class MockAutor:
    id = 42


class MockCtx:
    channel = MockCanal()
    author = MockAutor()

    async def send(self, content=None, embed=None):
        if content:
            print(f"\n💬 {content}")
        if embed:
            print(f"\n📦 {embed.title}")
            if embed.description:
                for linha in embed.description.split("\n"):
                    print(f"     {linha}")
            if embed.url:
                print(f"     🔗 {embed.url}")
            for nome, valor in embed.fields:
                print(f"     ── {nome}")
                for linha in str(valor).split("\n"):
                    print(f"        {linha}")
            if embed.footer_text:
                print(f"     [{embed.footer_text}]")


async def main():
    alvo = sys.argv[1] if len(sys.argv) > 1 else "Itajaí"
    print(f"▶️  Simulando: !recentes {alvo}\n" + "=" * 70)
    await bot_discord.recentes.callback(MockCtx(), args=alvo)
    print("\n" + "=" * 70 + "\n✅ Comando concluído sem erro")


if __name__ == "__main__":
    asyncio.run(main())
