from .helpers import (
    canonizar_cidade,
    cancelavel_sleep,
    casa_match,
    criar_driver,
    eh_cidade,
    resetar_driver,
    tokens_casa,
)
from .detalhes import extrair_detalhes, formatar_preco, preco_para_float, resumo_precos
from .datas import (
    JANELA_DIAS,
    dentro_da_janela,
    fim_da_janela,
    formatar_data_br,
    parse_data_evento,
)
from .coletor import ColetorCanal
from .casas import CASAS, buscar_casas, cidades_da_casa, nome_da_casa, nomes_das_casas
from .ingresso_nacional import buscar_ingressonacional
from .blueticket import buscar_blueticket
from .guicheweb import buscar_guicheweb
from .pensanoevento import buscar_pensanoevento
from .minhaentrada import buscar_minhaentrada
from .bilheteriadigital import buscar_bilheteriadigital
from .aquitemingressos import buscar_aquitemingressos
from .ingressodigital import buscar_ingressodigital
from .eticketcenter import buscar_eticketcenter

SITES = [
    ("Ingresso Nacional", "ingressonacional.com.br"),
    ("Blueticket", "blueticket.com.br"),
    ("Guichê Web", "guicheweb.com.br"),
    ("Pensa no Evento", "pensanoevento.com.br"),
    ("Minha Entrada", "minhaentrada.com.br"),
    ("Bilheteria Digital", "bilheteriadigital.com"),
    ("Aqui Tem Ingressos", "aquitemingressos.com.br"),
    ("Ingresso Digital", "ingressodigital.com"),
    ("eTicket Center", "eticketcenter.com.br"),
]
