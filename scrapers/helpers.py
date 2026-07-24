import asyncio
import logging
import re
import unicodedata

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager

logger = logging.getLogger("bot_eventos")


def evento_key(nome: str, data: str) -> str:
    nome_norm = unicodedata.normalize("NFD", nome.lower().strip())
    nome_norm = "".join(c for c in nome_norm if unicodedata.category(c) != "Mn")
    return f"{nome_norm}|{data.strip()}"


def normalizar_texto(texto: str) -> str:
    texto = unicodedata.normalize("NFD", texto.lower().strip())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


# Categorias de evento que NÃO interessam (stand-up, teatro, fisiculturismo).
# O regex é aplicado sobre o texto normalizado (minúsculo, sem acento) e casa
# apenas com o TÍTULO do evento — nunca com o local/venue.
PADRAO_TITULO_BLOQUEADO = re.compile(
    r"\bstand[\s\-]?up\b"        # stand up, stand-up, standup
    r"|\bteatr\w*"               # teatro, teatral, teatros
    r"|\bfisicultur\w*"          # fisiculturismo, fisiculturista(s)
    r"|\bbody\s?build\w*"        # bodybuilder, bodybuilding, body building
)


def titulo_bloqueado(titulo: str) -> bool:
    """True se o TÍTULO do evento contém categoria indesejada (stand-up,
    teatro, fisiculturismo/bodybuilder). Use só no nome do evento."""
    if not titulo:
        return False
    return bool(PADRAO_TITULO_BLOQUEADO.search(normalizar_texto(titulo)))


def extrair_cidade(texto: str) -> str:
    for separador_uf in ["/SC", ", SC", " - SC"]:
        if separador_uf in texto:
            parte = texto.split(separador_uf)[0]
            if " - " in parte:
                return parte.rsplit(" - ", 1)[-1].strip()
            if ", " in parte:
                return parte.rsplit(", ", 1)[-1].strip()
            return parte.strip()
    return ""


# Nomes canônicos (com acento) das cidades-alvo, indexados pela forma
# normalizada (sem acento). Alguns sites — como o Ingresso Nacional — fazem
# busca textual sensível a acento, então "Itajai" não casa com "Itajaí".
# Também mapeamos bairros conhecidos para a cidade correspondente.
CIDADES_CANONICAS = {
    "florianopolis": "Florianópolis",
    "brusque": "Brusque",
    "blumenau": "Blumenau",
    "balneario camboriu": "Balneário Camboriú",
    "camboriu": "Camboriú",
    "itapema": "Itapema",
    "porto belo": "Porto Belo",
    "itajai": "Itajaí",
    # bairros tratados como a cidade
    "praia brava": "Itajaí",
    "praia brava itajai": "Itajaí",
}


def canonizar_cidade(cidade: str) -> str:
    """Retorna o nome canônico (com acento) da cidade, ou o próprio texto
    se não estiver no mapa. Corrige buscas sensíveis a acento."""
    return CIDADES_CANONICAS.get(normalizar_texto(cidade), cidade.strip())


def eh_cidade(termo: str) -> bool:
    """True se o texto digitado é uma das cidades/bairros conhecidos."""
    return normalizar_texto(termo or "") in CIDADES_CANONICAS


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


def cidade_match(texto: str, cidades_norm: dict) -> str | None:
    texto_norm = normalizar_texto(texto)
    for cn, c_orig in sorted(cidades_norm.items(), key=lambda x: len(x[0]), reverse=True):
        if cn in texto_norm:
            return c_orig
    return None


async def cancelavel_sleep(segundos: float, cancelar: asyncio.Event):
    try:
        await asyncio.wait_for(cancelar.wait(), timeout=segundos)
    except asyncio.TimeoutError:
        pass


def criar_driver() -> webdriver.Chrome:
    chrome_options = Options()
    chrome_options.add_argument("--headless=new")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--disable-extensions")
    chrome_options.add_argument("--disable-background-networking")
    chrome_options.add_argument("--disable-software-rasterizer")
    chrome_options.add_argument("--window-size=1920,1080")
    chrome_options.add_argument(
        "--user-agent=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36"
    )
    service = Service(ChromeDriverManager().install())
    return webdriver.Chrome(service=service, options=chrome_options)


def resetar_driver(driver: webdriver.Chrome):
    try:
        driver.delete_all_cookies()
        driver.get("about:blank")
    except Exception as e:
        logger.warning(f"Erro ao resetar driver: {e}")
