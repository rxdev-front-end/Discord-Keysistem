"""Regras de negócio: logs, resgate, encerramento e expiração."""
import discord
from base import *
from layout import card

LOG_STYLE = {"criar": ("", 0x2ECC71), "resgate": ("", 0x3498DB), "revogar": ("", 0xE74C3C),
             "expirar": ("", 0xE67E22), "painel": ("", 0xF1C40F), "config": ("", 0x95A5A6),
             "admin": ("", 0x9B59B6), "aviso": ("", 0xFEE75C)}
_busy = set()
log_file.info("BANCO: %s | %s keys salvas", os.getenv("DB_PATH") or os.path.join(HERE, "sejavip.db"),
              one("SELECT COUNT(*) n FROM keys")["n"])
listeners = []  # avisados quando um benefício muda (atualiza painéis abertos)

async def notify(bid):
    for f in listeners:
        try: await f(bid)
        except Exception: log_file.exception("falha ao atualizar painel")

def fmt_detail(d):
    out = []
    for line in d.replace(" • ", "\n").split("\n"):
        label, sep, rest = line.partition(": ")
        if sep and 1 < len(label) < 30 and not set("`<*") & set(label):
            line = f"**{label.capitalize()}:** {rest}"
        out.append(line)
    return "\n".join(out)

async def log(guild, cat, title, actor=None, detail=""):
    run("INSERT INTO audit(guild_id,actor,action,detail,at) VALUES(?,?,?,?,?)", guild.id, actor.id if actor else 0, title, detail, now())
    log_file.info("[%s] %s | por=%s | %s", guild.id, title, actor.id if actor else "sistema", detail)
    if cfg(guild.id, "logs") != "1": return
    _, color = LOG_STYLE[cat]
    e = embed(title, fmt_detail(detail), color)
    campo(e, "Responsável", actor.mention if actor else "Sistema")
    campo(e, "Quando", data(now()))
    for k in ("log_channel", "log_backup"):
        ch = guild.get_channel(cfg_id(guild.id, k))
        if ch:
            try:
                await ch.send(view=card(e))
                return
            except discord.HTTPException as ex:
                log_file.warning("falha no canal de logs: %s", ex)

async def get_member(guild, uid):
    m = guild.get_member(uid)
    if m: return m
    try: return await guild.fetch_member(uid)
    except discord.NotFound: return None

def render(text, guild, user, b=None):
    vals = {"usuario": user.display_name, "mencao": user.mention, "servidor": guild.name,
            "tipo": "", "restante": "", "duracao": "", "expira": "", "canal": "", "cargo": ""}
    if b:
        vals.update(tipo=tipo(b["type"]), restante=resta(b), expira=data(b["expires_at"]),
                    duracao=dur(b["expires_at"] - b["started_at"]) if b["expires_at"] else "permanente",
                    canal=f"<#{b['voice_id']}>" if b["voice_id"] else "",
                    cargo=f"<@&{b['role_id']}>" if b["role_id"] else "")
    for k, v in vals.items(): text = text.replace("{" + k + "}", v)
    return text[:4000]

async def dm(user, **kw):
    try:
        await user.send(**kw); return True
    except discord.HTTPException:
        return False

def active(gid, uid): return one("SELECT * FROM benefits WHERE guild_id=? AND user_id=? AND status='ativo'", gid, uid)
def benefit(bid): return one("SELECT * FROM benefits WHERE id=?", bid)

async def limpar(guild, b):
    """Remove cargo/canais. Se o Discord falhar, fica pendente e o loop tenta de novo."""
    try:
        if b["type"] == "cargo":
            m, role = await get_member(guild, b["user_id"]), guild.get_role(b["role_id"])
            cur = active(guild.id, b["user_id"])  # não tira cargo de um VIP novo
            if m and role and not (cur and cur["role_id"] == b["role_id"]):
                await m.remove_roles(role, reason="Seja VIP: benefício encerrado")
        else:
            for cid in (b["voice_id"], b["text_id"]):
                ch = guild.get_channel(cid or 0)
                if ch:
                    try: await ch.delete(reason="Seja VIP: benefício encerrado")
                    except discord.NotFound: pass
            if b["voice_id"]:
                await log(guild, "expirar", "Call deletada", detail=f"Dono: <@{b['user_id']}> • motivo: {b['status']}")
        run("UPDATE benefits SET pending=0 WHERE id=?", b["id"])
    except discord.HTTPException as ex:
        log_file.warning("limpeza pendente do benefício %s: %s", b["id"], ex)

async def encerrar(guild, bid, status, actor=None, motivo=""):
    cur = run("UPDATE benefits SET status=?, ended_at=?, pending=1 WHERE id=? AND status='ativo'", status, now(), bid)
    if not cur.rowcount: return False
    b = benefit(bid)
    await limpar(guild, b)
    await notify(bid)
    user = await get_member(guild, b["user_id"])
    kind = {"expirado": ("msg_expiracao", "dm_expira"), "revogado": ("msg_revogacao", "dm_revoga")}.get(status)
    note = ""
    if user and kind and cfg(guild.id, kind[1]) == "1":
        if not await dm(user, view=card(embed("Seu VIP", render(cfg(guild.id, kind[0]), guild, user, b), "aviso"))):
            note = "\nDM fechada: usuário não foi avisado."
    cat = {"expirado": "expirar", "revogado": "revogar"}.get(status, "aviso")
    await log(guild, cat, f"VIP encerrado ({status})", actor,
              f"Usuário: <@{b['user_id']}>\nTipo: {tipo(b['type'])}\nKey: `{mask(b['code'])}`\n{motivo}{note}")
    return True

async def revogar_key(guild, code, actor):
    k = one("SELECT uses FROM keys WHERE guild_id=? AND code=?", guild.id, code)
    run("UPDATE keys SET revoked=1, revoked_at=? WHERE guild_id=? AND code=?", now(), guild.id, code)
    hit = rows("SELECT id,user_id FROM benefits WHERE guild_id=? AND code=? AND status='ativo'", guild.id, code)
    for b in hit:
        await encerrar(guild, b["id"], "revogado", actor, "Key revogada")
    who = ", ".join(f"<@{b['user_id']}>" for b in hit)[:1500] or "ninguém"
    await log(guild, "revogar", "Key revogada", actor,
              f"Key: `{mask(code)}`\nJá resgatada: {'sim' if k and k['uses'] else 'não'}\nAfetados: {who}")
    return len(hit)

async def create_voice(guild, member, category):
    full = discord.PermissionOverwrite(view_channel=True, connect=True, speak=True, send_messages=True, read_message_history=True)
    ow = {guild.default_role: discord.PermissionOverwrite(view_channel=True, connect=False, send_messages=False), member: full, guild.me: full}
    role = guild.get_role(cfg_id(guild.id, "admin_role"))
    if role: ow[role] = full
    name = sanitize(cfg(guild.id, "call_prefix") + member.display_name)
    return await guild.create_voice_channel(name, category=category, overwrites=ow)

async def redeem(guild, member, code, manual_by=None):
    """Retorna (ok, mensagem)."""
    gid, uid = guild.id, member.id
    achada = re.search(r"FA[1I]TH-[A-Z0-9]{9}(?![A-Z0-9])", code.upper())
    code = "FA1TH-" + achada[0][6:] if achada else clean_code(code)
    if (gid, uid) in _busy:
        return False, "Já existe um resgate seu em andamento."
    if not manual_by:
        left = cooldown(("resgate", gid, uid), int(cfg(gid, "cooldown")))
        if left: return False, f"Aguarde {left}s para tentar de novo."
    def fail(k): return False, render(cfg(gid, k), guild, member)
    # Da leitura até a reserva não há await: isso impede uso duplo da key.
    k = one("SELECT * FROM keys WHERE guild_id=? AND code=?", gid, code)
    if not k:
        log_file.warning("KEY NÃO ENCONTRADA: recebida=%r servidor=%s keys_neste_servidor=%s keys_no_banco=%s existe_em_outro_servidor=%s",
                         code, gid, one("SELECT COUNT(*) n FROM keys WHERE guild_id=?", gid)["n"],
                         one("SELECT COUNT(*) n FROM keys")["n"], bool(one("SELECT 1 FROM keys WHERE code=?", code)))
        return fail("msg_invalida")
    st = key_status(k)
    if st == "revogada": return fail("msg_revogada")
    if st == "expirada": return fail("msg_expirada")
    if one("SELECT 1 FROM used WHERE guild_id=? AND code=? AND user_id=?", gid, code, uid): return fail("msg_resgatada")
    if st == "esgotada": return fail("msg_esgotada")
    if active(gid, uid): return fail("msg_javip")

    role = category = None
    if k["type"] == "cargo":
        role = guild.get_role(k["target_id"])
        if not role or role >= guild.me.top_role:
            await log(guild, "aviso", "Falha no resgate", detail="Cargo inexistente ou acima do cargo do bot.")
            return False, "Recompensa indisponível. Avise um administrador."
    else:
        category = guild.get_channel(k["target_id"] or cfg_id(gid, "category"))
        if not isinstance(category, discord.CategoryChannel):
            await log(guild, "aviso", "Falha no resgate", detail="Categoria de calls não encontrada.")
            return False, "Recompensa indisponível. Avise um administrador."

    t = now()
    exp = t + k["duration"] if k["duration"] else None
    _busy.add((gid, uid))
    run("UPDATE keys SET uses=uses+1 WHERE id=?", k["id"])
    run("INSERT INTO used VALUES(?,?,?,?,?)", gid, code, uid, t, k["type"])
    bid = run("INSERT INTO benefits(guild_id,user_id,code,type,role_id,category_id,started_at,expires_at) VALUES(?,?,?,?,?,?,?,?)",
              gid, uid, code, k["type"], role.id if role else None, category.id if category else None, t, exp).lastrowid
    try:
        if role:
            await member.add_roles(role, reason="Seja VIP: resgate")
        else:
            voice = await create_voice(guild, member, category)
            run("UPDATE benefits SET voice_id=? WHERE id=?", voice.id, bid)
    except discord.HTTPException as ex:
        rollback(bid)
        await log(guild, "aviso", "Falha no resgate", detail=f"<@{uid}>: {ex}")
        return False, "Não consegui entregar a recompensa. Sua key **não** foi consumida."
    finally:
        _busy.discard((gid, uid))

    b = benefit(bid)
    if not b or b["status"] != "ativo":  # revogado durante a criação
        if b: await limpar(guild, b)
        return fail("msg_revogada")
    if b["type"] == "call":
        await log(guild, "criar", "Call criada", member, f"<#{b['voice_id']}>")
    msg = render(cfg(gid, "msg_sucesso"), guild, member, b)
    if b["type"] == "call" and "/painel-vip" not in msg:
        msg += "\n\nUse `/painel-vip` em qualquer chat para configurar sua call."
    if cfg(gid, "dm_resgate") == "1":
        await dm(member, view=card(embed("VIP ativado", msg, "ok")))
    await log(guild, "resgate", "Key resgatada", manual_by or member,
              f"Usuário: {member.mention}\nKey: `{mask(code)}`\nRecompensa: {tipo(k['type'])}\nDuração: {dur(k['duration'])}")
    return True, msg

def rollback(bid):
    b = benefit(bid)
    if not b: return
    run("DELETE FROM benefits WHERE id=?", bid)
    run("DELETE FROM used WHERE guild_id=? AND code=? AND user_id=?", b["guild_id"], b["code"], b["user_id"])
    run("UPDATE keys SET uses=max(uses-1,0) WHERE guild_id=? AND code=?", b["guild_id"], b["code"])

async def tick(client):
    for k in rows("SELECT * FROM keys WHERE expired_logged=0 AND revoked=0 AND expires_at<=?", now()):
        g = client.get_guild(k["guild_id"])
        if g:
            run("UPDATE keys SET expired_logged=1 WHERE id=?", k["id"])
            if key_status(k) == "expirada":
                await log(g, "expirar", "Key expirada", detail=f"`{mask(k['code'])}`")
    for b in rows("SELECT * FROM benefits WHERE (status='ativo' AND expires_at<=?) OR pending=1", now()):
        g = client.get_guild(b["guild_id"])
        if not g or g.unavailable: continue
        try:
            if b["status"] == "ativo": await encerrar(g, b["id"], "expirado")
            else: await limpar(g, b)
        except Exception:
            log_file.exception("erro expirando %s", b["id"])

async def avisar(client):
    """DM quando o VIP está perto de acabar."""
    for b in rows("SELECT * FROM benefits WHERE status='ativo' AND expires_at>?", now()):
        g = client.get_guild(b["guild_id"])
        if not g or g.unavailable or cfg(g.id, "dm_aviso") != "1": continue
        left, total = b["expires_at"] - now(), b["expires_at"] - b["started_at"]
        limits = [parse_dur(x) for x in cfg(g.id, "warn_before").split(",")]
        stage = sum(1 for t in limits if left <= t < total)
        if stage <= b["warned"]: continue
        run("UPDATE benefits SET warned=? WHERE id=?", stage, b["id"])
        try:
            user = await get_member(g, b["user_id"])
            if user and not await dm(user, view=card(embed("Seu VIP está acabando", render(cfg(g.id, "msg_aviso"), g, user, b), "aviso"))):
                await log(g, "aviso", "Aviso de expiração não entregue", detail=f"<@{b['user_id']}> está com a DM fechada.")
        except discord.HTTPException as ex:
            log_file.warning("aviso de expiração: %s", ex)

async def reconciliar(client):
    """Após reiniciar: detecta saídas, cargos/canais apagados e resgates interrompidos."""
    for b in rows("SELECT * FROM benefits WHERE status='ativo'"):
        g = client.get_guild(b["guild_id"])
        if not g or g.unavailable or (b["guild_id"], b["user_id"]) in _busy: continue
        try:
            m = await get_member(g, b["user_id"])
            if b["type"] == "call" and not b["voice_id"]: rollback(b["id"])
            elif not m: await encerrar(g, b["id"], "saiu", motivo="Saiu do servidor")
            elif b["type"] == "cargo":
                role = g.get_role(b["role_id"])
                if not role: await encerrar(g, b["id"], "invalido", motivo="Cargo apagado")
                elif role not in m.roles: await m.add_roles(role, reason="Seja VIP: restaurando benefício")
            elif not (voice := g.get_channel(b["voice_id"])): await encerrar(g, b["id"], "excluido", motivo="Canal apagado")
            else:  # calls antigas: @everyone passa a ver
                ow = voice.overwrites_for(g.default_role)
                want = (True, False if b["locked"] else True)
                if (ow.view_channel, ow.connect) != want:
                    ow.update(view_channel=want[0], connect=want[1])
                    await voice.set_permissions(g.default_role, overwrite=ow)
        except Exception:
            log_file.exception("erro reconciliando %s", b["id"])
