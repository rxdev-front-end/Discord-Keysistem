"""Mostra keys na própria mensagem, com botões de copiar."""
import discord
from base import *
from icons import ico
from discord import ui
from layout import card
from ui import is_admin, reply

def chunks(codes, size):
    part, n = [], 0
    for c in codes:
        if part and n + len(c) + 1 > size:
            yield part
            part, n = [], 0
        part.append(c); n += len(c) + 1
    if part: yield part

class CopyButton(discord.ui.DynamicItem[discord.ui.Button], template=r"sv:copy:(?P<batch>[0-9]+):(?P<n>[0-9]+)(?::(?P<code>[A-Z0-9_\-]+))?"):
    def __init__(self, batch, n=0, total=1, code=None):
        label = f"Copiar {n}" if n else ("Copiar todas" if total > 1 else "Copiar key")
        super().__init__(discord.ui.Button(label=label, custom_id=f"sv:copy:{batch}:{n}" + (f":{code}" if code else ""), emoji=ico("copy"),
                         style=discord.ButtonStyle.secondary if n else discord.ButtonStyle.primary))
        self.batch, self.n, self.code = batch, n, code

    @classmethod
    async def from_custom_id(cls, i, item, match):
        return cls(int(match["batch"]), int(match["n"]), code=match["code"])

    async def callback(self, i):
        # a key vai no próprio botão: sempre a mesma, sem depender do banco
        if self.code:
            return await i.response.send_message(self.code, ephemeral=True)
        if self.batch < 10**12:  # botão antigo: o número pode apontar para outra key
            return await reply(i, "Botão antigo. Copie pelo /painel-admin → Keys → Listar.", "erro")
        b = one("SELECT * FROM batches WHERE id=?", self.batch)
        if not b or (i.user.id not in (b["owner_id"], b["creator_id"]) and not (i.guild and i.guild.id == b["guild_id"] and is_admin(i))):
            return await reply(i, "Você não pode copiar essas keys.", "erro")
        codes = b["codes"].split("\n")
        if self.n: codes = codes[self.n - 1:self.n]
        # texto puro: no celular é só segurar e copiar
        for k, part in enumerate(chunks(codes, 1900)):
            send = i.followup.send if k else i.response.send_message
            await send("\n".join(part), ephemeral=True)

def messages(gid, owner, creator, codes, title, info):
    """Lista de kwargs para send(); cada item é uma mensagem."""
    batch = 10**12 + secrets.randbits(60)  # aleatório: nunca repete se o banco for recriado
    run("INSERT INTO batches(id,guild_id,owner_id,creator_id,codes) VALUES(?,?,?,?,?)", batch, gid, owner, creator, "\n".join(codes))
    out, parts = [], list(chunks(codes, 2600))
    for k, part in enumerate(parts):
        if len(codes) <= 5: text = "\n".join(f"```\n{c}\n```" for c in part)
        else: text = "```\n" + "\n".join(part) + "\n```"
        e = embed(title, text, "ok")
        if not k:
            for name, value in info: campo(e, name, value)
        rows_ = []
        if k == len(parts) - 1:
            rows_.append(ui.ActionRow(CopyButton(batch, 0, len(codes), codes[0] if len(codes) == 1 else None)))
            if 1 < len(codes) <= 5:
                singles = [CopyButton(batch, n, code=codes[n - 1]) for n in range(1, len(codes) + 1)]
                rows_ += [ui.ActionRow(*singles[n:n + 3]) for n in range(0, len(singles), 3)]
        out.append({"view": card(e, *rows_)})
    return out
