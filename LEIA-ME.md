# Radar Milhas
Confere os sites a cada 15 minutos, aproximadamente, e envia as notícias novas ao WhatsApp.

1. Crie um repositório **público** no GitHub chamado `radar-milhas` e envie estes arquivos, inclusive a pasta `.github`.
2. Em console.green-api.com, crie uma instância **Developer** (grátis) e leia o QR Code com o seu WhatsApp (o mesmo número envia e recebe).
3. No repositório, em Settings > Secrets and variables > Actions, crie:
   - `GREEN_URL`: o apiUrl que aparece na instância
   - `GREEN_ID`: o idInstance
   - `GREEN_TOKEN`: o apiTokenInstance
   - `WHATSAPP_DESTINO`: seu número com 55 e DDD, só dígitos
   - opcional, para receber no Telegram: `TELEGRAM_TOKEN` e `TELEGRAM_CHAT`
4. Em Actions > Radar Milhas, clique em **Run workflow**. A primeira mensagem chega em seguida.

Nunca escreva as chaves nos arquivos: o repositório é público.
Para incluir ou tirar sites, edite `sites.json`.
Se o número que envia for o mesmo que recebe, a mensagem chega na conversa com você mesmo, mas o celular não toca.
Sem as chaves, o robô fica em espera: confere os sites e não envia nada.
