# Seja VIP

## Instalação (Python 3.10+)
1. https://discord.com/developers/applications → New Application → aba **Bot** → copie o token.
2. Na mesma aba, ative **Server Members Intent**.
3. OAuth2 → URL Generator → escopos `bot` e `applications.commands`. Permissões: Manage Roles,
   Manage Channels, View Channels, Send Messages, Embed Links, Attach Files, Read Message History,
   Connect, Speak, Move Members. Abra a URL e convide o bot.
4. Na pasta do bot:

       python -m venv .venv
       .venv\Scripts\activate          (Linux/Mac: source .venv/bin/activate)
       pip install -r requirements.txt

5. Copie `.env.example` para `.env`, cole o token e rode `python bot.py`.

## Configuração
1. Arraste o cargo do bot **acima** dos cargos VIP.
2. `/setup` → Canais e Cargos: canal de logs (privado), cargo admin, categoria das calls e canal de
   resgate (a mensagem com o botão é criada ao escolher).
3. Personalize embed, botão e mensagens.
4. `/painel-admin` → Gerenciar Keys → Criar Key.

## Fa1th Points
- /painel-admin → Fa1th Points → Canais (ranking e loja) e Itens da loja.
- Padrão: 100 FP por hora, VIPs +50%. Surdos e canal AFK não contam.
- `/pontos` mostra o saldo.

## Bom saber
- Keys no formato `FA1TH-XXXXXXXXX` (mude em /setup → Avançado).
- Todos veem as calls VIP, mas só entra quem tem permissão.
- Revogar ou excluir uma key tira o VIP na hora.
- Ações em massa: /painel-admin → Usuários VIP.
- Comandos: `/painel-admin`, `/setup`, `/painel-vip`, `/enviar-resgate`, `/enviar-consulta`.
- Os ícones da pasta `icons` sobem sozinhos como emojis do aplicativo na primeira execução.
- Atualizando: substitua os arquivos, mantenha `.env` e `sejavip.db`, rode `pip install -U -r requirements.txt` e use `/enviar-resgate` de novo.
- Durações: `30min`, `12h`, `7d`, `2sem`, `1mes` (30 dias), `permanente`.
- Expiração é checada a cada 30 s. Tudo fica em `sejavip.db` (faça backup); erros em `sejavip.log`.
- 24/7 exige uma máquina ligada (uma VPS, por exemplo) com reinício automático (systemd, pm2 ou Docker).
- Quem deleta a própria call encerra o benefício. Renomear: 1 vez a cada 5 min (limite do Discord).
- Usuários com permissão de administrador no Discord sempre entram em qualquer call.
- Nunca publique o `.env`.
