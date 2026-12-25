"""Visual em cartões (Components V2): título, blocos separados e rodapé."""
import discord
from discord import ui
from icons import ico

TITLES = {"Painel Administrativo": "gear", "Configuração": "gear", "Avançado": "gear", "Diagnóstico": "check",
          "Keys": "key", "Gerenciar Keys": "key", "Criar Key": "key", "Sua key": "key", "Keys ativas": "key",
          "Usuários VIP": "users", "Estatísticas": "chart", "Mensagens": "mega", "Seu VIP": "user", "Painel VIP": "user",
          "Consulta de VIP": "search", "Consultar membro": "search", "Central VIP": "search", "VIP ativado": "check",
          "Seu VIP está acabando": "clock"}
FIELDS = {"Usuário": "user", "Situação": "check", "Benefício": "gift", "Recompensa": "gift", "Ativado em": "calendar",
          "Expira em": "calendar", "Tempo restante": "clock", "Duração": "clock", "Duração do VIP": "clock",
          "Prazo para resgatar": "calendar", "Quando": "calendar", "Responsável": "user", "Keys": "key", "VIPs ativos": "users"}

def mark(name, table):
    icon = ico(table.get(name, ""))
    return f"{icon} {name}" if icon else name

def body(e, budget=3600):
    """Converte um Embed (usado só como estrutura de dados) em componentes."""
    head = f"## {mark(e.title, TITLES)}" if e.title else ""
    if e.description: head += f"\n{e.description}"
    head = head[:min(budget, 2800)] or "\u200b"
    budget -= len(head)
    thumb = e.thumbnail.url
    out = [ui.Section(ui.TextDisplay(head), accessory=ui.Thumbnail(thumb))] if isinstance(thumb, str) else [ui.TextDisplay(head)]
    if e.fields:
        out.append(ui.Separator(spacing=discord.SeparatorSpacing.large))
        text = "\n\n".join(f"-# {mark(f.name, FIELDS)}\n{f.value}" for f in e.fields)
        out.append(ui.TextDisplay(text[:max(budget, 100)]))
    if isinstance(e.image.url, str):
        out.append(ui.MediaGallery(discord.MediaGalleryItem(e.image.url)))
    return out

def footer(e):
    return [ui.Separator(), ui.TextDisplay(f"-# {e.footer.text}")]

def card(e, *rows):
    """Mensagem estática (DM, log, resposta). rows: ActionRows opcionais."""
    v = ui.LayoutView(timeout=None)
    v.add_item(ui.Container(*body(e), *rows, *footer(e), accent_colour=e.colour))
    return v
