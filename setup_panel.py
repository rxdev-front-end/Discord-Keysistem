"""/setup"""
import os, re
import discord
from base import *
from core import *
from ui import *
from icons import ico
from vip import publish, public_embed

MSGS = {"msg_sucesso": "Sucesso", "msg_invalida": "Key inválida", "msg_expirada": "Key expirada", "msg_revogada": "Key revogada", "msg_esgotada": "Key já usada",
        "msg_resgatada": "Key já resgatada", "msg_javip": "Usuário já VIP", "msg_expiracao": "Notificação de expiração",
        "msg_revogacao": "Notificação de revogação",
        "msg_aviso": "Aviso de VIP acabando"}

def diagnostico(i):
    g, me = i.guild, i.guild.me
    p = me.guild_permissions
    perms = {"manage_roles": "Gerenciar cargos", "manage_channels": "Gerenciar canais", "move_members": "Mover membros",
             "send_messages": "Enviar mensagens", "embed_links": "Inserir links", "connect": "Conectar", "speak": "Falar"}
    e = embed("Diagnóstico", "Verificação do que o bot precisa.", "config")
    campo(e, "Permissões em falta", "\n".join(n for k, n in perms.items() if not getattr(p, k)) or "nenhuma")
    campo(e, "Não configurado", "\n".join(l for k, (l, _) in PLACES.items() if not cfg(g.id, k) and k != "log_backup") or "tudo pronto")
    ids = {r["target_id"] for r in rows("SELECT * FROM keys WHERE guild_id=? AND type='cargo'", g.id)}
    bad = [f"<@&{x}>" for x in ids if (role := g.get_role(x)) and role >= me.top_role]
    campo(e, "Cargos acima do bot", "\n".join(bad) or "nenhum")
    campo(e, "Keys salvas", one("SELECT COUNT(*) n FROM keys WHERE guild_id=?", g.id)["n"])
    campo(e, "Banco de dados", f"`{os.getenv('DB_PATH') or os.path.join(HERE, 'sejavip.db')}`")
    v = Panel(True)
    return e, v.nav(home)

def home(i):
    v = Panel(True)
    for label, emoji, scr in (("Embed de Resgate", "", embed_menu), ("Botão", "", button_menu), ("Mensagens", "", messages),
                              ("Canais e Cargos", "", places), ("Avançado", "", advanced), ("Ver Configurações", "", current),
                              ("Diagnóstico", "", diagnostico)):
        v.btn(label, go(scr), emoji=emoji)
    return embed("Configuração", "Configure tudo por aqui, sem editar código.", "config"), v.nav()

async def save(i, key, value, screen, repost=None):
    gid = i.guild.id
    old = cfg(gid, key)
    setcfg(gid, key, value)
    if not i.response.is_done(): await i.response.defer()
    note = "Salvo."
    try:
        if repost and cfg(gid, f"{repost}_channel"): note = await publish(i.guild, repost)
        await show(i, screen, note)
    except discord.HTTPException as ex:
        setcfg(gid, key, old)
        await show(i, screen, f"O Discord recusou esse valor (ou falta permissão). Nada mudou. ({ex.status})")
        return
    await log(i.guild, "config", "Configuração alterada", i.user, f"**{key}**: `{str(old)[:300]}` → `{str(value)[:300]}`")

def editor(v, label, key, screen, check=lambda s: s, repost=None, row=None, **kw):
    """Botão que abre um modal de um campo, valida e salva."""
    async def cb(i):
        async def submit(i, value):
            await save(i, key, check(value), screen, repost)
        await ask(i, label, [(label, cfg(i.guild.id, key), kw)], submit, view=v)
    v.btn(label, cb, row=row)

def url(s):
    if s and not re.fullmatch(r"https?://\S+", s): raise ValueError("Use uma URL http(s) ou deixe vazio.")
    return s

def color(s):
    if not re.fullmatch(r"#?[0-9a-fA-F]{6}", s): raise ValueError("Cor no formato #RRGGBB.")
    return "#" + s.lstrip("#").upper()

def embed_menu(i):
    v = Panel(True)
    editor(v, "Título", "embed_title", embed_menu, repost="redeem", max_length=256)
    editor(v, "Descrição", "embed_desc", embed_menu, repost="redeem", max_length=3000, style=discord.TextStyle.paragraph)
    editor(v, "Cor", "embed_color", embed_menu, color, repost="redeem", max_length=7)
    editor(v, "Imagem", "embed_image", embed_menu, url, repost="redeem", required=False, max_length=500)
    editor(v, "Thumbnail", "embed_thumb", embed_menu, url, repost="redeem", required=False, max_length=500)
    head = embed("Embed de Resgate", f"Cor atual: `{cfg(i.guild.id, 'embed_color')}`\nPrévia abaixo.", "config")
    return [head, public_embed(i.guild.id, "redeem")], v.nav(home)

def button_menu(i):
    gid = i.guild.id
    v = Panel(True)
    editor(v, "Texto do botão", "btn_text", button_menu, repost="redeem", row=0, max_length=80)
    editor(v, "Emoji do botão", "btn_emoji", button_menu, repost="redeem", row=0, required=False, max_length=60)
    async def noop(i): await i.response.defer()
    em = cfg(gid, "btn_emoji")
    v.btn(cfg(gid, "btn_text"), noop, "success", row=1, emoji=ico("key", "\U0001F511") if em == "auto" else em)
    return embed("Botão", "A linha de baixo é a prévia.", "config"), v.nav(home)

def messages(i):
    v = Panel(True)
    async def sel(i, item): await show(i, message(item.values[0]))
    v.sel(discord.ui.Select, sel, "Qual mensagem?", options=[discord.SelectOption(label=t, value=k) for k, t in MSGS.items()])
    return embed("Mensagens", "Variáveis: `{usuario}` `{mencao}` `{tipo}` `{duracao}` `{expira}` `{restante}` `{canal}` `{cargo}` `{servidor}`", "config"), v.nav(home)

def message(key):
    def screen(i):
        raw = cfg(i.guild.id, key)
        sample = {"type": "cargo", "started_at": now(), "expires_at": now() + 7 * 86400, "voice_id": None, "role_id": i.guild.me.top_role.id}
        v = Panel(True)
        editor(v, "Editar", key, screen, max_length=1500, style=discord.TextStyle.paragraph)
        async def reset(i): await save(i, key, DEFAULTS[key], screen)
        v.btn("Restaurar padrão", reset)
        e = embed(f"{MSGS[key]}", f"```{raw}```\n**Prévia:**\n{render(raw, i.guild, i.user, sample)}", "config")
        return e, v.nav(messages)
    return screen

PLACES = {"redeem_channel": ("Canal de resgate", "text"), "log_channel": ("Canal de logs", "text"),
          "log_backup": ("Canal de logs reserva", "text"), "admin_role": ("Cargo admin do bot", "role"),
          "category": ("Categoria padrão das calls", "category"),
          "consult_channel": ("Canal de consulta", "text")}

def fmt_place(gid, key):
    v = cfg(gid, key)
    return "não definido" if not v else f"<@&{v}>" if key == "admin_role" else f"<#{v}>"

def places(i):
    gid = i.guild.id
    v = Panel(True)
    for key, (label, _) in PLACES.items():
        v.btn(label, go(place(key)), desc=fmt_place(gid, key))
    async def duration(i):
        async def submit(i, value):
            await save(i, "call_duration", parse_dur(value) or 0, places)
        await ask(i, "Duração padrão das calls", [("Ex.: 30d, 12h, permanente", "30d", {})], submit, view=v)
    v.btn("Duração padrão", duration, desc=dur(int(cfg(gid, "call_duration")) or None))
    e = embed("Canais e Cargos", "Toque em um item para alterar.", "config")
    return e, v.nav(home)

def place(key):
    label, kind = PLACES[key]
    def screen(i):
        v = Panel(True)
        async def sel(i, item):
            if key in ("admin_role", "log_channel", "log_backup") and not i.user.guild_permissions.administrator:
                raise ValueError("Só administradores do servidor podem mudar isso.")
            val = item.values[0]
            if key.startswith("log") and i.guild.get_channel(val.id).permissions_for(i.guild.default_role).view_channel:
                raise ValueError("Canal de logs precisa ser privado (oculto para @everyone).")
            if key == "admin_role" and val.id == i.guild.id: raise ValueError("@everyone não pode ser admin.")
            await save(i, key, val.id, places, repost={"redeem_channel": "redeem", "consult_channel": "consult"}.get(key))
        if kind == "role": v.sel(discord.ui.RoleSelect, sel, label)
        else: v.sel(discord.ui.ChannelSelect, sel, label,
                    channel_types=[discord.ChannelType.category if kind == "category" else discord.ChannelType.text])
        return embed(f"{label}", f"Atual: {fmt_place(i.guild.id, key)}", "config"), v.nav(places)
    return screen

TOGGLES = {"dm_resgate": "DM no resgate", "dm_expira": "DM ao expirar", "dm_revoga": "DM ao revogar", "dm_aviso": "DM antes de acabar", "logs": "Logs"}

def advanced(i):
    gid = i.guild.id
    v = Panel(True)
    editor(v, "Prefixo das calls", "call_prefix", advanced, row=0, max_length=30)
    editor(v, "Formato da key", "key_format", advanced, valid_format, row=0, max_length=40)
    editor(v, "Cooldown (s)", "cooldown", advanced, lambda s: inteiro(s, 0, 3600, "Cooldown"), row=0)
    for key, label in TOGGLES.items():
        on = cfg(gid, key) == "1"
        async def toggle(i, key=key, on=on):
            if key == "logs" and not i.user.guild_permissions.administrator:
                raise ValueError("Só administradores do servidor podem desligar os logs.")
            if key == "logs" and on:  # registra antes de desligar
                await i.response.defer()
                await log(i.guild, "config", "Logs desativados", i.user)
            await save(i, key, int(not on), advanced)
        v.btn(f"{label}: {'sim' if on else 'não'}", toggle, "success" if on else "secondary", row=1 if key != "logs" else 2)
    async def recreate(i):
        await i.response.defer()
        result = await publish(i.guild, recreate=True)
        await log(i.guild, "config", "Embed de resgate recriada", i.user)
        await show(i, advanced, result)
    async def purge(i):
        async def submit(i, days):
            n = inteiro(days, 1, 3650, "Dias")
            async def yes(i):
                cut = now() - n * 86400
                dead = [k["id"] for k in rows("SELECT * FROM keys WHERE guild_id=?", gid)
                        if key_status(k) != "ativa" and (k["revoked_at"] or k["expires_at"] or k["created_at"]) < cut
                        and not one("SELECT 1 FROM benefits WHERE guild_id=? AND code=? AND status='ativo'", gid, k["code"])]
                for kid in dead: run("DELETE FROM keys WHERE id=?", kid)
                b = run("DELETE FROM benefits WHERE guild_id=? AND status!='ativo' AND pending=0 AND ended_at<?", gid, cut).rowcount
                await log(i.guild, "config", "Limpeza de dados", i.user, f"Keys: {len(dead)} • VIPs antigos: {b}")
                await show(i, advanced, f"Removidos: {len(dead)} keys e {b} VIPs.")
            await show(i, confirm(f"Apagar dados encerrados há mais de {n} dias?", yes, advanced))
        await ask(i, "Limpar dados expirados", [("Mais antigos que quantos dias?", "30", {})], submit, view=v)
    v.btn("Recriar Embed", recreate, "primary", row=2)
    def warn_check(s):
        vals = [parse_dur(x, permanent=()) for x in s.split(",")]
        if len(vals) > 3: raise ValueError("No máximo 3 avisos.")
        return s
    editor(v, "Avisar antes (ex.: 24h, 1h)", "warn_before", advanced, warn_check, row=3, max_length=40)
    v.btn("Limpar Expirados", purge, "danger", row=2)
    e = embed("Avançado", "", "config")
    campo(e, "Prefixo das calls", f"`{cfg(gid, 'call_prefix')}`")
    campo(e, "Formato da key", f"`{cfg(gid, 'key_format')}`")
    campo(e, "Espera entre resgates", f"{cfg(gid, 'cooldown')} segundos")
    campo(e, "Avisar antes de acabar", cfg(gid, "warn_before"))
    return e, v.nav(home)

def current(i):
    gid = i.guild.id
    e = embed("Configurações atuais", "", "config")
    campo(e, "Embed de resgate", f"Título: {cfg(gid, 'embed_title')[:100]}\nCor: {cfg(gid, 'embed_color')}\nBotão: {cfg(gid, 'btn_text')}")
    campo(e, "Embed de consulta", f"Título: {cfg(gid, 'consult_title')[:100]}\nCor: {cfg(gid, 'consult_color')}")
    campo(e, "Canais e cargos", "\n".join(f"{l}: {fmt_place(gid, k)}" for k, (l, _) in PLACES.items()))
    campo(e, "Calls e keys", f"Prefixo: {cfg(gid, 'call_prefix')}\nDuração: {dur(int(cfg(gid, 'call_duration')) or None)}\n"
                             f"Formato: {cfg(gid, 'key_format')}\nEspera: {cfg(gid, 'cooldown')}s\nAvisos antes do fim: {cfg(gid, 'warn_before')}")
    campo(e, "Notificações", "\n".join(f"{l}: {'ligado' if cfg(gid, k) == '1' else 'desligado'}" for k, l in TOGGLES.items()))
    return e, Panel(True).nav(home)
