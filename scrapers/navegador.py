"""Chrome headless — usado só onde HTTP não serve.

Blueticket e Guichê Web recusam cliente que não seja navegador, e alguns
sites só mostram preço depois de rodar JavaScript.

Tudo aqui é bloqueante: chame de dentro de `asyncio.to_thread`, nunca direto
de uma corrotina — senão o bot inteiro para de responder (inclusive !parar).
"""
import asyncio
import logging
import threading
import time

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager

from .rede import USER_AGENT

logger = logging.getLogger("bot_eventos")

# Cada Chrome gasta ~400 MB na VPS. Toda corrotina que abre um passa por aqui.
MAX_NAVEGADORES = 2
vaga_navegador = asyncio.Semaphore(MAX_NAVEGADORES)

_caminho_driver = None
_trava_driver = threading.Lock()


def _chromedriver() -> str:
    """Caminho do chromedriver, resolvido uma vez por processo (consulta a rede)."""
    global _caminho_driver
    with _trava_driver:
        if _caminho_driver is None:
            _caminho_driver = ChromeDriverManager().install()
        return _caminho_driver


def criar_driver() -> webdriver.Chrome:
    op = Options()
    op.page_load_strategy = "eager"  # não espera imagem/analytics terminarem
    for arg in (
        "--headless=new",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--disable-gpu",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-software-rasterizer",
        "--window-size=1920,1080",
        f"--user-agent={USER_AGENT}",
    ):
        op.add_argument(arg)
    # Só lemos texto e atributos: não baixar imagem economiza banda e tempo.
    op.add_experimental_option("prefs", {"profile.managed_default_content_settings.images": 2})
    driver = webdriver.Chrome(service=Service(_chromedriver()), options=op)
    driver.set_page_load_timeout(25)
    return driver


def esperar(condicao, cancelar, limite=10.0, passo=0.15):
    """Repete `condicao()` até dar algo diferente de None/False.

    Devolve None se estourar o limite ou se a busca for cancelada.
    """
    fim = time.monotonic() + limite
    while time.monotonic() < fim and not cancelar.is_set():
        valor = condicao()
        if valor is not None and valor is not False:
            return valor
        time.sleep(passo)
    return None
