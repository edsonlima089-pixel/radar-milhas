# Radar Milhas
Confere os sites a cada 15 minutos, aproximadamente, e envia as notícias novas ao WhatsApp, cada uma com um resumo curto do próprio site.

Notícia repetida (no mesmo site ou em sites diferentes, nos últimos 5 dias) não é enviada de novo.

As principais (pontos, milhas, cartões, hotéis e ofertas) vão uma por mensagem, até 23 por dia. As demais vão juntas, a cada 3 horas. O motivo é o limite do plano grátis da Whapi: 1.000 pedidos por mês.

1. Em panel.whapi.cloud, crie a conta grátis e um canal **Sandbox**. Leia o QR Code com o seu WhatsApp (o mesmo número envia e recebe).
2. Neste repositório, em Settings > Secrets and variables > Actions, crie:
   - `WHAPI_TOKEN`: o token do canal
   - `WHATSAPP_DESTINO`: seu número com 55 e DDD, só dígitos
3. Em Actions > Radar Milhas, clique em **Run workflow**.

Alternativas: GREEN-API (`GREEN_URL`, `GREEN_ID`, `GREEN_TOKEN`) e Telegram (`TELEGRAM_TOKEN`, `TELEGRAM_CHAT`).

Nunca escreva as chaves nos arquivos: o repositório é público.
Sem as chaves, o robô fica em espera: confere os sites e não envia nada.
Para incluir ou tirar sites, edite `sites.json`.
