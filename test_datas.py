"""Testa o parser de datas dos eventos com os formatos reais dos sites."""
import sys
from datetime import date, datetime, timezone
from unittest import mock

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from scrapers import datas
from scrapers.datas import (
    dentro_da_janela,
    fim_da_janela,
    formatar_data_br,
    parse_data_evento,
    parse_periodo,
)

HOJE = date(2026, 7, 24)

# (texto, data esperada ou None)
CASOS = [
    # Blueticket
    ("24 de julho às 20:30",              date(2026, 7, 24)),
    ("27 a 28 de agosto",                 date(2026, 8, 27)),   # intervalo -> início
    ("19 de setembro",                    date(2026, 9, 19)),
    # Bilheteria Digital
    ("25 de Julho",                       date(2026, 7, 25)),
    ("31 de Julho a 02 de Agosto",        date(2026, 7, 31)),   # intervalo -> início
    ("01 de Setembro",                    date(2026, 9, 1)),
    # Pensa no Evento
    ("25/07/2026 16:00",                  date(2026, 7, 25)),
    ("26/07/2026 16:00",                  date(2026, 7, 26)),
    # Aqui Tem Ingressos
    ("Sab, 25/Jul às 15h",                date(2026, 7, 25)),
    ("Sex, 14/Ago às 21:30h",             date(2026, 8, 14)),
    ("Sab, 03/Out às 21h",                date(2026, 10, 3)),
    # Ingresso Digital
    ("01 de Ago às 20:00",                date(2026, 8, 1)),
    ("20 de Set às 19:00",                date(2026, 9, 20)),
    # Ingresso Nacional
    ("16 Agos",                           date(2026, 8, 16)),
    ("12 Set",                            date(2026, 9, 12)),
    ("23 à 24 Set",                       date(2026, 9, 23)),  # intervalo sem "de"
    ("23 e 24 de julho",                  date(2026, 7, 23)),  # intervalo com "e"
    ("1 Agos",                            date(2026, 8, 1)),   # dia sem zero à esquerda
    ("2026",                              None),               # card de casa, sem data
    # Guichê Web
    ("06/08/2026",                        date(2026, 8, 6)),
    ("de 29/10 até 02/11/2026",           date(2026, 10, 29)), # intervalo -> início
    # Sympla
    ("Dom, 27 dez · 18h",                 date(2026, 12, 27)),
    ("31 dez 2026 a 1 jan 2027",          date(2026, 12, 31)),
    ("2 a 3 jan 2027",                    date(2027, 1, 2)),   # o ano vale para os dois dias
    # Pensa no Evento (layout novo)
    ("27/12/2026 - Domingo - 20:00",      date(2026, 12, 27)),
    # Casos de borda
    ("",                                  None),
    ("Em breve",                          None),
    ("Lote 1",                            None),               # "1 lote" nao e data
    ("R$ 70,00",                          None),
    ("15 anos de casa",                   None),               # "anos" nao e mes
    ("10 de janeiro",                     date(2027, 1, 10)),  # passado -> ano seguinte
    ("30 de fevereiro",                   None),               # data invalida
]

JANELA = [
    ("24 de julho",   True),    # hoje
    ("25 de Julho",   True),
    ("27 de julho",   True),    # ultimo dia da janela
    ("28 de julho",   False),   # fora
    ("01 de Ago",     False),
    ("2026",          False),   # sem data
]


def main():
    print(f"HOJE = {HOJE}   janela ate {fim_da_janela(HOJE)}\n")
    falhas = 0

    print("=== PARSE ===")
    for texto, esperado in CASOS:
        obtido = parse_data_evento(texto, hoje=HOJE)
        ok = obtido == esperado
        if not ok:
            falhas += 1
        marca = "OK    " if ok else "FALHOU"
        print(f"  {marca} {texto!r:32} -> {obtido}   (esperado {esperado})")

    print("\n=== JANELA DE 4 DIAS ===")
    for texto, esperado in JANELA:
        d = parse_data_evento(texto, hoje=HOJE)
        obtido = dentro_da_janela(d, hoje=HOJE)
        ok = obtido == esperado
        if not ok:
            falhas += 1
        marca = "OK    " if ok else "FALHOU"
        extra = formatar_data_br(d) if d else "sem data"
        print(f"  {marca} {texto!r:20} -> dentro={obtido:<5} ({extra})")

    print("\n=== FESTIVAL DE VÁRIOS DIAS ===")
    for texto, esperado in [
        ("23 a 25 de julho", True),        # começou ontem, ainda rola hoje
        ("20 a 22 de julho", False),       # já acabou
        ("1 de julho a 30 de agosto", False),  # temporada, não festa
    ]:
        ini, fim = parse_periodo(texto, HOJE)
        obtido = dentro_da_janela(ini, HOJE, fim=fim)
        falhas += obtido != esperado
        print(f"  {'OK    ' if obtido == esperado else 'FALHOU'} {texto!r:30} -> {obtido} ({ini} a {fim})")

    print("\n=== FUSO: 22h em Brasília ainda é hoje (container roda em UTC) ===")
    with mock.patch.object(datas, "datetime", wraps=datetime) as falso:
        falso.now.side_effect = lambda tz=None: datetime(2026, 12, 27, 1, 0, tzinfo=timezone.utc).astimezone(tz)
        obtido = datas.hoje_br()
    falhas += obtido != date(2026, 12, 26)
    print(f"  {'OK    ' if obtido == date(2026, 12, 26) else 'FALHOU'} 27/12 01:00 UTC -> {obtido}")

    print(f"\nFalhas: {falhas}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
