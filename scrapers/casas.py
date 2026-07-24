"""Mapa casa/balada -> cidade, para buscar direto na cidade certa.

Sem isso, `!buscar viva` teria que varrer as 8 cidades padrão (minutos) só
para descobrir que o Viva Beach Club fica em Itajaí. Com o mapa, a busca vai
direto numa cidade.

O mapa (`casas.json`) é uma **otimização, não um limite**: casa desconhecida
cai no modo lento (varre tudo), então nada deixa de ser encontrado.
Para ampliá-lo a partir dos sites: `python mapear_casas.py <cidade>`.
"""
import json
import re
from pathlib import Path

from .helpers import (
    CIDADES_CANONICAS,
    casa_match,
    logger,
    normalizar_texto,
    tokens_casa,
)

ARQUIVO_CASAS = Path(__file__).parent / "casas.json"


def _carregar():
    try:
        with open(ARQUIVO_CASAS, encoding="utf-8") as f:
            dados = json.load(f)
        return dados.get("casas", [])
    except FileNotFoundError:
        logger.warning(f"casas.json não encontrado em {ARQUIVO_CASAS}; busca por casa fica no modo lento")
        return []
    except Exception as e:
        logger.warning(f"Erro ao ler casas.json: {e}; busca por casa fica no modo lento")
        return []


CASAS = _carregar()


def buscar_casas(termo: str) -> list[dict]:
    """Casas conhecidas que batem com o que o usuário digitou.

    Casa contra o nome e os aliases. "viva" -> Viva Beach Club;
    "music park" -> as três casas com esse nome (Floripa e BC).
    """
    tokens = tokens_casa(termo)
    if not tokens:
        return []

    achadas = []
    for casa in CASAS:
        candidatos = [casa.get("nome", "")] + list(casa.get("aliases", []))
        if any(casa_match(c, tokens) for c in candidatos):
            achadas.append(casa)
    return achadas


def cidades_da_casa(termo: str) -> list[str]:
    """Cidades onde a casa pesquisada existe (vazio se não estiver no mapa)."""
    cidades, vistas = [], set()
    for casa in buscar_casas(termo):
        cidade = casa.get("cidade", "")
        chave = normalizar_texto(cidade)
        if cidade and chave not in vistas:
            vistas.add(chave)
            cidades.append(cidade)
    return cidades


def nomes_das_casas(termo: str) -> list[str]:
    """Nomes das casas que bateram — usado nas mensagens do bot."""
    return [c.get("nome", "") for c in buscar_casas(termo) if c.get("nome")]


def ja_mapeada(nome_encontrado: str) -> bool:
    """True se a casa já está no mapa — checando nos DOIS sentidos.

    `buscar_casas` exige que todos os tokens digitados existam na casa, o que
    é certo para o usuário (digita menos do que o nome). Mas o nome vindo do
    site costuma ser mais longo que o cadastrado ("Hike Brava Beach Club
    Praia Brava" vs "Hike Brava Beach Club"), então aqui também testamos a
    casa cadastrada contra o nome encontrado.
    """
    if not nome_encontrado:
        return False
    if buscar_casas(nome_encontrado):
        return True
    for casa in CASAS:
        candidatos = [casa.get("nome", "")] + list(casa.get("aliases", []))
        for cand in candidatos:
            if cand and casa_match(nome_encontrado, tokens_casa(cand)):
                return True
    return False


# ── Extração do nome da casa a partir do campo "local" dos scrapers ────────
# Formatos reais:
#   "Terraza - Music Park — Florianópolis • SC"     (Blueticket)
#   "Complexo Juistreet - Itajaí/SC"                (Pensa no Evento)
#   "VINÍCOLA VILLA PRANDO - Itajaí, SC"            (Aqui Tem Ingressos)
#   "CENTRO ESPORTIVO BERNARDO WERNER — Blumenau - SC" (Bilheteria Digital)
#   "Itajaí - SC"                                   (Ingresso Nacional: só cidade)
_UF_RE = re.compile(r"[-–—,/]?\s*SC\s*$", re.IGNORECASE)


def nome_da_casa(local: str, cidade: str) -> str:
    """Tira o sufixo de localização do campo `local` e devolve a casa.

    Só corta a cidade quando ela aparece como SUFIXO ("- Itajaí/SC"), nunca no
    meio — senão "Balbúrdia Cervejeira Itajaí" viraria "Balbúrdia Cervejeira" e
    "Teatro Municipal de Itajaí" viraria "Teatro Municipal de".

    Devolve "" quando o local não traz casa nenhuma (ex: "Itajaí - SC").
    """
    if not local:
        return ""
    texto = local.split("—")[0].split("•")[0].strip()

    # Corta "<separador> Cidade [/,-] [SC]" no fim da string.
    # A comparação é feita sem acento; normalizar_texto preserva o
    # comprimento dos acentos usados em português, então os índices batem.
    cidade_norm = normalizar_texto(cidade)
    if cidade_norm:
        padrao = re.compile(
            r"[-–—,]\s*" + re.escape(cidade_norm) + r"\s*[/,-]?\s*(?:sc)?\s*$"
        )
        m = padrao.search(normalizar_texto(texto))
        if m:
            texto = texto[: m.start()]

    texto = _UF_RE.sub("", texto)
    texto = texto.strip(" -–—,•/|")

    if not texto or len(texto) < 3:
        return ""
    # Sobrou só um nome de cidade — não é casa. Vale para QUALQUER cidade
    # conhecida, não só a pesquisada: buscando "Camboriú" um evento em
    # "BALNEARIO CAMBORIU - SC" deixaria a cidade passar como se fosse casa.
    alvo = normalizar_texto(texto)
    if alvo == cidade_norm or alvo in CIDADES_CANONICAS:
        return ""
    return texto
