"""Painel do VIP, mensagem pública de resgate e consultas."""
import discord
from base import *
from core import *
from ui import *
from ui import _live, _build
from discord import ui
from layout import body, footer, card
from icons import ico

INSTANCIA = secrets.token_hex(2).upper()  # muda a cada cópia/reinício do bot
log_file.info("instância %s", INSTANCIA)

def resultado_embed(user, ok, msg):
    if ok:
        e = embed("🎉 VIP ativado com sucesso!", f"{msg}\n\n✨ Aproveite seus benefícios!", "ok")
        url = user.display_avatar.url
        if isinstance(url, str): e.set_thumbnail(url=url)
    else:
        e = embed("❌ Não foi possível resgatar", f"> {msg}", "erro")
        campo(e, "💡 O que fazer", "• Copie a key inteira, sem espaços\n• Confira se ela ainda não foi usada\n• Se continuar, chame um administrador")
    e.set_footer(text=f"{e.footer.text} • ID {INSTANCIA}")
    return e

def status_embed(guild, uid, b, title="Seu VIP"):
    e = embed(title, "", "vip")
    campo(e, "Usuário", f"<@{uid}>")
    if not b:
        campo(e, "Situação", "Nenhum VIP ativo.")
        return e
    what = f"<@&{b['role_id']}>" if b["type"] == "cargo" else f"<#{b['voice_id']}>"
    campo(e, "Situação", "Ativo")
    campo(e, "Benefício", f"{tipo(b['type'])}\n{what}")
    campo(e, "Ativado em", data(b["started_at"]))
    campo(e, "Expira em", data(b["expires_at"]) + (f"\n<t:{b['expires_at']}:R>" if b["expires_at"] else ""))
    campo(e, "Tempo restante", f"{resta(b)}\n`{barra(b)}`")
    member = guild.get_member(uid)
    url = member.display_avatar.url if member else None
    if isinstance(url, str): e.set_thumbnail(url=url)
    return e

def meu_status(guild, uid):
    e = status_embed(guild, uid, active(guild.id, uid))
    hist = rows("SELECT * FROM benefits WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 5", guild.id, uid)
    if hist:
        campo(e, "Seu histórico", "\n".join(f"{data(h['started_at'])} • {tipo(h['type'])} • {h['status']}" for h in hist))
    return e

def painel(bid):
    """Painel do benefício. Só o dono ou um admin podem agir."""
    def screen(i):
        b = benefit(bid)
        v = Panel()
        if not b or b["status"] != "ativo" or (b["user_id"] != i.user.id and not is_admin(i)):
            return embed("Painel VIP", "Benefício encerrado ou você não é o dono.", "erro"), v.nav()
        v.bid = bid
        e = status_embed(i.guild, b["user_id"], b, "Painel VIP")
        v.btn("Atualizar tempo", go(screen), row=0)
        if b["type"] == "cargo":
            async def renew(i): await reply(i, "Para renovar, resgate uma nova key quando o VIP atual expirar, ou peça mais tempo a um administrador.")
            v.btn("Como renovar", renew, "primary", row=0)
            return e, v.nav()
        e.add_field(name="Estado", value="Trancada" if b["locked"] else "Destrancada")

        def check(i):
            cur = benefit(bid)
            if not cur or cur["status"] != "ativo" or (cur["user_id"] != i.user.id and not is_admin(i)):
                raise ValueError("Você não pode controlar esta call.")
            voice = i.guild.get_channel(cur["voice_id"])
            if not voice: raise ValueError("A call não existe mais.")
            left = cooldown(("call", bid), 2)
            if left: raise ValueError(f"Aguarde {left}s.")
            return cur, voice

        async def done(i, action, notice):
            await log(i.guild, "painel", f"Painel VIP: {action}"[:250], i.user, f"Call de <@{benefit(bid)['user_id']}>")
            await show(i, screen, notice)

        def lock(state):
            async def cb(i):
                _, voice = check(i)
                await i.response.defer()
                ow = voice.overwrites_for(i.guild.default_role)
                ow.update(connect=not state, view_channel=True)
                await voice.set_permissions(i.guild.default_role, overwrite=ow)
                run("UPDATE benefits SET locked=? WHERE id=?", int(state), bid)
                await done(i, "trancou" if state else "destrancou", "Trancada." if state else "Destrancada.")
            return cb
        v.btn("Trancar", lock(True), disabled=bool(b["locked"]), row=1)
        v.btn("Destrancar", lock(False), disabled=not b["locked"], row=1)

        def picked(title, build):
            def sub(i):
                p = Panel()
                async def sel(i, item):
                    target = item.values[0]
                    if not isinstance(target, discord.Member) or target.bot or target.id == benefit(bid)["user_id"]:
                        raise ValueError("Escolha outro membro do servidor (não pode ser bot nem o dono).")
                    await show(i, build(target))
                p.sel(discord.ui.UserSelect, sel, "Escolha um membro", row=0)
                return embed(title, "Selecione abaixo.", "vip"), p.nav(screen)
            return sub

        def perms(target):
            def sub(i):
                p = Panel()
                def apply(allow):
                    async def cb(i):
                        cur, voice = check(i)
                        await i.response.defer()
                        for cid in (cur["voice_id"], cur["text_id"]):
                            ch = i.guild.get_channel(cid)
                            if ch: await ch.set_permissions(target, view_channel=True, connect=allow, send_messages=allow)
                        if not allow and target.voice and target.voice.channel == voice:
                            await target.move_to(None)
                        await done(i, f"{'permitiu' if allow else 'bloqueou'} {target}", "Permissão atualizada.")
                    return cb
                p.btn("Permitir", apply(True), "success")
                p.btn("Bloquear", apply(False), "danger", disabled=target.guild_permissions.administrator)
                return embed("Permissões", target.mention, "vip"), p.nav(screen)
            return sub

        def transfer(target):
            async def yes(i):
                cur, voice = check(i)
                if active(i.guild.id, target.id): raise ValueError("Essa pessoa já tem um VIP ativo.")
                run("UPDATE benefits SET user_id=? WHERE id=?", target.id, bid)
                run("INSERT OR IGNORE INTO used VALUES(?,?,?,0,?)", i.guild.id, cur["code"], target.id, cur["type"])
                old = await get_member(i.guild, cur["user_id"])
                for cid in (cur["voice_id"], cur["text_id"]):
                    ch = i.guild.get_channel(cid)
                    if ch:
                        await ch.set_permissions(target, view_channel=True, connect=True, speak=True, send_messages=True)
                        if old: await ch.set_permissions(old, overwrite=None)
                await log(i.guild, "painel", "Posse transferida", i.user, f"<@{cur['user_id']}> → {target.mention}")
                await finish(i, f"Posse transferida para {target.mention}.")
            return confirm(f"Transferir a call para {target.mention}? Você perde o controle.", yes, screen, admin=False)

        v.btn("Permissões", go(picked("Gerenciar permissões", perms)), row=2)
        v.btn("Transferir", go(picked("Transferir posse", transfer)), row=2)

        async def rename(i):
            async def submit(i, name):
                _, voice = check(i)
                if cooldown(("rename", bid), 300): raise ValueError("Renomeie no máximo 1 vez a cada 5 minutos.")
                await i.response.defer()
                await voice.edit(name=sanitize(name))
                await done(i, f"renomeou para {sanitize(name)}", "Renomeada.")
            await ask(i, "Renomear call", [("Novo nome", "", {"max_length": 90})], submit, admin=False, view=v)
        v.btn("Renomear", rename, row=3)

        async def settings(i):
            voice = i.guild.get_channel(b["voice_id"])
            if not voice: raise ValueError("A call não existe mais.")
            async def submit(i, limit, rate):
                _, voice = check(i)
                limit = inteiro(limit, 0, 99, "Limite")
                rate = inteiro(rate, 8, int(i.guild.bitrate_limit // 1000), "Bitrate (kbps)")
                await i.response.defer()
                await voice.edit(user_limit=limit, bitrate=rate * 1000)
                await done(i, f"limite {limit}, bitrate {rate}kbps", "Atualizado.")
            await ask(i, "Configurações da call", [("Limite de usuários (0 = sem limite)", voice.user_limit, {}),
                      ("Bitrate em kbps", voice.bitrate // 1000, {})], submit, admin=False, view=v)
        v.btn("Configurações", settings, row=3)

        async def delete(i):
            async def yes(i):
                check(i)
                await log(i.guild, "painel", "Painel VIP: deletou a call", i.user)
                await finish(i, "Call deletada. Seu VIP foi encerrado.")
                await encerrar(i.guild, bid, "excluido", i.user, "Deletada pelo painel")
            await show(i, confirm("Deletar a call encerra seu VIP. Sem volta.", yes, screen, admin=False))
        v.btn("Deletar call", delete, "danger", row=4)
        return e, v.nav()
    return screen

async def atualizar_paineis(bid):
    for v in list(_live):
        if getattr(v, "bid", None) != bid or not v.origin or v.is_finished(): continue
        v.stop()
        try: await v.origin.edit_original_response(view=_build(v.origin, painel(bid)))
        except discord.HTTPException: pass

listeners.append(atualizar_paineis)

async def open_vip(i):
    b = active(i.guild.id, i.user.id)
    if not b: return await reply(i, "Você não tem VIP ativo. Resgate uma key.", "vip")
    await open_panel(i, painel(b["id"]))

def lookup(i):
    v = Panel()
    async def sel(i, item):
        u = item.values[0]
        await i.response.send_message(view=card(status_embed(i.guild, u.id, active(i.guild.id, u.id), "Consulta de VIP")), ephemeral=True)
    v.sel(discord.ui.UserSelect, sel, "Escolha um membro")
    return embed("Consultar membro", "Selecione abaixo. Keys e notas nunca aparecem.", "vip"), v.nav()



def public_embed(gid, kind):
    p = "embed" if kind == "redeem" else "consult"
    e = embed(cfg(gid, f"{p}_title"), cfg(gid, f"{p}_desc"), int(cfg(gid, f"{p}_color")[1:], 16))
    if kind == "redeem":
        if cfg(gid, "embed_image"): e.set_image(url=cfg(gid, "embed_image"))
        if cfg(gid, "embed_thumb"): e.set_thumbnail(url=cfg(gid, "embed_thumb"))
    return e

class Persistent(ui.LayoutView):
    def __init__(self): super().__init__(timeout=None)
    async def on_error(self, i, err, item): await oops(i, err)

    def button(self, label, custom_id, cb, style=discord.ButtonStyle.secondary, emoji=None):
        b = ui.Button(label=label, custom_id=custom_id, style=style, emoji=emoji)
        b.callback = cb
        return b

class PublicView(Persistent):
    def __init__(self, e=None, text="Resgatar Key", emoji="auto"):
        super().__init__()
        e = e or embed("Seja VIP")
        emoji = ico("key", "\U0001F511") if emoji == "auto" else emoji or None
        b = self.button(text, "vip:redeem", self.on_redeem, discord.ButtonStyle.success, emoji)
        self.add_item(ui.Container(*body(e), ui.Separator(), ui.ActionRow(b), accent_colour=e.colour))

    async def on_redeem(self, i):
        async def submit(i, code):
            await i.response.defer(ephemeral=True, thinking=True)
            ok, msg = await redeem(i.guild, i.user, code)
            await i.followup.send(view=card(resultado_embed(i.user, ok, msg)), ephemeral=True)
        await ask(i, "Resgatar Key", [("Digite sua key", "", {"max_length": 100, "min_length": 4})], submit, admin=False)

class ConsultView(Persistent):
    def __init__(self, e=None):
        super().__init__()
        e = e or embed("Central VIP")
        mine = self.button("Ver", "sv:me", self.on_mine, discord.ButtonStyle.primary, ico("user"))
        other = self.button("Consultar", "sv:user", self.on_other, emoji=ico("search"))
        self.add_item(ui.Container(
            *body(e), ui.Separator(spacing=discord.SeparatorSpacing.large),
            ui.Section(ui.TextDisplay("**Meu VIP**\n-# Seu status e histórico."), accessory=mine),
            ui.Section(ui.TextDisplay("**Consultar membro**\n-# Ver o VIP de outra pessoa."), accessory=other),
            accent_colour=e.colour))

    async def on_mine(self, i):
        await i.response.send_message(view=card(meu_status(i.guild, i.user.id)), ephemeral=True)

    async def on_other(self, i): await open_panel(i, lookup)

class CallButton(Persistent):
    def __init__(self, mention=""):
        super().__init__()
        b = self.button("Abrir painel", "vip:callpanel", self.on_open, discord.ButtonStyle.primary, ico("gear"))
        self.add_item(ui.Container(ui.Section(ui.TextDisplay(f"{mention} Sua call está pronta.".strip()), accessory=b),
                                   accent_colour=0xF1C40F))

    async def on_open(self, i):
        b = one("SELECT * FROM benefits WHERE text_id=? AND status='ativo'", i.channel_id)
        if not b or (b["user_id"] != i.user.id and not is_admin(i)):
            return await reply(i, "Só o dono da call ou um admin.", "erro")
        await open_panel(i, painel(b["id"]))

async def publish(guild, kind="redeem", recreate=False):
    """Envia ou edita a mensagem pública fixa."""
    gid = guild.id
    ch = guild.get_channel(cfg_id(gid, f"{kind}_channel"))
    if not ch: return "Defina o canal primeiro."
    e = public_embed(gid, kind)
    view = PublicView(e, cfg(gid, "btn_text"), cfg(gid, "btn_emoji")) if kind == "redeem" else ConsultView(e)
    old, _, oid = cfg(gid, f"{kind}_message").partition(":")
    och = guild.get_channel(int(old)) if oid else None
    if och:
        msg = och.get_partial_message(int(oid))
        try:
            if not recreate and och.id == ch.id:
                await msg.edit(view=view)
                return f"Mensagem atualizada em {ch.mention}."
        except discord.NotFound: pass
        except discord.HTTPException:  # mensagem no formato antigo, ou valor recusado
            new = await ch.send(view=view)
            setcfg(gid, f"{kind}_message", f"{ch.id}:{new.id}")
            try: await msg.delete()
            except discord.HTTPException: pass
            return f"Mensagem publicada em {ch.mention}."
    new = await ch.send(view=view)
    setcfg(gid, f"{kind}_message", f"{ch.id}:{new.id}")
    if och:
        try: await och.get_partial_message(int(oid)).delete()
        except discord.HTTPException: pass
    return f"Mensagem publicada em {ch.mention}."

