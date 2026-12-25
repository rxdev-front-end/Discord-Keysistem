"""Fa1th Points: tempo em call, ranking, loja e administração."""
import time
import discord
from discord import ui
from base import *
from core import *
from ui import *
from layout import body, card
import keyview

db.executescript("""
CREATE TABLE IF NOT EXISTS points(guild_id INT, user_id INT, balance REAL DEFAULT 0, seconds INT DEFAULT 0, PRIMARY KEY(guild_id,user_id));
CREATE TABLE IF NOT EXISTS shop(id INTEGER PRIMARY KEY, guild_id INT, name TEXT, descr TEXT DEFAULT '', price INT, kind TEXT,
  target_id INT, duration INT, stock INT DEFAULT -1, per_user INT DEFAULT 0, mode TEXT DEFAULT 'ativar', active INT DEFAULT 1);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, guild_id INT, user_id INT, item_id INT, name TEXT, price INT, at INT, status TEXT);
""")
DEFAULTS.update({"pts_hour": "100", "pts_vip_bonus": "50", "pts_min_people": "1", "pts_skip_deaf": "sim",
                 "rank_title": "Ranking de Call | {servidor}", "rank_color": "#E3342F", "rank_thumb": "",
                 "rank_channel": "", "rank_message": "", "shop_channel": "", "shop_message": ""})
KINDS = {"cargo": "Cargo VIP", "call": "Call VIP", "perk": "Cargo de benefício (permanente)"}
RISKY = ("administrator", "manage_guild", "manage_roles", "manage_channels", "ban_members", "kick_members",
         "manage_webhooks", "manage_messages", "mention_everyone", "moderate_members")

def fp(n): return f"{int(n):,}".replace(",", ".") + " FP"
def horas(s): return f"{int(s) // 3600}h {int(s) % 3600 // 60:02d}min"
def wallet(gid, uid):
    r = one("SELECT * FROM points WHERE guild_id=? AND user_id=?", gid, uid)
    return (int(r["balance"]), r["seconds"]) if r else (0, 0)
def item_of(gid, iid): return one("SELECT * FROM shop WHERE guild_id=? AND id=?", gid, iid)

def credit(gid, uid, points=0.0, seconds=0):
    run("INSERT OR IGNORE INTO points(guild_id,user_id) VALUES(?,?)", gid, uid)
    run("UPDATE points SET balance=max(balance+?,0), seconds=seconds+? WHERE guild_id=? AND user_id=?", points, seconds, gid, uid)

# ---------- ganho por tempo em call ----------
_last = None

def acumular(client):
    """Chamado a cada 60 s."""
    global _last
    t = time.monotonic()
    delta = 0 if _last is None else min(round(t - _last), 90)
    _last = t
    if not delta: return
    for g in client.guilds:
        rate, bonus = int(cfg(g.id, "pts_hour")), int(cfg(g.id, "pts_vip_bonus"))
        minimo, deaf = int(cfg(g.id, "pts_min_people")), cfg(g.id, "pts_skip_deaf") == "sim"
        for ch in [*g.voice_channels, *g.stage_channels]:
            if ch == g.afk_channel: continue
            people = [m for m in ch.members if not m.bot]
            if len(people) < minimo: continue
            for m in people:
                if deaf and m.voice and (m.voice.self_deaf or m.voice.deaf): continue
                mult = 1 + bonus / 100 if active(g.id, m.id) else 1
                credit(g.id, m.id, rate * mult * delta / 3600, delta)

# ---------- mensagens públicas ----------
def tempo_longo(s):
    h, m, s = int(s) // 3600, int(s) % 3600 // 60, int(s) % 60
    return f"{h} {'hora' if h == 1 else 'horas'}, {m} {'minuto' if m == 1 else 'minutos'} e {s} {'segundo' if s == 1 else 'segundos'}"

def rank_embed(guild):
    gid = guild.id
    top = rows("SELECT * FROM points WHERE guild_id=? AND seconds>0 ORDER BY seconds DESC LIMIT 10", gid)
    medals = ["🥇 ", "🥈 ", "🥉 "]
    lines = [f"{medals[n] if n < 3 else ''}**{n + 1}.** <@{r['user_id']}>\n🕓 Tempo: **{tempo_longo(r['seconds'])}**"
             for n, r in enumerate(top)]
    e = discord.Embed(description="\n\n".join(lines) or "_Ninguém pontuou ainda. Entre em uma call!_",
                      color=int(cfg(gid, "rank_color")[1:], 16))
    icon = guild.icon.url if guild.icon else None
    e.set_author(name=cfg(gid, "rank_title").replace("{servidor}", guild.name)[:256], icon_url=icon)
    thumb = cfg(gid, "rank_thumb") or icon
    if thumb: e.set_thumbnail(url=thumb)
    e.set_footer(text=f"Atualizado em {data(now())}")
    return e

def shop_items(gid): return rows("SELECT * FROM shop WHERE guild_id=? AND active=1 ORDER BY price LIMIT 25", gid)

def shop_embed(gid):
    lines = []
    for it in shop_items(gid):
        extra = "esgotado" if it["stock"] == 0 else (f"restam {it['stock']}" if it["stock"] > 0 else "")
        time_ = "permanente" if it["kind"] == "perk" or not it["duration"] else dur(it["duration"])
        lines.append(f"**{it['name']}** — 💎 {fp(it['price'])}\n-# {time_}{' • ' + extra if extra else ''}"
                     f"{' • ' + it['descr'][:50] if it['descr'] else ''}")
    return embed("🛒 Loja Fa1th Points", "\n\n".join(lines) or "_A loja está vazia no momento._", "vip")

def saldo_card(gid, uid):
    bal, secs = wallet(gid, uid)
    pos = one("SELECT COUNT(*)+1 n FROM points WHERE guild_id=? AND seconds>?", gid, secs)["n"]
    e = embed("💎 Seus Fa1th Points", f"<@{uid}>", "vip")
    campo(e, "Saldo", fp(bal))
    campo(e, "Tempo em call", horas(secs))
    campo(e, "Posição no ranking", f"{pos}º" if secs else "sem posição")
    return card(e)

class RankView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        b = discord.ui.Button(label="Meus pontos", emoji="💎", custom_id="pts:me", style=discord.ButtonStyle.secondary)
        async def me(i): await i.response.send_message(view=saldo_card(i.guild.id, i.user.id), ephemeral=True)
        b.callback = me
        self.add_item(b)

    async def on_error(self, i, err, item): await oops(i, err)

class ShopView(ui.LayoutView):
    def __init__(self, gid=0):
        super().__init__(timeout=None)
        e, items = shop_embed(gid), shop_items(gid)
        opts = [discord.SelectOption(label=it["name"][:100], value=str(it["id"]), description=fp(it["price"])) for it in items]
        sel = ui.Select(custom_id="pts:buy", placeholder="Escolha um item para comprar",
                        options=opts or [discord.SelectOption(label="Loja vazia", value="0")])
        async def pick(i): await open_panel(i, buy_screen(int(i.data["values"][0])))
        sel.callback = pick
        b = ui.Button(label="Meu saldo", emoji="💎", custom_id="pts:me2")
        async def me(i): await i.response.send_message(view=saldo_card(i.guild.id, i.user.id), ephemeral=True)
        b.callback = me
        self.add_item(ui.Container(*body(e), ui.Separator(), ui.ActionRow(sel), ui.ActionRow(b), accent_colour=e.colour))

    async def on_error(self, i, err, item): await oops(i, err)

async def publicar(guild, kind):
    """kind: rank ou shop. Edita a mensagem fixa ou envia uma nova."""
    ch = guild.get_channel(cfg_id(guild.id, f"{kind}_channel"))
    if not ch: return "Defina o canal primeiro."
    kw = {"embed": rank_embed(guild), "view": RankView()} if kind == "rank" else {"view": ShopView(guild.id)}
    old, _, mid = cfg(guild.id, f"{kind}_message").partition(":")
    if mid and int(old) == ch.id:
        try:
            await ch.get_partial_message(int(mid)).edit(**kw)
            return "Mensagem atualizada."
        except discord.NotFound: pass
        except discord.HTTPException as ex:
            if ex.status != 400: raise  # 400: mensagem no formato antigo, envia outra
    msg = await ch.send(**kw)
    setcfg(guild.id, f"{kind}_message", f"{ch.id}:{msg.id}")
    och = guild.get_channel(int(old)) if mid else None
    if och:
        try: await och.get_partial_message(int(mid)).delete()
        except discord.HTTPException: pass
    return f"Publicado em {ch.mention}."

async def atualizar(guild, *kinds):
    for kind in kinds or ("rank", "shop"):
        if not cfg(guild.id, f"{kind}_channel"): continue
        try: await publicar(guild, kind)
        except discord.HTTPException as ex: log_file.warning("não atualizei %s: %s", kind, ex)

# ---------- compra ----------
def reservar(gid, uid, iid, tem_vip, cargos):
    """Valida e desconta os pontos, sem await no meio (evita compra dupla)."""
    it = item_of(gid, iid)
    if not it or not it["active"]: raise ValueError("Item indisponível.")
    if it["stock"] == 0: raise ValueError("Item esgotado.")
    if it["per_user"] and one("SELECT COUNT(*) n FROM orders WHERE guild_id=? AND user_id=? AND item_id=? AND status='ok'",
                              gid, uid, iid)["n"] >= it["per_user"]:
        raise ValueError("Você atingiu o limite de compras desse item.")
    if it["kind"] == "perk" and it["target_id"] in cargos: raise ValueError("Você já tem esse cargo.")
    if it["kind"] != "perk" and it["mode"] == "ativar" and tem_vip:
        raise ValueError("Você já tem um VIP ativo. Espere acabar para comprar outro.")
    paid = run("UPDATE points SET balance=balance-? WHERE guild_id=? AND user_id=? AND balance>=?", it["price"], gid, uid, it["price"])
    if not paid.rowcount: raise ValueError(f"Saldo insuficiente. Você tem {fp(wallet(gid, uid)[0])}.")
    run("UPDATE shop SET stock=stock-1 WHERE id=? AND stock>0", iid)
    oid = run("INSERT INTO orders(guild_id,user_id,item_id,name,price,at,status) VALUES(?,?,?,?,?,?,'processando')",
              gid, uid, iid, it["name"], it["price"], now()).lastrowid
    return it, oid

def estornar(it, oid, uid):
    run("UPDATE points SET balance=balance+? WHERE guild_id=? AND user_id=?", it["price"], it["guild_id"], uid)
    run("UPDATE shop SET stock=stock+1 WHERE id=? AND stock>=0", it["id"])
    run("UPDATE orders SET status='estornado' WHERE id=?", oid)

def gerar_key(gid, uid, it):
    for _ in range(20):
        code = new_code(cfg(gid, "key_format"))
        if one("SELECT 1 FROM used WHERE guild_id=? AND code=?", gid, code): continue
        cur = run("INSERT OR IGNORE INTO keys(guild_id,code,type,target_id,duration,max_uses,note,created_by,created_at) VALUES(?,?,?,?,?,1,?,?,?)",
                  gid, code, it["kind"], it["target_id"], it["duration"], f"Loja: {it['name']}", uid, now())
        if cur.rowcount:
            setcfg(gid, "created_total", int(cfg(gid, "created_total")) + 1)
            return code
    raise ValueError("Não consegui gerar a key.")

async def comprar(i, iid):
    g, m = i.guild, i.user
    if cooldown(("compra", g.id, m.id), 5): raise ValueError("Aguarde alguns segundos.")
    it, oid = reservar(g.id, m.id, iid, bool(active(g.id, m.id)), [r.id for r in m.roles])
    code = None
    try:
        await i.response.defer()
        if it["kind"] == "perk":
            role = g.get_role(it["target_id"])
            if not role or role >= g.me.top_role: raise ValueError("Cargo indisponível. Avise um administrador.")
            await m.add_roles(role, reason="Fa1th Points: compra")
            msg = f"Você recebeu o cargo {role.mention}."
        else:
            code = gerar_key(g.id, m.id, it)
            if it["mode"] == "ativar":
                ok, msg = await redeem(g, m, code, manual_by=m)
                if not ok: raise ValueError(msg)
            else:
                msg = "Sua key está abaixo (e também na sua DM). Use no canal de resgate."
    except Exception as ex:
        estornar(it, oid, m.id)
        if code: run("DELETE FROM keys WHERE guild_id=? AND code=? AND uses=0", g.id, code)
        if isinstance(ex, ValueError):
            return await finish(i, f"{ex}\n\nSeus pontos foram devolvidos.")
        log_file.exception("falha na compra")
        return await finish(i, "Não consegui entregar. Seus pontos foram devolvidos.")
    run("UPDATE orders SET status='ok' WHERE id=?", oid)
    await finish(i, f"✅ **{it['name']}** comprado por {fp(it['price'])}.\n\n{msg}")
    if code and it["mode"] == "key":
        for kw in keyview.messages(g.id, m.id, m.id, [code], "Sua key", [("Item", it["name"])]):
            await dm(m, **kw)
            await i.followup.send(ephemeral=True, **kw)
    await log(g, "resgate", "Compra na loja", m, f"Item: {it['name']}\nPreço: {fp(it['price'])}")
    await atualizar(g, "shop")

def buy_screen(iid):
    def screen(i):
        it, v = item_of(i.guild.id, iid), Panel()
        if not it or not it["active"]: return embed("Loja", "Item indisponível.", "erro"), v.nav()
        bal = wallet(i.guild.id, i.user.id)[0]
        e = embed("🛒 Confirmar compra", f"**{it['name']}**\n{it['descr']}", "vip")
        campo(e, "Preço", fp(it["price"]))
        campo(e, "Seu saldo", fp(bal))
        if it["kind"] != "perk":
            campo(e, "Entrega", "Ativado na hora" if it["mode"] == "ativar" else "Você recebe uma key")
        async def ok(i):
            if v.is_finished(): return
            v.stop()
            await comprar(i, iid)
        v.btn("Comprar", ok, "success", disabled=bal < it["price"] or it["stock"] == 0)
        return e, v.nav()
    return screen

# ---------- administração ----------
def menu(i):
    gid = i.guild.id
    v = Panel(True)
    v.btn("Ganhos", ganhos, desc="Pontos por hora, bônus e regras.")
    v.btn("Canais", go(canais), desc="Publicar ranking e loja.")
    v.btn("Visual do ranking", visual, desc="Título, cor e imagem.")
    v.btn("Itens da loja", go(itens), desc="Criar, editar e excluir.")
    v.btn("Pontos dos usuários", go(pessoas), desc="Dar, tirar ou definir.")
    v.btn("Compras", go(compras), desc="Histórico da loja.")
    async def zerar(i):
        async def yes(i):
            run("UPDATE points SET seconds=0 WHERE guild_id=?", gid)
            await log(i.guild, "admin", "Ranking zerado", i.user)
            await show(i, menu, "Ranking zerado. Os saldos foram mantidos.")
            await atualizar(i.guild, "rank")
        await show(i, confirm("Zerar o tempo de todos no ranking? Os saldos ficam.", yes, menu))
    v.btn("Zerar ranking", zerar, "danger", desc="Nova temporada.")
    e = embed("💎 Fa1th Points", "Sistema de pontos por tempo em call.")
    campo(e, "Regras atuais", f"{fp(int(cfg(gid, 'pts_hour')))}/hora • bônus VIP {cfg(gid, 'pts_vip_bonus')}%\n"
          f"Mínimo na call: {cfg(gid, 'pts_min_people')} • Ignorar surdo: {cfg(gid, 'pts_skip_deaf')}")
    from admin import home
    return e, v.nav(home)

async def ganhos(i):
    gid = i.guild.id
    async def submit(i, hour, bonus, people, deaf):
        hour, bonus = inteiro(hour, 0, 100000, "Pontos por hora"), inteiro(bonus, 0, 500, "Bônus")
        people = inteiro(people, 1, 25, "Mínimo")
        deaf = deaf.lower().replace("nao", "não")
        if deaf not in ("sim", "não"): raise ValueError("Ignorar surdo: responda sim ou não.")
        for k, val in (("pts_hour", hour), ("pts_vip_bonus", bonus), ("pts_min_people", people), ("pts_skip_deaf", deaf)):
            setcfg(gid, k, val)
        await log(i.guild, "config", "Ganhos de pontos alterados", i.user, f"{hour}/h • VIP +{bonus}% • mínimo {people} • surdo: {deaf}")
        await show(i, menu, "Salvo.")
        await atualizar(i.guild, "rank")
    await ask(i, "Configurar ganhos", [("Pontos por hora", cfg(gid, "pts_hour"), {}),
              ("Bônus para VIPs (%)", cfg(gid, "pts_vip_bonus"), {}),
              ("Mínimo de pessoas na call", cfg(gid, "pts_min_people"), {}),
              ("Ignorar quem está surdo? (sim/não)", cfg(gid, "pts_skip_deaf"), {})], submit)

async def visual(i):
    gid = i.guild.id
    async def submit(i, title, color, thumb):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color): raise ValueError("Cor no formato #RRGGBB.")
        if thumb and not re.fullmatch(r"https?://\S+", thumb): raise ValueError("URL inválida.")
        for k, val in (("rank_title", title), ("rank_color", color), ("rank_thumb", thumb)): setcfg(gid, k, val)
        await show(i, menu, "Visual salvo.")
        await atualizar(i.guild, "rank")
    await ask(i, "Visual do ranking", [("Título ({servidor} = nome)", cfg(gid, "rank_title"), {}),
              ("Cor (#RRGGBB)", cfg(gid, "rank_color"), {}),
              ("Imagem do canto (URL, opcional)", cfg(gid, "rank_thumb"), {"required": False, "max_length": 500})], submit)

def canais(i):
    v = Panel(True)
    for kind, label in (("rank", "Canal do ranking"), ("shop", "Canal da loja")):
        async def sel(i, item, kind=kind):
            await i.response.defer()
            setcfg(i.guild.id, f"{kind}_channel", item.values[0].id)
            try: note = await publicar(i.guild, kind)
            except discord.Forbidden: note = "Sem permissão para escrever nesse canal."
            await show(i, canais, note)
        v.sel(discord.ui.ChannelSelect, sel, label, channel_types=[discord.ChannelType.text])
    return embed("Canais", "Escolha onde publicar. O ranking atualiza a cada 5 minutos."), v.nav(menu)

def itens(i):
    gid = i.guild.id
    v = Panel(True)
    found = rows("SELECT * FROM shop WHERE guild_id=? ORDER BY price LIMIT 25", gid)
    if found:
        async def sel(i, item): await show(i, editar(int(item.values[0])))
        v.sel(discord.ui.Select, sel, "Editar item", options=[discord.SelectOption(
            label=f"{it['name']}{'' if it['active'] else ' (oculto)'}"[:100], value=str(it["id"]), description=fp(it["price"])) for it in found])
    v.btn("Novo item", go(novo), "success", disabled=len(found) >= 25)
    async def sugeridos(i):
        if not i.guild.get_channel(cfg_id(gid, "category")): raise ValueError("Defina a categoria das calls no /setup primeiro.")
        for name, price, secs in (("Call VIP 1 dia", 500, 86400), ("Call VIP 7 dias", 2500, 604800), ("Call VIP 30 dias", 8000, 2592000)):
            if not one("SELECT 1 FROM shop WHERE guild_id=? AND name=?", gid, name):
                run("INSERT INTO shop(guild_id,name,price,kind,target_id,duration) VALUES(?,?,?,'call',0,?)", gid, name, price, secs)
        await show(i, itens, "Itens sugeridos criados.")
        await atualizar(i.guild, "shop")
    v.btn("Criar itens sugeridos", sugeridos)
    return embed("Itens da loja", f"{len(found)}/25 itens."), v.nav(menu)

def novo(i):
    v = Panel(True)
    async def sel(i, item):
        kind = item.values[0]
        if kind == "call": await show(i, destino(kind, 0))
        else: await show(i, escolher_cargo(kind))
    v.sel(discord.ui.Select, sel, "Tipo do item", options=[discord.SelectOption(label=t, value=k) for k, t in KINDS.items()])
    return embed("Novo item", "O que a pessoa ganha?"), v.nav(itens)

def escolher_cargo(kind):
    def screen(i):
        v = Panel(True)
        async def sel(i, item):
            role = i.guild.get_role(item.values[0].id)
            if role.is_default() or role.managed or role >= i.guild.me.top_role:
                raise ValueError("Escolha um cargo comum, abaixo do cargo do bot.")
            if any(getattr(role.permissions, p) for p in RISKY) or role.id == cfg_id(i.guild.id, "admin_role"):
                raise ValueError("Cargo de moderação/administração não pode ser vendido.")
            await show(i, destino(kind, role.id))
        v.sel(discord.ui.RoleSelect, sel, "Escolha o cargo")
        return embed("Novo item", KINDS[kind]), v.nav(novo)
    return screen

def destino(kind, target):
    def screen(i):
        v = Panel(True)
        async def fill(i):
            async def submit(i, name, price, duration, stock, mode):
                mode = mode.lower()
                if mode not in ("ativar", "key"): raise ValueError("Entrega: escreva ativar ou key.")
                run("INSERT INTO shop(guild_id,name,price,kind,target_id,duration,stock,mode) VALUES(?,?,?,?,?,?,?,?)",
                    i.guild.id, name, inteiro(price, 1, 999999999, "Preço"), kind, target,
                    None if kind == "perk" else parse_dur(duration),
                    -1 if stock.lower() == "ilimitado" else inteiro(stock, 0, 100000, "Estoque"), mode)
                await log(i.guild, "admin", "Item criado na loja", i.user, name)
                await show(i, itens, "Item criado.")
                await atualizar(i.guild, "shop")
            await ask(i, "Novo item", [("Nome", "", {"max_length": 60}), ("Preço em points", "1000", {}),
                      ("Duração (7d, 1mes, permanente)", "permanente" if kind == "perk" else "7d", {}),
                      ("Estoque (número ou ilimitado)", "ilimitado", {}), ("Entrega: ativar ou key", "ativar", {})], submit, view=v)
        v.btn("Preencher dados", fill, "primary")
        return embed("Novo item", f"{KINDS[kind]}\nFalta nome, preço e estoque."), v.nav(novo)
    return screen

def editar(iid):
    def screen(i):
        it, v = item_of(i.guild.id, iid), Panel(True)
        if not it: return embed("Item", "Não existe mais.", "erro"), v.nav(itens)
        here = editar(iid)
        async def edit(i):
            async def submit(i, name, price, stock, limit, descr):
                run("UPDATE shop SET name=?, price=?, stock=?, per_user=?, descr=? WHERE id=?", name,
                    inteiro(price, 1, 999999999, "Preço"), -1 if stock.lower() == "ilimitado" else inteiro(stock, 0, 100000, "Estoque"),
                    inteiro(limit, 0, 1000, "Limite"), descr, iid)
                await show(i, here, "Salvo.")
                await atualizar(i.guild, "shop")
            await ask(i, "Editar item", [("Nome", it["name"], {"max_length": 60}), ("Preço", it["price"], {}),
                      ("Estoque (número ou ilimitado)", "ilimitado" if it["stock"] < 0 else it["stock"], {}),
                      ("Limite por pessoa (0 = sem limite)", it["per_user"], {}),
                      ("Descrição", it["descr"], {"required": False, "max_length": 100})], submit, view=v)
        async def toggle(i):
            run("UPDATE shop SET active=1-active WHERE id=?", iid)
            await show(i, here, "Visibilidade alterada.")
            await atualizar(i.guild, "shop")
        async def delete(i):
            async def yes(i):
                run("DELETE FROM shop WHERE id=?", iid)
                await log(i.guild, "admin", "Item excluído da loja", i.user, it["name"])
                await show(i, itens, "Item excluído.")
                await atualizar(i.guild, "shop")
            await show(i, confirm(f"Excluir **{it['name']}** da loja?", yes, here))
        v.btn("Editar", edit, "primary")
        v.btn("Ocultar" if it["active"] else "Mostrar", toggle)
        v.btn("Excluir", delete, "danger")
        e = embed(it["name"], it["descr"], "config")
        campo(e, "Tipo", KINDS[it["kind"]])
        campo(e, "Preço", fp(it["price"]))
        campo(e, "Duração", dur(it["duration"]))
        campo(e, "Estoque", "ilimitado" if it["stock"] < 0 else it["stock"])
        campo(e, "Limite por pessoa", it["per_user"] or "sem limite")
        return e, v.nav(itens)
    return screen

def pessoas(i):
    v = Panel(True)
    async def sel(i, item): await show(i, ajustar([u.id for u in item.values if not u.bot]))
    v.sel(discord.ui.UserSelect, sel, "Escolha até 25 usuários", max_values=25)
    v.btn("Todos que têm pontos", go(ajustar(None)), "primary")
    return embed("Pontos dos usuários", "Selecione quem vai receber a alteração."), v.nav(menu)

def ajustar(uids):
    def screen(i):
        gid = i.guild.id
        ids = lambda: uids if uids is not None else [r["user_id"] for r in rows("SELECT user_id FROM points WHERE guild_id=?", gid)]
        v = Panel(True)
        def action(label, mode):
            async def cb(i):
                async def submit(i, text):
                    n = inteiro(text, 0, 999999999, "Pontos")
                    async def yes(i):
                        for u in ids():
                            if mode == 0:
                                credit(gid, u)
                                run("UPDATE points SET balance=? WHERE guild_id=? AND user_id=?", n, gid, u)
                            else: credit(gid, u, mode * n)
                        await log(i.guild, "admin", f"Pontos: {label}", i.user, f"Valor: {n}\nUsuários: {len(ids())}")
                        await show(i, screen, "Pontos atualizados.")
                        await atualizar(i.guild, "rank")
                    await show(i, confirm(f"{label} {fp(n)} para {len(ids())} usuário(s)?", yes, screen))
                await ask(i, label, [("Quantos pontos?", "", {})], submit, view=v)
            return cb
        v.btn("Adicionar", action("Adicionar", 1), "success")
        v.btn("Remover", action("Remover", -1), "danger")
        v.btn("Definir", action("Definir", 0))
        found = ids()
        text = "\n".join(f"<@{u}> — {fp(wallet(gid, u)[0])}" for u in found[:20]) or "_Ninguém._"
        return embed("Ajustar pontos", f"{text}\n\n**{len(found)}** selecionado(s)."), v.nav(pessoas)
    return screen

def compras(i):
    gid = i.guild.id
    fetch = lambda: rows("SELECT * FROM orders WHERE guild_id=? ORDER BY id DESC LIMIT 200", gid)
    fmt = lambda o: (o["name"], f"<@{o['user_id']}> • {fp(o['price'])} • {data(o['at'])} • {o['status']}")
    return paged("Compras", fetch, fmt, menu)(i)
