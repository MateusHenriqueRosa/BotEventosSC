"""Utilitários de texto, cidade, casa, título e preço compartilhados."""
import logging
import re
import unicodedata

logger = logging.getLogger("bot_eventos")


def normalizar_texto(texto: str) -> str:
    """Minúsculo e sem acento, para comparar."""
    texto = unicodedata.normalize("NFD", texto.lower().strip())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


# ── Título ─────────────────────────────────────────────────────────────────
# Categorias de evento que NÃO interessam (stand-up, teatro, fisiculturismo).
# O regex é aplicado sobre o texto normalizado (minúsculo, sem acento) e casa
# apenas com o TÍTULO do evento — nunca com o local/venue.
PADRAO_TITULO_BLOQUEADO = re.compile(
    r"\bstand[\s\-]?up\b"        # stand up, stand-up, standup
    r"|\bteatr\w*"               # teatro, teatral, teatros
    r"|\bfisicultur\w*"          # fisiculturismo, fisiculturista(s)
    r"|\bbody\s?build\w*"        # bodybuilder, bodybuilding, body building
)

# Produtos vendidos ao lado da festa, mas que não são a festa.
PADRAO_NAO_E_EVENTO = re.compile(r"\bestacionamento\b|\btrans?lado\b|\btransfer\b|\bexcursao\b")


def titulo_bloqueado(titulo: str) -> bool:
    """True se o TÍTULO do evento contém categoria indesejada (stand-up,
    teatro, fisiculturismo/bodybuilder). Use só no nome do evento."""
    return bool(titulo) and bool(PADRAO_TITULO_BLOQUEADO.search(normalizar_texto(titulo)))


def nao_e_evento(titulo: str) -> bool:
    """True para estacionamento, translado e afins vendidos como 'evento'."""
    return bool(titulo) and bool(PADRAO_NAO_E_EVENTO.search(normalizar_texto(titulo)))


# ── Cidade ─────────────────────────────────────────────────────────────────
# Nomes canônicos (com acento) das cidades-alvo, indexados pela forma
# normalizada. Também mapeamos bairros conhecidos para a cidade correspondente.
CIDADES_CANONICAS = {
    "florianopolis": "Florianópolis",
    "brusque": "Brusque",
    "blumenau": "Blumenau",
    "balneario camboriu": "Balneário Camboriú",
    "camboriu": "Camboriú",
    "itapema": "Itapema",
    "porto belo": "Porto Belo",
    "itajai": "Itajaí",
    # apelidos e bairros tratados como a cidade
    "bc": "Balneário Camboriú",
    "floripa": "Florianópolis",
    "praia brava": "Itajaí",
    "praia brava itajai": "Itajaí",
}

_UF_SUFIXO = re.compile(r"\s*[-–—,/·•(]\s*(?:sc|santa catarina)\)?\s*$", re.IGNORECASE)


def canonizar_cidade(cidade: str) -> str:
    """Nome canônico (com acento) da cidade, tirando a UF se vier junto.

    "Itajai", "ITAJAI/SC" e "Itajaí - SC" -> "Itajaí". Cidade fora do mapa
    volta como veio (sem a UF).
    """
    limpa = _UF_SUFIXO.sub("", (cidade or "").strip()).strip()
    return CIDADES_CANONICAS.get(normalizar_texto(limpa), limpa)


def eh_cidade(termo: str) -> bool:
    """True se o texto digitado é uma das cidades/bairros conhecidos."""
    return normalizar_texto(termo or "") in CIDADES_CANONICAS


def slug(texto: str) -> str:
    """'Balneário Camboriú' -> 'balneario-camboriu'"""
    return re.sub(r"[^0-9a-z]+", "-", normalizar_texto(texto)).strip("-")


# ── Casa ───────────────────────────────────────────────────────────────────
# Palavras curtas ignoradas ao procurar uma casa ("bar do zé" -> ["bar", "ze"])
_STOPWORDS_CASA = {"de", "da", "do", "das", "dos", "e", "o", "a", "os", "as", "em", "no", "na"}


def tokens_casa(termo: str) -> list[str]:
    """Quebra o que o usuário digitou em tokens de busca normalizados.

    "Viva Beach Club" -> ["viva", "beach", "club"]
    "viva"            -> ["viva"]
    """
    brutos = re.split(r"[^0-9a-z]+", normalizar_texto(termo or ""))
    return [t for t in brutos if t and t not in _STOPWORDS_CASA]


def casa_match(texto: str, tokens: list[str]) -> bool:
    """True se TODOS os tokens aparecem em `texto` como início de palavra.

    Casa por prefixo, então "viva" encontra "Viva Beach Club" e
    "VIVA RASA COM ..." — mas não casa no meio da palavra (não pega
    "conviva"). Sem tokens, não filtra nada.
    """
    if not tokens:
        return True
    alvo = normalizar_texto(texto or "")
    if not alvo:
        return False
    return all(re.search(rf"(?<![0-9a-z]){re.escape(t)}", alvo) for t in tokens)


# ── Preço ──────────────────────────────────────────────────────────────────
PRECO_RE = re.compile(r"R\$\s*\d{1,3}(?:\.?\d{3})*,\d{2}")


def preco_para_float(texto: str):
    """'R$ 1.234,56' -> 1234.56 (None se não for um preço)."""
    m = PRECO_RE.search(texto or "")
    if not m:
        return None
    return float(m.group(0).replace("R$", "").strip().replace(".", "").replace(",", "."))


def formatar_preco(valor: float) -> str:
    """1234.56 -> 'R$ 1.234,56'"""
    return "R$ " + f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
