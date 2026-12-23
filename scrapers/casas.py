"""Mapa casa/balada -> cidade, para buscar direto na cidade certa.

O mapa (`casas.json`) é uma **otimização, não um limite**: casa desconhecida é
procurada em todas as cidades, então nada deixa de ser encontrado.
Para ampliá-lo a partir dos sites: `python mapear_casas.py --gravar`.
"""
import json
import re
from pathlib import Path

from .helpers import casa_match, eh_cidade, logger, normalizar_texto, tokens_casa

ARQUIVO_CASAS = Path(__file__).parent / "casas.json"


def _carregar():
    try:
        return json.loads(ARQUIVO_CASAS.read_text(encoding="utf-8")).get("casas", [])
    except (OSError, json.JSONDecodeError) as e:
        logger.warning(f"Não consegui ler casas.json ({e}); busca por casa vai varrer todas as cidades")
        return []


CASAS = _carregar()


def buscar_casas(termo: str) -> list[dict]:
    """Casas conhecidas que batem com o que o usuário digitou.

    Compara com o nome e os aliases. "viva" -> Viva Beach Club;
    "music park" -> todas as casas com esse nome (Floripa e BC).
    """
    tokens = tokens_casa(termo)
    if not tokens:
        return []
    return [c for c in CASAS if any(casa_match(n, tokens) for n in [c["nome"], *c.get("aliases", [])])]


def cidades_da_casa(termo: str) -> list[str]:
    """Cidades onde a casa pesquisada existe (vazio se não estiver no mapa)."""
    return list(dict.fromkeys(c["cidade"] for c in buscar_casas(termo)))


def nomes_das_casas(termo: str) -> list[str]:
    return [c["nome"] for c in buscar_casas(termo)]


def ja_mapeada(nome: str, cidade: str) -> bool:
    """True se a casa já está no mapa NESSA cidade — checando nos dois sentidos.

    O nome vindo do site costuma ser mais longo que o cadastrado ("Hike Brava
    Beach Club Praia Brava" vs "Hike Brava Beach Club"), então também testa a
    casa cadastrada contra o nome encontrado. A cidade entra porque há casas
    com filial (Don't Tell Mama: Floripa e Praia Brava).
    """
    alvo = normalizar_texto(cidade)
    na_cidade = [c for c in CASAS if normalizar_texto(c["cidade"]) == alvo]
    tokens = tokens_casa(nome)
    return any(
        casa_match(n, tokens) or casa_match(nome, tokens_casa(n))
        for c in na_cidade for n in [c["nome"], *c.get("aliases", [])]
    )


# Local que é endereço, bairro ou recado do produtor, não o nome de uma casa
_NAO_E_CASA = re.compile(
    r"^(r\.|rua|av\.?|avenida|rod\.?|rodovia|praca|largo|estrada|servidao)\s"
    r"|^\d|a definir|em breve|pacote|passaporte|\bcep\b|^barra (sul|norte)$"
)


def serve_de_nome(nome: str) -> bool:
    """Descarta o que não serve como chave do mapa: cidade, endereço, nome
    cortado pelo site ("Centro de Convenções de F...") ou curto demais."""
    return (
        len(nome) >= 3 and not eh_cidade(nome)
        and not nome.rstrip().endswith(("...", "…"))
        and not _NAO_E_CASA.search(normalizar_texto(nome))
    )
