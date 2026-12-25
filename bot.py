import asyncio, os
import discord
from aiohttp import web
from discord import app_commands
from discord.ext import tasks
from dotenv import load_dotenv
load_dotenv()
from base import *
from core import *
from ui import is_admin, open_panel, reply, oops, is_alive
import admin, setup_panel, vip, keyview, icons, points

intents = discord.Intents.default()
intents.members = True

class SejaVIP(discord.Client):
    def __init__(self):
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.tree = app_commands.CommandTree(self)
        self.reconciled = False
        self.health_runner = None

    async def start_health_server(self):
        async def health(request):
            return web.Response(text="OK")
        app = web.Application()
        app.router.add_get("/", health)
        app.router.add_get("/health", health)
        port = int(os.environ.get("PORT", 8080))
        self.health_runner = web.AppRunner(app, access_log=None)
        await self.health_runner.setup()
        await web.TCPSite(self.health_runner, "0.0.0.0", port).start()
        log_file.info("Health check server ouvindo em 0.0.0.0:%s", port)

    async def close(self):
        if self.health_runner:
            await self.health_runner.cleanup()
        await super().close()

    async def setup_hook(self):
        await self.start_health_server()  # antes do resto, para o Render achar a porta logo
        await icons.load(self)
        self.add_dynamic_items(keyview.CopyButton)
        self.add_view(vip.PublicView())
        self.add_view(vip.ConsultView())
        self.add_view(vip.CallButton())
        self.add_view(points.RankView())
        self.add_view(points.ShopView())
        gid = (os.getenv("GUILD_ID") or "").strip()
        if gid:
            try:
                g = discord.Object(int(gid))
                self.tree.copy_global_to(guild=g)
                await self.tree.sync(guild=g)
            except (ValueError, discord.Forbidden):
                log_file.error("GUILD_ID %s inválido ou bot sem acesso. Usando comandos globais.", gid)
                await self.tree.sync()
        else:
            await self.tree.sync()
        self.expiry.start()
        self.voice_points.start()
        self.ranking.start()

    async def on_ready(self):
        log_file.info("conectado como %s", self.user)
        if not self.reconciled:
            self.reconciled = True
            await reconciliar(self)
            for g in self.guilds:  # atualiza o visual das mensagens já publicadas
                for kind in ("redeem", "consult"):
                    if cfg(g.id, f"{kind}_message"):
                        try: await vip.publish(g, kind)
                        except Exception: log_file.exception("falha ao atualizar mensagem pública")

    @tasks.loop(seconds=30)
    async def expiry(self):
        try:
            await tick(self)
            await avisar(self)
        except Exception: log_file.exception("erro no loop de expiração")

    @expiry.before_loop
    async def before(self): await self.wait_until_ready()

    @tasks.loop(seconds=60)
    async def voice_points(self):
        try: points.acumular(self)
        except Exception: log_file.exception("erro ao somar pontos")

    @tasks.loop(minutes=5)
    async def ranking(self):
        for g in self.guilds:
            try: await points.atualizar(g)
            except Exception: log_file.exception("erro ao atualizar ranking")

    @voice_points.before_loop
    async def before_points(self): await self.wait_until_ready()

    @ranking.before_loop
    async def before_ranking(self): await self.wait_until_ready()

    async def on_interaction(self, i):
        # painel de antes de um reinício: ninguém responde, então avisamos
        if i.type == discord.InteractionType.component and str(i.data.get("custom_id", "")).startswith("tmp:") and not is_alive(i.data["custom_id"]):
            await asyncio.sleep(2)
            if not i.response.is_done():
                try: await reply(i, "Esse painel expirou. Abra-o novamente.")
                except discord.HTTPException: pass

    async def on_raw_member_remove(self, payload):
        g = self.get_guild(payload.guild_id)
        b = g and active(g.id, payload.user.id)
        if b: await encerrar(g, b["id"], "saiu", motivo="Saiu do servidor")

    async def on_guild_role_delete(self, role):
        for b in rows("SELECT id FROM benefits WHERE guild_id=? AND role_id=? AND status='ativo'", role.guild.id, role.id):
            await encerrar(role.guild, b["id"], "invalido", motivo=f"Cargo **{role.name}** foi apagado. Verifique as keys.")

    async def on_guild_channel_delete(self, ch):
        g = ch.guild
        found = rows("SELECT id, category_id FROM benefits WHERE guild_id=? AND status='ativo' AND (voice_id=? OR category_id=?)", g.id, ch.id, ch.id)
        for b in found:
            why = "Categoria de calls apagada." if b["category_id"] == ch.id else "Canal da call apagado manualmente."
            await encerrar(g, b["id"], "excluido", motivo=why)

client = SejaVIP()

def command(name, description, screen):
    @client.tree.command(name=name, description=description)
    @app_commands.guild_only()
    async def cmd(i: discord.Interaction):
        if not is_admin(i): return await reply(i, "Apenas administradores.", "erro")
        await open_panel(i, screen)

command("painel-admin", "Painel administrativo", admin.home)
command("setup", "Configurar o bot", setup_panel.home)

def publisher(name, description, kind):
    @client.tree.command(name=name, description=description)
    @app_commands.guild_only()
    @app_commands.describe(canal="Onde publicar (vazio = canal atual)")
    async def cmd(i: discord.Interaction, canal: discord.TextChannel = None):
        if not is_admin(i): return await reply(i, "Apenas administradores.", "erro")
        ch = canal or i.channel
        if not isinstance(ch, discord.TextChannel): raise ValueError("Use um canal de texto.")
        await i.response.defer(ephemeral=True)
        setcfg(i.guild.id, f"{kind}_channel", ch.id)
        try: result = await vip.publish(i.guild, kind, recreate=True)
        except discord.Forbidden: result = "Sem permissão para escrever nesse canal."
        await log(i.guild, "config", f"Comando /{name}", i.user, ch.mention)
        await reply(i, result, "ok")

publisher("enviar-resgate", "Publica a mensagem de resgate", "redeem")
publisher("enviar-consulta", "Publica a central de consulta VIP", "consult")

@client.tree.command(name="painel-vip", description="Configure sua call ou veja seu VIP")
@app_commands.guild_only()
async def painel_vip(i: discord.Interaction):
    await vip.open_vip(i)

@client.tree.command(name="pontos", description="Veja seus Fa1th Points")
@app_commands.guild_only()
async def pontos(i: discord.Interaction):
    await i.response.send_message(view=points.saldo_card(i.guild.id, i.user.id), ephemeral=True)

@client.tree.error
async def tree_error(i, err): await oops(i, getattr(err, "original", err))

if __name__ == "__main__":
    token = os.getenv("DISCORD_TOKEN")
    if not token: raise SystemExit("Defina DISCORD_TOKEN no arquivo .env")
    client.run(token, log_handler=None)
