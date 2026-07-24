"""Captura os eventos dos scrapers em vez de mandá-los direto pro Discord.

Os 9 scrapers enviam cada evento com `canal.send(embed=...)`. Para o
`!recentes` (filtrar por data, buscar preço, tirar média) e para a busca por
casa é preciso ter os eventos em mãos ANTES de publicar. Em vez de reescrever
os 9 scrapers, passamos um `ColetorCanal` no lugar do canal do Discord: ele
tem o mesmo `send()`, mas guarda os embeds.

Todos os scrapers montam a descrição no mesmo formato
("**📅 Data:** ...\\n**📍 Local:** ..."), que é o que este módulo lê de volta.
"""
import re

# Atenção ao `[^\S\n]*` (espaço/tab, mas NÃO quebra de linha): com `\s*` o
# regex atravessava a linha quando o campo vinha vazio — um evento sem local
# em "**📍 Local:** \n**🏷️ Categoria:** Show" capturava a linha da categoria
# como se fosse o local. Acontece no Minha Entrada e no eTicket Center.
RE_DATA = re.compile(r"\*\*📅 Data:\*\*[^\S\n]*(.*)")
RE_LOCAL = re.compile(r"\*\*📍 Local:\*\*[^\S\n]*(.*)")
RE_CATEGORIA = re.compile(r"\*\*🏷️ Categoria:\*\*[^\S\n]*(.*)")
# Emoji/símbolo no começo do título ("🪩 Nome da festa" -> "Nome da festa")
RE_EMOJI_INICIAL = re.compile(r"^[^\w(]+", re.UNICODE)


def _texto_rodape(embed) -> str:
    """Nome do site: discord.Embed usa footer.text, o mock usa footer_text."""
    rodape = getattr(embed, "footer", None)
    texto = getattr(rodape, "text", None) if rodape is not None else None
    if not texto:
        texto = getattr(embed, "footer_text", "")
    return (texto or "").strip()


def embed_para_evento(embed) -> dict | None:
    """Converte um embed de evento no dict usado pelo !recentes."""
    titulo = (getattr(embed, "title", "") or "").strip()
    if not titulo:
        return None
    nome = RE_EMOJI_INICIAL.sub("", titulo).strip()

    descricao = getattr(embed, "description", "") or ""
    m_data = RE_DATA.search(descricao)
    m_local = RE_LOCAL.search(descricao)
    m_cat = RE_CATEGORIA.search(descricao)

    return {
        "nome": nome or titulo,
        "data_texto": m_data.group(1).strip() if m_data else "",
        "local": m_local.group(1).strip() if m_local else "",
        "categoria": m_cat.group(1).strip() if m_cat else "",
        "link": (getattr(embed, "url", "") or "").strip(),
        "site": _texto_rodape(embed),
        # embed original: permite reenviar o evento sem perder cor/imagem
        "embed": embed,
    }


class ColetorCanal:
    """Canal falso: guarda os eventos e descarta as mensagens de status.

    Aceita a mesma chamada dos scrapers — `await canal.send(content=..., embed=...)`.
    """

    def __init__(self, encaminhar_status=None):
        # encaminhar_status: callable async opcional pra repassar o texto de
        # progresso ao canal real (por padrão, nada é repassado).
        self.eventos: list[dict] = []
        self._encaminhar = encaminhar_status

    async def send(self, content=None, embed=None):
        if embed is not None:
            evento = embed_para_evento(embed)
            if evento:
                self.eventos.append(evento)
        elif content and self._encaminhar:
            await self._encaminhar(content)
