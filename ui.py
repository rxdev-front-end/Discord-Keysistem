"""Kit de painéis: navegação, permissões, modais, confirmação e paginação."""
import uuid, weakref
import discord
from discord import ui
from base import *
from icons import ico
from layout import body, footer, card

# botões de menu viram linhas "título + descrição" com o botão ao lado
DESC = {
    "Keys": "Criar, listar, revogar e exportar.", "Usuários VIP": "Status, tempo e histórico.",
    "Estatísticas": "Números do servidor.", "Mensagens": "Textos e avisos.",
    "Embed de Consulta": "Publique a central para os membros.",
    "Criar Key": "Gerar uma ou várias keys.", "Ações em massa": "Vários usuários de uma vez.", "Registros": "Histórico de ações.", "Listar": "Ver todas, com filtros.", "Consultar": "Ver todos os detalhes.",
    "Revogar": "Invalida e remove o benefício.", "Deletar": "Apaga a key do sistema.",
    "Resgatar Manualmente": "Resgatar em nome de um membro.", "Exportar": "Ver todos os códigos ativos.",
    "Status de Todos": "Todos os VIPs ativos.", "Histórico": "Todos os resgates.",
    "Adicionar Tempo": "Estender o VIP de um membro.", "Remover Tempo": "Reduzir o VIP de um membro.",
    "Revogar VIP": "Encerrar o benefício agora.", "Tempo para todos": "Bônus para todos os VIPs.",
    "Aviso para VIPs": "Mensagem privada para cada VIP.", "Anunciar no Canal": "Publicar um anúncio.",
    "Embed de Resgate": "Título, texto, cor e imagens.", "Botão": "Texto e ícone do resgate.",
    "Canais e Cargos": "Onde o bot atua.", "Avançado": "Formato, avisos e notificações.",
    "Ver Configurações": "Resumo de tudo.", "Diagnóstico": "Verificar permissões.",
    "Cargo VIP": "Entrega um cargo.", "Call Privada": "Cria voz e chat privados.",
}
_live = weakref.WeakSet()

def is_alive(custom_id):
    return any(not v.is_finished() and custom_id in v.ids for v in _live)

def is_admin(i):
    if not i.guild: return False
    m, rid = i.user, cfg_id(i.guild.id, "admin_role")
    return m.guild_permissions.administrator or any(r.id == rid for r in m.roles)

async def reply(i, text, cor="aviso"):
    v = card(embed("", text, cor))
    if i.response.is_done(): await i.followup.send(view=v, ephemeral=True)
    else: await i.response.send_message(view=v, ephemeral=True)

async def finish(i, text):
    """Substitui o painel por um aviso final."""
    await i.edit_original_response(view=card(embed("", text, "vip")))

async def oops(i, err):
    try:
        if isinstance(err, ValueError):
            return await reply(i, str(err), "erro")
        log_file.error("erro de interação", exc_info=err)
        await reply(i, "Algo deu errado. O erro foi registrado; reabra o painel.", "erro")
    except discord.HTTPException: pass

class Panel(ui.LayoutView):
    def __init__(self, admin=False):
        super().__init__(timeout=840)
        self.admin, self.origin = admin, None
        self.entries, self.ids, self.blocks = [], set(), []
        _live.add(self)

    async def interaction_check(self, i):
        if self.admin and not is_admin(i):
            await reply(i, "Você não tem mais permissão de administrador.", "erro"); return False
        return True

    async def on_error(self, i, err, item): await oops(i, err)

    async def on_timeout(self):
        if self.origin:
            try: await self.origin.edit_original_response(view=card(embed("", "Painel expirado. Abra-o novamente.", "aviso")))
            except discord.HTTPException: pass

    def add(self, item, cb, row=None, desc=None, nav=False):
        async def run_cb(i):
            await cb(i, item)
            if i.extras.get("replaced"): self.stop()
        item.callback = run_cb
        self.ids.add(item.custom_id)
        self.entries.append((item, 50 if row is None else row, desc, nav))
        return item

    def btn(self, label, cb, style="secondary", row=None, disabled=False, emoji=None, desc=None, nav=False):
        b = ui.Button(label=label, style=getattr(discord.ButtonStyle, style), disabled=disabled,
                      emoji=emoji or None, custom_id=f"tmp:{uuid.uuid4().hex}")
        return self.add(b, lambda i, _: cb(i), row, desc, nav)

    def block(self, text, actions):
        """actions: (rótulo, callback, estilo, desativado). Botões logo abaixo do texto."""
        buttons = []
        for label, cb, style, off in actions:
            buttons.append(self.btn(label, cb, style, disabled=off))
            self.entries.pop()  # não entra no layout genérico
        self.blocks.append((text, buttons))

    def sel(self, cls, cb, placeholder, row=None, **kw):
        return self.add(cls(placeholder=placeholder, custom_id=f"tmp:{uuid.uuid4().hex}", **kw), cb, row)

    def nav(self, back=None):
        if back: self.btn("Voltar", go(back), emoji=ico("back"), nav=True)
        async def close(i):
            self.stop()
            await i.response.defer()
            await i.delete_original_response()
        self.btn("Fechar", close, nav=True)
        return self

    def render(self, embeds, notice=None):
        self.clear_items()
        main, *previews = embeds
        for p in previews:
            self.add_item(ui.Container(*body(p, 1800), accent_colour=p.colour))
        parts = body(main, 1500 if previews else 3300)
        if notice: parts.insert(0, ui.TextDisplay(f"**{notice}**"[:300]))
        for text, buttons in self.blocks:
            parts += [ui.TextDisplay(text), ui.ActionRow(*buttons)]
        controls, groups = [], {}
        for item, row, desc, nav in sorted(self.entries, key=lambda x: x[1]):
            if nav: continue
            if not isinstance(item, ui.Button):
                controls.append(ui.ActionRow(item)); continue
            label = item.label
            state = label.rsplit(": ", 1) if label.endswith((": sim", ": não")) else None
            if state:
                item.label = "Ligado" if state[1] == "sim" else "Desligado"
                controls.append(ui.Section(ui.TextDisplay(f"**{state[0]}**"), accessory=item))
                continue
            desc = desc or DESC.get(label)
            if desc:
                if item.style != discord.ButtonStyle.danger: item.label = "Abrir"
                controls.append(ui.Section(ui.TextDisplay(f"**{label}**\n-# {desc}"), accessory=item))
            else:
                groups.setdefault(row, []).append(item)
        for items in groups.values():
            controls += [ui.ActionRow(*items[n:n + 2]) for n in range(0, len(items), 2)]
        if controls: parts += [ui.Separator(spacing=discord.SeparatorSpacing.large), *controls]
        parts += footer(main)
        last = [e[0] for e in self.entries if e[3]]
        if last: parts.append(ui.ActionRow(*last))
        self.add_item(ui.Container(*parts, accent_colour=main.colour))
        return self

# Uma "tela" é uma função tela(i) -> (embed | [embeds], Panel)
def _build(i, screen, notice=None):
    e, v = screen(i)
    v.origin = i
    return v.render(e if isinstance(e, list) else [e], notice)

async def show(i, screen, notice=None):
    v = _build(i, screen, notice)
    if i.response.is_done(): await i.edit_original_response(view=v)
    else: await i.response.edit_message(view=v)
    i.extras["replaced"] = True

async def open_panel(i, screen):
    try:
        await i.response.defer(ephemeral=True, thinking=True)  # o Discord dá só 3 s
    except discord.NotFound:
        log_file.warning("interação expirou antes da resposta (bot lento ou duas instâncias ligadas)")
        return
    await i.edit_original_response(view=_build(i, screen))

def go(screen):
    async def cb(i): await show(i, screen)
    return cb

class Form(discord.ui.Modal):
    """fields: lista de (rótulo, valor_atual, opções de TextInput)."""
    def __init__(self, title, fields, handler, admin, view):
        super().__init__(title=title[:45], timeout=840)
        self.handler, self.admin, self.view = handler, admin, view
        self.inputs = []
        for label, default, kw in fields:
            kw = {"max_length": 100, **kw}
            t = discord.ui.TextInput(label=label[:45], default=str(default)[:kw["max_length"]] or None, **kw)
            self.inputs.append(t); self.add_item(t)

    async def on_submit(self, i):
        if self.admin and not is_admin(i):
            return await reply(i, "Sem permissão.", "erro")
        values = [t.value.strip() for t in self.inputs]
        if any(t.required and not v for t, v in zip(self.inputs, values)):
            raise ValueError("Campos obrigatórios não podem ficar vazios.")
        await self.handler(i, *values)
        if i.extras.get("replaced") and self.view: self.view.stop()

    async def on_error(self, i, err): await oops(i, err)

async def ask(i, title, fields, handler, admin=True, view=None):
    await i.response.send_modal(Form(title, fields, handler, admin, view))

def confirm(text, yes, back, admin=True):
    def screen(i):
        v = Panel(admin)
        async def ok(i):
            if v.is_finished(): return
            v.stop()  # impede duplo clique
            await i.response.defer()
            await yes(i)
        v.btn("Confirmar", ok, "danger")
        v.btn("Cancelar", go(back))
        return embed("Tem certeza?", text, "aviso"), v.nav(back)
    return screen

def paged(title, fetch, fmt, back, page=0, admin=True, cor="admin", extra=None, per=5):
    """fetch() relê o banco a cada abertura; extra(view) adiciona filtros."""
    def screen(i):
        items = fetch()
        total = max(1, (len(items) + per - 1) // per)
        p = min(page, total - 1)
        e = embed(f"{title} • pág. {p + 1}/{total}", "" if items else "_Nada por aqui._", cor)
        for it in items[p * per:p * per + per]:
            name, value = fmt(it)
            campo(e, name, value[:900])
        v = Panel(admin)
        v.btn("Anterior", go(paged(title, fetch, fmt, back, p - 1, admin, cor, extra, per)), disabled=p == 0, row=0, emoji=ico("prev"))
        v.btn("Próxima", go(paged(title, fetch, fmt, back, p + 1, admin, cor, extra, per)), disabled=p >= total - 1, row=0, emoji=ico("next"))
        if extra: extra(v)
        return e, v.nav(back)
    return screen
