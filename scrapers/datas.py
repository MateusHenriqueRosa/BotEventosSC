"""Interpreta as datas dos eventos, que vêm em formatos diferentes por site.

Formatos reais encontrados nos 9 sites:
    Blueticket          "24 de julho", "24 de julho às 20:30", "27 a 28 de agosto"
    Bilheteria Digital  "25 de Julho", "31 de Julho a 02 de Agosto"
    Pensa no Evento     "25/07/2026 16:00"
    Aqui Tem Ingressos  "Sab, 25/Jul às 15h"
    Ingresso Digital    "01 de Ago às 20:00"
    Ingresso Nacional   "16 Agos", "12 Set", "2026" (card de casa, sem data)
    Guichê Web          "06/08/2026", "de 29/10 até 02/11/2026"

Quando a data é um intervalo, vale a data de INÍCIO — por isso a varredura
pega sempre a ocorrência mais à esquerda do texto.
"""
import re
from datetime import date, timedelta

from .helpers import normalizar_texto

# Janela padrão do !recentes: hoje + os 3 dias seguintes.
# (dia 24 com JANELA_DIAS=4 -> traz até o dia 27, incluindo os dois extremos)
JANELA_DIAS = 4

MESES = {
    "jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6,
    "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12,
}

MESES_NOME = {
    1: "janeiro", 2: "fevereiro", 3: "março", 4: "abril", 5: "maio", 6: "junho",
    7: "julho", 8: "agosto", 9: "setembro", 10: "outubro", 11: "novembro", 12: "dezembro",
}

# Padrões testados sobre o texto normalizado (minúsculo, sem acento).
# Cada um devolve (dia, mes, ano|None) via _extrair_<n>.
# "27 a 28 de agosto", "23 à 24 Set", "23 e 24 de julho" -> vale o primeiro dia
# ("de" é opcional: o Ingresso Nacional escreve "23 à 24 Set")
_P_INTERVALO_MES = re.compile(r"(\d{1,2})\s*(?:a|ate|e)\s+\d{1,2}\s+(?:de\s+)?([a-z]{3,})")
_P_DMY = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2,4})")
_P_DIA_DE_MES = re.compile(r"(\d{1,2})\s*de\s+([a-z]{3,})(?:\s+de\s+(\d{4}))?")
_P_DIA_BARRA_MES = re.compile(r"(\d{1,2})\s*/\s*([a-z]{3,})")
_P_DIA_MES = re.compile(r"(\d{1,2})\s+([a-z]{3,})")
_P_DM = re.compile(r"(\d{1,2})/(\d{1,2})(?!\s*/)")


def _mes_num(palavra: str):
    """Converte nome/abreviação de mês em número (usa as 3 primeiras letras)."""
    return MESES.get(normalizar_texto(palavra)[:3])


def _montar(dia, mes, ano, hoje):
    """Monta a data validando o calendário e inferindo o ano quando ausente."""
    if not mes or not (1 <= mes <= 12) or not (1 <= dia <= 31):
        return None
    if ano is None:
        ano = hoje.year
        inferido = True
    else:
        ano = int(ano)
        if ano < 100:                     # "26" -> 2026
            ano += 2000
        inferido = False
    try:
        d = date(ano, mes, dia)
    except ValueError:                    # 31/02 e afins
        return None
    # Sem ano no texto: se caiu muito no passado, o evento é do ano que vem
    # (cobre a virada dez -> jan).
    if inferido and d < hoje - timedelta(days=45):
        try:
            d = date(ano + 1, mes, dia)
        except ValueError:
            return None
    return d


def parse_data_evento(texto: str, hoje: date = None):
    """Devolve a data de início do evento, ou None se o texto não tiver data.

    Varre todos os padrões e fica com a ocorrência mais à esquerda (início do
    intervalo); em empate de posição, com a mais longa (a que traz o ano).
    """
    if not texto:
        return None
    if hoje is None:
        hoje = date.today()

    t = normalizar_texto(texto)
    candidatos = []   # (posicao, -tamanho, data)

    def add(m, dia, mes, ano):
        d = _montar(dia, mes, ano, hoje)
        if d:
            candidatos.append((m.start(), -(m.end() - m.start()), d))

    for m in _P_INTERVALO_MES.finditer(t):        # "27 a 28 de agosto" -> 27
        add(m, int(m.group(1)), _mes_num(m.group(2)), None)
    for m in _P_DMY.finditer(t):                  # "06/08/2026"
        add(m, int(m.group(1)), int(m.group(2)), m.group(3))
    for m in _P_DIA_DE_MES.finditer(t):           # "25 de julho [de 2026]"
        add(m, int(m.group(1)), _mes_num(m.group(2)), m.group(3))
    for m in _P_DIA_BARRA_MES.finditer(t):        # "25/Jul"
        add(m, int(m.group(1)), _mes_num(m.group(2)), None)
    for m in _P_DIA_MES.finditer(t):              # "16 Agos"
        add(m, int(m.group(1)), _mes_num(m.group(2)), None)
    for m in _P_DM.finditer(t):                   # "29/10"
        add(m, int(m.group(1)), int(m.group(2)), None)

    if not candidatos:
        return None
    candidatos.sort()
    return candidatos[0][2]


def fim_da_janela(hoje: date = None, dias: int = JANELA_DIAS) -> date:
    """Último dia da janela (inclusivo). hoje=24, dias=4 -> 27."""
    if hoje is None:
        hoje = date.today()
    return hoje + timedelta(days=max(dias, 1) - 1)


def dentro_da_janela(d: date, hoje: date = None, dias: int = JANELA_DIAS) -> bool:
    """True se a data cai entre hoje e o fim da janela (ambos inclusive)."""
    if d is None:
        return False
    if hoje is None:
        hoje = date.today()
    return hoje <= d <= fim_da_janela(hoje, dias)


def formatar_data_br(d: date) -> str:
    """'25 de julho (sáb)'"""
    if d is None:
        return ""
    dias_semana = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
    return f"{d.day:02d} de {MESES_NOME[d.month]} ({dias_semana[d.weekday()]})"
