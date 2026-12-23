"""Modelo único de evento: todo scraper devolve uma lista de `Evento`.

Os scrapers só leem o site. Filtro de cidade, título bloqueado, evento
passado, duplicados, ordenação e formatação do embed ficam em um lugar só
(`agregador.py` e aqui).
"""
import re
import urllib.parse
from dataclasses import dataclass
from datetime import date

import discord

from .datas import formatar_data_br
from .helpers import formatar_preco, normalizar_texto

# O Panda Bar vende no próprio domínio, mas é a GYT por trás (mesmos slugs).
_HOSTS_EQUIVALENTES = {"pandabar.com.br": "gyt.com.br"}

# Trecho da URL que identifica o evento em cada plataforma.
_ID_NA_URL = [
    (re.compile(r"blueticket\.com\.br/evento/(\d+)"), "blueticket"),
    (re.compile(r"ingressonacional\.com\.br/evento/(\d+)"), "ingressonacional"),
    (re.compile(r"pensanoevento\.com\.br/(?:sitev2/)?eventos/(\d+)"), "pensanoevento"),
    (re.compile(r"guicheweb\.com\.br/[^/?#]*_(\d+)"), "guicheweb"),
    (re.compile(r"sympla\.com\.br/evento/[^/]+/(\d+)"), "sympla"),
    (re.compile(r"taonticket\.com\.br/evento/(\d+)"), "taonticket"),
    (re.compile(r"ingressodigital\.com/evento/(\d+)"), "ingressodigital"),
    (re.compile(r"aquitemingressos\.com\.br/[^/?#]*__(\d+)"), "aquitemingressos"),
    (re.compile(r"minhaentrada\.com\.br/evento/[^/?#]*-(\d+)"), "minhaentrada"),
]


@dataclass
class Evento:
    nome: str
    site: str
    link: str = ""
    data: date | None = None
    data_fim: date | None = None
    hora: str = ""
    local: str = ""
    cidade: str = ""
    categoria: str = ""
    imagem: str = ""
    preco_min: float | None = None
    # True quando veio de um guia local e não da própria bilheteria
    guia: bool = False

    def chave_link(self) -> str:
        """Identidade do evento pela URL ("" se a URL não aponta para um evento).

        Links da mesma festa variam entre fontes (www, cupom, utm, slug), então
        usa o ID da plataforma quando dá; senão, host + caminho + data — a data
        entra porque um guia pode usar a página da casa para várias festas.
        """
        if not self.link:
            return ""
        for padrao, plataforma in _ID_NA_URL:
            m = padrao.search(self.link)
            if m:
                return f"{plataforma}:{m.group(1)}"
        partes = urllib.parse.urlparse(self.link)
        host = partes.netloc.lower().removeprefix("www.")
        host = _HOSTS_EQUIVALENTES.get(host, host)
        caminho = partes.path.rstrip("/").lower()
        if not caminho:
            return ""
        return f"{host}{caminho}|{self.data or ''}"

    def chave_nome(self) -> str:
        """Mesma festa vendida em dois sites: nome, cidade e dia iguais."""
        nome = re.sub(r"[^0-9a-z]+", "", normalizar_texto(self.nome))
        return f"{nome}|{normalizar_texto(self.cidade)}|{self.data or ''}"

    def quando(self) -> str:
        if not self.data:
            return "Ver no site"
        texto = formatar_data_br(self.data)
        if self.data_fim and self.data_fim > self.data:
            texto += f" a {formatar_data_br(self.data_fim)}"
        return f"{texto} às {self.hora}" if self.hora else texto

    def onde(self) -> str:
        if self.local and self.cidade and normalizar_texto(self.cidade) not in normalizar_texto(self.local):
            return f"{self.local} — {self.cidade}"
        return self.local or self.cidade


def montar_embed(ev: Evento, emoji: str = "🎫", cor: int = 0x5865F2) -> discord.Embed:
    linhas = [f"**📅 Data:** {ev.quando()}", f"**📍 Local:** {ev.onde()}"]
    if ev.categoria:
        linhas.append(f"**🏷️ Categoria:** {ev.categoria}")
    if ev.preco_min:
        linhas.append(f"**💰 A partir de:** {formatar_preco(ev.preco_min)}")

    embed = discord.Embed(
        title=f"{emoji} {ev.nome}"[:256],
        description="\n".join(linhas)[:4000],
        color=cor,
        url=ev.link or None,
    )
    if ev.imagem.startswith("http"):
        embed.set_image(url=ev.imagem)
    if ev.link:
        embed.add_field(name="🔗 Link", value=f"[🎟️ Comprar ingresso]({ev.link})"[:1024], inline=False)
    embed.set_footer(text=f"via {ev.site}" if ev.guia else ev.site)
    return embed
