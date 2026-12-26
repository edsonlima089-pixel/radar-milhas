"""Radar Milhas: lê os feeds dos sites e envia as notícias novas ao WhatsApp e/ou Telegram."""
import html, json, os, re, sys, time, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

PASTA = Path(__file__).parent
SITES = json.loads((PASTA / "sites.json").read_text("utf-8"))
ARQ = Path(os.environ.get("ARQ_ESTADO", PASTA / "enviadas.json"))
MAX_IDADE = timedelta(days=3)
LIMITE = 3000
PALAVRAS = 60          # tamanho máximo do resumo
PALAVRAS_GRUPO = 25    # resumo dentro da mensagem agrupada
# Plano grátis da Whapi: 1.000 pedidos por mês. Aqui, até 31 por dia:
MAX_SEPARADAS = 23     # notícias principais, uma por mensagem
MAX_DIA = 31           # total do dia, contando as agrupadas
INTERVALO_GRUPO = timedelta(hours=3)
BRASILIA = timezone(timedelta(hours=-3))
OFERTA = r"promo[cç]|oferta|desconto|a partir de|r\$|cupom|passagens"
AVISO_FALHAS = 24  # rodadas seguidas sem conseguir ler um site
TEMAS = [
    ("🏨", r"hot[eé]is|hotel|resort|airbnb|booking|accor|marriott|hilton|hyatt|\bihg\b|hospedagem"),
    ("🎯", r"livelo|esfera|smiles|latam pass|azul fidelidade|\bmilhas?\b|\bpontos?\b|transfer[eê]ncia|b[oô]nus|clube|avios|\btap miles"),
    ("💳", r"cart[aãoõ]+e?s?\b|anuidade|visa|mastercard|\belo\b|amex|sala[s]? vip|lounge|cashback"),
    ("✈️", r"passage[nm]s?|voos?|a[eé]rea|aeroporto|avi[aãoõ]+|companhia"),
]

# Notícia repetida: compara com o que foi enviado nos últimos dias, em todos os sites.
DIAS_REPETIDA = 5
COMUNS = set("""a o e as os um uma de do da dos das em no na nos nas por para com sem sob ate que se ao aos seu sua seus suas
mais menos como veja saiba confira hoje agora ja ainda voce pode vai tem ter ser sao foi esta este essa esse nova novo novas
novos sobre entre apos antes ultimo ultima dia dias continua valendo oportunidade corra aproveite the""".split())
MARCAS = set("""livelo esfera smiles latam azul gol tap itau bradesco santander nubank inter btg xp c6 porto caixa accor
marriott hilton hyatt ihg airbnb booking iupp dotz avios iberia qatar emirates united american delta lufthansa copa visa
mastercard elo amex sicredi sicoob revolut wise nomad all""".split())

def simples(t):
    return unicodedata.normalize("NFD", t).encode("ascii", "ignore").decode().lower()

def raizes(t):
    return {w[:6] for w in re.findall(r"[a-z][a-z0-9]+", simples(t)) if w not in COMUNS and len(w) > 1}

def numeros(t):
    n = {re.sub(r"[.,]", "", x) for x in re.findall(r"\d+(?:[.,]\d+)*", t)}
    n = {x + "000" if re.search(rf"\b{x}\s*mil\b", t) else x for x in n}
    return {x for x in n if not re.fullmatch(r"20[2-3]\d", x)}

def assinatura(i):
    t = i["titulo"]
    ps = re.findall(r"[^\W_]+", t)
    nomes = {simples(w)[:6] for k, w in enumerate(ps)
             if simples(w) not in COMUNS and len(w) > 1 and ((k and w[0].isupper()) or simples(w) in MARCAS)}
    tudo = t + " " + i.get("resumo", "")
    return {"t": sorted(raizes(t)), "x": sorted(raizes(tudo)), "nomes": sorted(nomes),
            "n": sorted(numeros(t)), "nx": sorted(numeros(tudo))}

def repetida(a, b):
    """Prudente: na dúvida, considera notícias diferentes."""
    f = lambda k: (set(a[k]), set(b[k]))
    (na, nb), (xa, xb), (qa, qb), (qxa, qxb), (ta, tb) = f("nomes"), f("x"), f("n"), f("nx"), f("t")
    if (na - xb) and (nb - xa): return False       # Lisboa x Roma, Smiles x Azul
    if (qa - qxb) and (qb - qxa): return False     # 80% x 100%
    if not ta or not tb: return False
    comum = len(ta & tb)
    if comum / len(ta | tb) >= 0.6: return comum >= 3
    return comum >= 3 and comum / min(len(ta), len(tb)) >= 0.5 and len(xa & xb) / len(xa | xb) >= 0.33

def env(n): return os.environ.get(n, "").strip()

def pedir(url, dados=None, chave=None):
    h = {"User-Agent": "Mozilla/5.0 (compatible; RadarMilhas/1.0; leitor RSS pessoal)"}
    if chave: h["Authorization"] = "Bearer " + chave
    if dados is not None:
        dados = json.dumps(dados).encode(); h["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, dados, h), timeout=40) as r:
        return r.read()

def limpar(t):
    t = re.sub(r"<(script|style|figcaption)\b.*?</\1>", " ", t or "", flags=re.S | re.I)
    t = html.unescape(html.unescape(re.sub(r"<[^>]+>", " ", t)))
    t = " ".join(re.sub(r"<[^>]+>", " ", t).split())
    t = re.sub(r"\s*(O post|The post) .{0,300}?(apareceu primeiro em|appeared first on).*$", "", t)
    t = re.sub(r"\s*(Continue lendo|Leia mais|Continue reading)\b.{0,200}$", "", t)
    return re.sub(r"\s*(\[\s*(…|\.\.\.)\s*\]|…|\.\.\.)\s*$", "…", t).replace("*", "").strip()

def cortar(t, n):
    p = t.split()
    if len(p) <= n: return t
    curto = " ".join(p[:n])
    fim = max(curto.rfind(c) for c in (". ", "! ", "? "))
    return curto[:fim + 1] if fim > len(curto) // 2 else curto.rstrip(",;:. ") + "…"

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
        if titulo and link: itens.append({"titulo": titulo, "link": link, "data": data,
                                         "resumo": limpar(i.findtext("description"))})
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

def texto(i, n):
    resumo = cortar(i["resumo"], n)
    if resumo.rstrip("….").lower() == i["titulo"].rstrip("….").lower(): resumo = ""
    return (f"{emoji(i['titulo'])} *{i['titulo'].replace('*', '')}*"
            + (f"\n\n{resumo}" if resumo else "") + f"\n\n📍 {i['site']}\n{i['link']}")

def principal(i):
    return emoji(i["titulo"]) in "🎯💳🏨" or bool(re.search(OFERTA, i["titulo"], re.I))

def blocos(itens, cab):
    txt, grupo = cab, []
    for i in itens:
        l = "\n\n" + texto(i, PALAVRAS_GRUPO).replace("\n\n", "\n")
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
    limite = (agora - timedelta(days=DIAS_REPETIDA)).isoformat()
    recentes = est["recentes"] = [x for x in est.get("recentes", []) if x["d"] > limite]
    unicas, base = [], list(recentes)
    for i in novas:
        i["ass"] = assinatura(i)
        if any(repetida(i["ass"], b) for b in base):
            print("Repetida, não enviada:", i["site"], "|", i["titulo"])
            vistas[i["link"]] = agora.isoformat(); continue
        base.append(i["ass"]); unicas.append(i)
    novas = unicas
    erro, limitado = False, bool(env("WHAPI_TOKEN"))
    hoje = agora.astimezone(BRASILIA).date().isoformat()
    uso = est.get("uso", {})
    if uso.get("dia") != hoje: uso = {"dia": hoje, "separadas": 0, "total": 0}
    est["uso"] = uso

    def mandar(txt, grupo):
        uso["total"] += 1
        if not enviar(txt): return False
        for i in grupo:
            vistas[i["link"]] = agora.isoformat()
            recentes.append({**i["ass"], "d": agora.isoformat()})
        time.sleep(float(env("PAUSA") or 5))
        return True

    resto = []
    for i in novas:
        if limitado and (not principal(i) or uso["separadas"] >= MAX_SEPARADAS or uso["total"] >= MAX_DIA):
            resto.append(i); continue
        if not mandar(texto(i, PALAVRAS), [i]): erro = True; break
        uso["separadas"] += 1
    ultimo = est.get("ultimo_grupo")
    if resto and not erro and (not ultimo or agora - datetime.fromisoformat(ultimo) >= INTERVALO_GRUPO):
        for txt, grupo in blocos(resto, "🧳 *Mais notícias*"):
            if uso["total"] >= MAX_DIA: break
            if not mandar(txt, grupo): erro = True; break
            est["ultimo_grupo"] = agora.isoformat()
    guardadas = sum(i["link"] not in vistas for i in novas)
    print(len(novas), "novas;", guardadas, "guardadas para depois; uso do dia:", uso)
    corte = (agora - timedelta(days=60)).isoformat()
    est["vistas"] = {k: v for k, v in vistas.items() if v > corte}
    # Se a primeira mensagem falhou, não grava: a próxima rodada recomeça do zero.
    if not (primeira and erro):
        ARQ.write_text(json.dumps(est, ensure_ascii=False, indent=0), "utf-8")
    if erro: sys.exit("Nenhum canal aceitou a mensagem; tento de novo na próxima rodada.")

if __name__ == "__main__": main()
