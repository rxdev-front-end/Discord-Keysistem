"""Banco, configurações, formatação e validação."""
import logging, os, re, secrets, sqlite3, time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from zoneinfo import ZoneInfo
import discord

HERE = os.path.dirname(os.path.abspath(__file__))
TZ = ZoneInfo("America/Sao_Paulo")
log_file = logging.getLogger("sejavip")
log_file.setLevel(logging.INFO)
for h in (RotatingFileHandler(os.path.join(HERE, "sejavip.log"), maxBytes=2_000_000, backupCount=3, encoding="utf-8"), logging.StreamHandler()):
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log_file.addHandler(h)

db = sqlite3.connect(os.getenv("DB_PATH") or os.path.join(HERE, "sejavip.db"), isolation_level=None)
db.row_factory = sqlite3.Row
db.executescript("""
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS config(guild_id INT, k TEXT, v TEXT, PRIMARY KEY(guild_id,k));
CREATE TABLE IF NOT EXISTS keys(id INTEGER PRIMARY KEY, guild_id INT, code TEXT UNIQUE, type TEXT, target_id INT,
  duration INT, expires_at INT, max_uses INT, uses INT DEFAULT 0, note TEXT, created_by INT, created_at INT,
  revoked INT DEFAULT 0, revoked_at INT, expired_logged INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS benefits(id INTEGER PRIMARY KEY, guild_id INT, user_id INT, code TEXT, type TEXT,
  role_id INT, voice_id INT, text_id INT, category_id INT, started_at INT, expires_at INT, ended_at INT,
  status TEXT DEFAULT 'ativo', locked INT DEFAULT 1, pending INT DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS um_vip_ativo ON benefits(guild_id,user_id) WHERE status='ativo';
CREATE TABLE IF NOT EXISTS used(guild_id INT, code TEXT, user_id INT, at INT, type TEXT, PRIMARY KEY(guild_id,code,user_id));
CREATE TABLE IF NOT EXISTS batches(id INTEGER PRIMARY KEY, guild_id INT, owner_id INT, creator_id INT, codes TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, guild_id INT, actor INT, action TEXT, detail TEXT, at INT);
""")

if "warned" not in [c[1] for c in db.execute("PRAGMA table_info(benefits)")]:
    db.execute("ALTER TABLE benefits ADD COLUMN warned INT DEFAULT 0")

if db.execute("PRAGMA user_version").fetchone()[0] < 1:
    db.execute("DELETE FROM config WHERE k='key_format'")
    db.execute("PRAGMA user_version=1")

def run(sql, *a): return db.execute(sql, a)
def one(sql, *a): return db.execute(sql, a).fetchone()
def rows(sql, *a): return db.execute(sql, a).fetchall()
def now(): return int(time.time())

DEFAULTS = {
    "embed_title": "Seja VIP", "embed_desc": "Tem uma key? Clique no botão abaixo e ative seu VIP.",
    "embed_color": "#F1C40F", "embed_image": "", "embed_thumb": "",
    "btn_text": "Resgatar Key", "btn_emoji": "auto",
    "consult_title": "Central VIP", "consult_desc": "Veja o seu VIP ou consulte o de outro membro.",
    "consult_color": "#5865F2", "consult_channel": "", "consult_message": "",
    "msg_aviso": "{usuario}, seu VIP ({tipo}) em **{servidor}** acaba em **{restante}**.\nExpira em {expira}.",
    "dm_aviso": "1", "warn_before": "24h, 1h",
    "msg_sucesso": "{mencao}, seu VIP foi ativado.\n\n**Recompensa**\n{tipo} {cargo}{canal}\n\n**Duração**\n{duracao}\n\n**Expira em**\n{expira}",
    "msg_invalida": "Key inválida, {usuario}.", "msg_expirada": "Essa key expirou.",
    "msg_revogada": "Essa key foi revogada.", "msg_esgotada": "Essa key já foi usada o número máximo de vezes.", "msg_resgatada": "Você já resgatou essa key.",
    "msg_javip": "{usuario}, você já tem um VIP ativo.",
    "msg_expiracao": "{usuario}, seu VIP ({tipo}) em **{servidor}** expirou.",
    "msg_revogacao": "{usuario}, seu VIP ({tipo}) em **{servidor}** foi revogado.",
    "redeem_channel": "", "redeem_message": "", "log_channel": "", "log_backup": "", "admin_role": "",
    "category": "", "call_duration": str(30 * 86400), "call_prefix": "vip・",
    "key_format": "FA1TH-XXXXXXXXX", "cooldown": "10",
    "dm_resgate": "1", "dm_expira": "1", "dm_revoga": "1", "logs": "1", "created_total": "0",
}

def cfg(gid, k):
    r = one("SELECT v FROM config WHERE guild_id=? AND k=?", gid, k)
    return r["v"] if r else DEFAULTS[k]

def setcfg(gid, k, v): run("INSERT OR REPLACE INTO config VALUES(?,?,?)", gid, k, str(v))
def cfg_id(gid, k): return int(cfg(gid, k) or 0)

# ---------- formatação ----------
COR = {"admin": 0x5865F2, "vip": 0xF1C40F, "config": 0x95A5A6, "erro": 0xE74C3C, "ok": 0x2ECC71, "aviso": 0xFEE75C}

def data(ts): return datetime.fromtimestamp(ts, TZ).strftime("%d/%m/%Y às %H:%M") if ts else "nunca"

def embed(title, desc="", cor="admin"):
    e = discord.Embed(title=title[:256], description=desc[:4096], color=COR[cor] if isinstance(cor, str) else cor)
    e.set_footer(text=f"Seja VIP • {data(now())}")
    return e

def campo(e, nome, valor, inline=False):
    """Um bloco por informação, com respiro entre eles."""
    texto = str("—" if valor in (None, "") else valor)
    e.add_field(name=nome[:256], value=texto[:1024], inline=inline)
    return e

def dur(s):
    if s is None: return "permanente"
    s = max(0, int(s))
    if s < 60: return "menos de 1 minuto"
    parts = []
    for size, a, b in ((86400, "dia", "dias"), (3600, "hora", "horas"), (60, "minuto", "minutos")):
        n, s = divmod(s, size)
        if n: parts.append(f"{n} {a if n == 1 else b}")
    return " e ".join(parts[:2])

UNITS = {"min": 60, "h": 3600, "hora": 3600, "horas": 3600, "d": 86400, "dia": 86400, "dias": 86400,
         "sem": 604800, "semana": 604800, "semanas": 604800, "mes": 2592000, "mês": 2592000, "meses": 2592000}

def parse_dur(txt, permanent=("permanente", "nunca")):
    """Retorna segundos ou None (permanente). Levanta ValueError."""
    t = txt.strip().lower()
    if t in permanent: return None
    total, pos = 0, 0
    for m in re.finditer(r"\s*(\d+)\s*([a-zê]+)\s*(?:e\s+|,\s*)?", t):
        if m.start() != pos or m[2] not in UNITS: break
        total += int(m[1]) * UNITS[m[2]]; pos = m.end()
    if pos != len(t) or not 0 < total <= 315_360_000:
        raise ValueError("Duração inválida. Exemplos: 30min, 12h, 7d, 2 semanas, 1 mes, permanente.")
    return total

def inteiro(txt, lo, hi, nome):
    txt = str(txt).strip()
    if not re.fullmatch(r"[0-9]{1,9}", txt) or not lo <= int(txt) <= hi:
        raise ValueError(f"{nome}: digite um número entre {lo} e {hi}.")
    return int(txt)

def clean_code(txt):
    """Aceita a key colada com crases, espaços, aspas, travessões ou várias linhas."""
    txt = re.sub(r"[\u2010-\u2015\u2212]", "-", txt.upper())
    for line in txt.splitlines():
        code = re.sub(r"[^A-Z0-9_\-]", "", line)
        if code: return code
    return ""

def mask(code):
    return "".join("*" if 3 <= i < len(code) - 4 and c.isalnum() else c for i, c in enumerate(code))

def new_code(fmt):
    alpha = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alpha) if c == "X" else c for c in fmt)

def valid_format(f):
    f = f.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_\-]{8,40}", f) or f.count("X") < 8:
        raise ValueError("Formato: 8 a 40 caracteres (letras, números, - _), com pelo menos 8 'X'.")
    return f

def sanitize(name):
    return re.sub(r"[@#:`\\/\x00-\x1f]", "", name).strip()[:90] or "vip"

def key_status(k):
    if k["revoked"]: return "revogada"
    if k["max_uses"] and k["uses"] >= k["max_uses"]: return "esgotada"
    if k["expires_at"] and k["expires_at"] <= now(): return "expirada"
    return "ativa"

def barra(b):
    if not b["expires_at"]: return "▰▰▰▰▰▰▰▰▰▰ permanente"
    total = max(1, b["expires_at"] - b["started_at"])
    p = min(1, max(0, (b["expires_at"] - now()) / total))
    return "▰" * round(p * 10) + "▱" * (10 - round(p * 10)) + f" {p:.0%} restante"

def resta(b): return dur(b["expires_at"] - now()) if b["expires_at"] else "permanente"
def tipo(t): return "Cargo VIP" if t == "cargo" else "Call Privada"

_cool = {}
def cooldown(key, secs):
    """0 se liberado; senão segundos restantes."""
    left = _cool.get(key, 0) - time.monotonic()
    if left > 0: return int(left) + 1
    _cool[key] = time.monotonic() + secs
    return 0
