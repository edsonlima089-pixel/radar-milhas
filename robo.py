"""Radar Milhas: lê os feeds dos sites e envia as notícias novas ao WhatsApp e/ou Telegram."""
import html, json, os, re, sys, time, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

PASTA = Path(__file__).parent
SITES = json.loads((PASTA / "sites.json").read_text("utf-8"))
ARQ = Path(os.environ.get("ARQ_ESTADO", PASTA / "enviadas.json"))
MAX_IDADE = timedelta(days=3)
LIMITE = 3000
# O plano grátis da Whapi aceita 1.000 pedidos por mês: no máximo um envio por hora.
INTERVALO_WHAPI = timedelta(minutes=50)
AVISO_FALHAS = 24  # rodadas seguidas sem conseguir ler um site
TEMAS = [
    ("🏨", r"hot[eé]is|hotel|resort|airbnb|booking|accor|marriott|hilton|hyatt|\bihg\b|hospedagem"),
    ("🎯", r"livelo|esfera|smiles|latam pass|azul fidelidade|\bmilhas?\b|\bpontos?\b|transfer[eê]ncia|b[oô]nus|clube|avios|\btap miles"),
    ("💳", r"cart[aãoõ]+e?s?\b|anuidade|visa|mastercard|\belo\b|amex|sala[s]? vip|lounge|cashback"),
    ("✈️", r"passage[nm]s?|voos?|a[eé]rea|aeroporto|avi[aãoõ]+|companhia"),
]

def env(n): return os.environ.get(n, "").strip()

def pedir(url, dados=None, chave=None):
    h = {"User-Agent": "Mozilla/5.0 (compatible; RadarMilhas/1.0; leitor RSS pessoal)"}
    if chave: h["Authorization"] = "Bearer " + chave
    if dados is not None:
        dados = json.dumps(dados).encode(); h["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, dados, h), timeout=40) as r:
        return r.read()

def ler_feed(url):
    itens = []
    for i in ET.fromstring(pedir(url).strip()).iter("item"):
        titulo = " ".join(html.unescape(i.findtext("title") or "").split())
        link = (i.findtext("link") or "").strip().split("?utm_")[0]
        try:
            data = parsedate_to_datetime(i.findtext("pubDate"))
            if data.tzinfo is None: data = data.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            data = datetime.now(timezone.utc)
        if titulo and link: itens.append({"titulo": titulo, "link": link, "data": data})
    if not itens: raise ValueError("feed sem notícias")
    return itens

def emoji(t):
    return next((e for e, r in TEMAS if re.search(r, t, re.I)), "📰")

def canais():
    c = []
    if env("WHAPI_TOKEN") and env("WHATSAPP_DESTINO"):
        c.append(("WhatsApp (Whapi)", whapi))
    elif env("GREEN_ID") and env("GREEN_TOKEN") and env("WHATSAPP_DESTINO"):
        c.append(("WhatsApp", whatsapp))
    if env("TELEGRAM_TOKEN") and env("TELEGRAM_CHAT"):
        c.append(("Telegram", telegram))
    return c

def whapi(txt):
    d = env("WHATSAPP_DESTINO")
    if "@" not in d: d = re.sub(r"\D", "", d)
    r = json.loads(pedir((env("WHAPI_URL") or "https://gate.whapi.cloud") + "/messages/text",
                         {"to": d, "body": txt, "no_link_preview": True}, env("WHAPI_TOKEN")))
    if r.get("sent") is False or r.get("error"): raise RuntimeError("Whapi não confirmou o envio")

def whatsapp(txt):
    d = env("WHATSAPP_DESTINO")
    if "@" not in d: d = re.sub(r"\D", "", d) + "@c.us"
    base = (env("GREEN_URL") or "https://api.green-api.com").rstrip("/")
    r = json.loads(pedir(f"{base}/waInstance{env('GREEN_ID')}/sendMessage/{env('GREEN_TOKEN')}",
                         {"chatId": d, "message": txt, "linkPreview": False}))
    if not r.get("idMessage"): raise RuntimeError("GREEN-API não confirmou o envio")

def telegram(txt):
    pedir(f"https://api.telegram.org/bot{env('TELEGRAM_TOKEN')}/sendMessage",
          {"chat_id": env("TELEGRAM_CHAT"), "text": txt.replace("*", ""), "disable_web_page_preview": True})

def enviar(txt):
    """True se ao menos um canal recebeu."""
    ok = False
    for nome, f in canais():
        try: f(txt); ok = True; print("Enviado por", nome)
        except Exception as e: print(f"::warning::Falha no {nome}: {type(e).__name__} {getattr(e, 'code', '')}")
    return ok

def blocos(itens, cab):
    txt, grupo = cab, []
    for i in itens:
        l = f"\n\n{emoji(i['titulo'])} *{i['titulo'].replace('*', '')}*\n{i['site']}\n{i['link']}"
        if grupo and len(txt) + len(l) > LIMITE:
            yield txt, grupo
            txt, grupo = cab, []
        txt += l; grupo.append(i)
    if grupo: yield txt, grupo

def main():
    if not canais():
        # Em espera: sem chaves, só confere se os sites abrem. Não envia nem grava nada.
        print("::notice::Em espera: faltam as chaves do WhatsApp ou do Telegram em Settings > Secrets.")
        for s in SITES:
            try: print("OK", s["nome"], len(ler_feed(s["feed"])), "itens")
            except Exception as e: print(f"::warning::{s['nome']}: {type(e).__name__} {getattr(e, 'code', '')}")
        return
    est = json.loads(ARQ.read_text("utf-8")) if ARQ.exists() else {"vistas": {}, "falhas": {}}
    vistas, falhas = est["vistas"], est["falhas"]
    primeira, agora = not vistas, datetime.now(timezone.utc)
    novas, achados = [], set()
    for s in SITES:
        nome = s["nome"]
        try: itens = ler_feed(s["feed"])
        except Exception as e:
            falhas[nome] = falhas.get(nome, 0) + 1
            print(f"::warning::{nome}: {type(e).__name__} {getattr(e, 'code', '')} ({falhas[nome]}x)")
            if falhas[nome] == AVISO_FALHAS:
                enviar(f"⚠️ Radar Milhas: não estou conseguindo ler o site {nome}. Os outros seguem normais.")
            continue
        falhas.pop(nome, None)
        inedito = nome not in est.setdefault("sites", [])
        if inedito: est["sites"].append(nome)
        print(nome, len(itens), "itens")
        itens.sort(key=lambda i: i["data"], reverse=True)
        for n, i in enumerate(itens):
            if i["link"] in vistas or i["link"] in achados: continue
            # Site lido pela primeira vez: manda só a notícia mais recente, sem despejar o histórico.
            if (inedito and n > 0) or agora - i["data"] > MAX_IDADE:
                vistas[i["link"]] = agora.isoformat(); continue
            achados.add(i["link"]); novas.append({**i, "site": nome})
    novas.sort(key=lambda i: i["data"])
    cab = "✅ *Radar Milhas ligado!* As últimas de cada site:" if primeira else "🧳 *Radar Milhas*"
    erro = False
    ultimo = est.get("ultimo_envio")
    if novas and env("WHAPI_TOKEN") and ultimo and agora - datetime.fromisoformat(ultimo) < INTERVALO_WHAPI:
        print(len(novas), "novas guardadas para o próximo envio")
        novas = []
    for txt, grupo in blocos(novas, cab):
        if not enviar(txt): erro = True; break
        est["ultimo_envio"] = agora.isoformat()
        for i in grupo: vistas[i["link"]] = agora.isoformat()
        time.sleep(float(env("PAUSA") or 3))
    corte = (agora - timedelta(days=60)).isoformat()
    est["vistas"] = {k: v for k, v in vistas.items() if v > corte}
    # Se a primeira mensagem falhou, não grava: a próxima rodada recomeça do zero.
    if not (primeira and erro):
        ARQ.write_text(json.dumps(est, ensure_ascii=False, indent=0), "utf-8")
    print(len(novas), "novas")
    if erro: sys.exit("Nenhum canal aceitou a mensagem; tento de novo na próxima rodada.")

if __name__ == "__main__": main()
