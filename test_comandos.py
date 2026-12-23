"""Roda um comando do bot de verdade, com um ctx falso no lugar do Discord.

Consulta os sites reais e imprime o que iria para o canal.

Uso:
    python test_comandos.py recentes Itajaí
    python test_comandos.py buscar "viva;surreal"
    python test_comandos.py detalhes https://...
"""
import asyncio
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import bot_discord  # noqa: E402

bot_discord.CANAL_ID = 0


class CtxFalso:
    class channel:
        id = 1

    class author:
        id = 42

    def __init__(self):
        self.mensagens = 0

    async def send(self, content=None, embed=None, embeds=None):
        self.mensagens += 1
        assert content is None or len(content) <= 2000, "mensagem passa do limite do Discord"
        lote = embeds or ([embed] if embed else [])
        assert len(lote) <= 10 and sum(len(e) for e in lote) <= 6000, "embeds passam do limite do Discord"
        if content:
            print(f"\n💬 {content}")
        for e in lote:
            e.to_dict()      # falha aqui se algum campo for inválido
            print(f"\n📦 {e.title}\n   " + (e.description or "").replace("\n", "\n   "))
            for campo in e.fields:
                assert 0 < len(campo.value) <= 1024, f"campo {campo.name} fora do limite"
                if campo.name != "🔗 Link":
                    print(f"   ── {campo.name}\n      " + campo.value.replace("\n", "\n      "))
            print(f"   🔗 {e.url}   [{e.footer.text}]")


async def main():
    comando = sys.argv[1] if len(sys.argv) > 1 else "recentes"
    args = " ".join(sys.argv[2:]) or None
    ctx, inicio = CtxFalso(), time.monotonic()
    print(f"▶️  !{comando} {args or ''}\n" + "=" * 70)
    await bot_discord.bot.get_command(comando).callback(ctx, **{"link" if comando == "detalhes" else "args": args})
    print("\n" + "=" * 70 + f"\n⏱️  {time.monotonic() - inicio:.1f}s, {ctx.mensagens} mensagens no canal")


if __name__ == "__main__":
    asyncio.run(main())
