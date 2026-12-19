#!/usr/bin/env python3
"""
Bot Dealabs -> Telegram
- Alerte 🔥 : deal publié il y a moins de MAX_AGE_MIN minutes ET >= MIN_TEMP degrés
- Alerte 🚨 : toute nouvelle erreur de prix (groupe Dealabs + mots-clés dans le titre)

Usage :
  python dealabs_bot.py            # un passage (pour cron / GitHub Actions)
  python dealabs_bot.py --loop     # tourne en continu (PC, Raspberry Pi, VPS)
  python dealabs_bot.py --dry-run  # affiche sans envoyer sur Telegram
  python dealabs_bot.py --test     # envoie un message de test sur Telegram

Variables d'environnement requises : TELEGRAM_TOKEN, TELEGRAM_CHAT_ID
"""
import argparse
import html
import json
import os
import random
import re
import sys
import time
from pathlib import Path

import requests

# ---------------------------------------------------------------- Réglages
MIN_TEMP = float(os.getenv("MIN_TEMP", 100))            # degrés minimum
MAX_AGE_MIN = float(os.getenv("MAX_AGE_MIN", 60))       # âge max du deal (minutes)
PRICE_ERR_MAX_AGE_H = float(os.getenv("PRICE_ERR_MAX_AGE_H", 12))  # erreurs de prix : âge max (heures)
LOOP_INTERVAL_S = int(os.getenv("LOOP_INTERVAL_S", 180))  # mode --loop : pause entre 2 passages

BASE = "https://www.dealabs.com"
NEW_PAGES = [f"{BASE}/nouveaux", f"{BASE}/nouveaux?page=2"]
PRICE_ERROR_PAGE = f"{BASE}/groupe/erreur-de-prix"
PRICE_ERROR_KEYWORDS = re.compile(
    r"erreur\s+de\s+prix|erreur\s+prix|bug\s+de\s+prix|prix\s+bug|price\s+error", re.I
)

STATE_FILE = Path(os.getenv("STATE_FILE", Path(__file__).with_name("sent.json")))
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "fr-FR,fr;q=0.9",
}


# ---------------------------------------------------------------- Récupération des deals
def fetch(url: str) -> str:
    r = requests.get(url, headers=HEADERS, timeout=20)
    r.raise_for_status()
    return r.text


def _walk(obj):
    """Parcourt récursivement un JSON et renvoie les dicts qui ressemblent à un deal."""
    if isinstance(obj, dict):
        if "threadId" in obj and "temperature" in obj:
            yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def parse_threads(page_html: str) -> list[dict]:
    """Dealabs embarque les données de chaque deal en JSON dans des attributs data-vue3."""
    deals = {}
    for raw in re.findall(r'data-vue3="([^"]+)"', page_html):
        try:
            data = json.loads(html.unescape(raw))
        except json.JSONDecodeError:
            continue
        for t in _walk(data):
            d = normalize(t)
            if d:
                deals[d["id"]] = d
    return list(deals.values())


def normalize(t: dict) -> dict | None:
    try:
        tid = str(t["threadId"])
        published = t.get("publishedAt") or t.get("publishDate")
        published = float(published) if published else None
        if published and published > 1e12:  # millisecondes -> secondes
            published /= 1000
        merchant = t.get("merchant")
        if isinstance(merchant, dict):
            merchant = merchant.get("merchantName") or merchant.get("name")
        slug = t.get("titleSlug")
        link = t.get("shareableLink") or t.get("link") if not slug else f"{BASE}/bons-plans/{slug}-{tid}"
        if not link or not str(link).startswith("http"):
            link = f"{BASE}/bons-plans/{slug or 'deal'}-{tid}"
        return {
            "id": tid,
            "title": t.get("title", "(sans titre)"),
            "temperature": float(t.get("temperature") or 0),
            "published": published,
            "price": t.get("price"),
            "old_price": t.get("nextBestPrice"),
            "merchant": merchant,
            "expired": bool(t.get("isExpired")),
            "link": link,
        }
    except (KeyError, TypeError, ValueError):
        return None


# ---------------------------------------------------------------- Telegram
def send_telegram(text: str, dry_run: bool = False) -> None:
    if dry_run:
        print("---\n" + re.sub(r"<[^>]+>", "", text))
        return
    token, chat_id = os.environ["TELEGRAM_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    r = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
        timeout=20,
    )
    if r.status_code == 429:  # trop de messages : on attend
        time.sleep(r.json().get("parameters", {}).get("retry_after", 5))
        return send_telegram(text)
    r.raise_for_status()


def fmt_price(p):
    if p in (None, "", 0):
        return None
    try:
        return f"{float(p):.2f} €".replace(".", ",")
    except (TypeError, ValueError):
        return str(p)


def format_msg(d: dict, kind: str) -> str:
    head = "🚨 <b>ERREUR DE PRIX</b>" if kind == "error" else f"🔥 <b>{d['temperature']:.0f}°</b>"
    age = ""
    if d["published"]:
        mins = int((time.time() - d["published"]) / 60)
        age = f" · il y a {mins} min" if mins < 120 else f" · il y a {mins // 60} h"
    lines = [f"{head}{age}", f"<b>{html.escape(d['title'])}</b>"]
    price, old = fmt_price(d["price"]), fmt_price(d["old_price"])
    if price:
        lines.append(f"💶 {price}" + (f" (au lieu de {old})" if old else ""))
    if d["merchant"]:
        lines.append(f"🏬 {html.escape(str(d['merchant']))}")
    if kind == "error":
        lines.append(f"🌡️ {d['temperature']:.0f}°")
    lines.append(d["link"])
    return "\n".join(lines)


# ---------------------------------------------------------------- Mémoire (anti-doublon)
def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    week_ago = time.time() - 7 * 86400
    state = {k: v for k, v in state.items() if v > week_ago}  # on oublie après 7 jours
    STATE_FILE.write_text(json.dumps(state, indent=1))


# ---------------------------------------------------------------- Logique principale
def run_once(dry_run: bool = False) -> int:
    now = time.time()
    state = load_state()
    alerts = []  # (kind, deal)

    # 1) Nouveaux deals chauds
    for url in NEW_PAGES:
        try:
            deals = parse_threads(fetch(url))
        except requests.RequestException as e:
            print(f"[!] {url} : {e}", file=sys.stderr)
            continue
        if not deals:
            print(f"[!] Aucun deal lu sur {url} (structure du site changée ?)", file=sys.stderr)
        for d in deals:
            if d["expired"] or not d["published"]:
                continue
            age_min = (now - d["published"]) / 60
            if PRICE_ERROR_KEYWORDS.search(d["title"]) and age_min <= PRICE_ERR_MAX_AGE_H * 60:
                alerts.append(("error", d))
            elif age_min <= MAX_AGE_MIN and d["temperature"] >= MIN_TEMP:
                alerts.append(("hot", d))

    # 2) Groupe "Erreur de prix"
    try:
        for d in parse_threads(fetch(PRICE_ERROR_PAGE)):
            fresh = d["published"] and (now - d["published"]) <= PRICE_ERR_MAX_AGE_H * 3600
            if fresh and not d["expired"]:
                alerts.append(("error", d))
    except requests.RequestException as e:
        print(f"[!] {PRICE_ERROR_PAGE} : {e}", file=sys.stderr)

    sent = 0
    alerts.sort(key=lambda a: a[0] != "error")  # erreurs de prix en premier, 1 seule alerte par deal
    for kind, d in alerts:
        key = d["id"]
        if key in state:
            continue
        send_telegram(format_msg(d, kind), dry_run)
        state[key] = now
        sent += 1
        time.sleep(1)

    if not dry_run:
        save_state(state)
    print(f"[{time.strftime('%H:%M:%S')}] {sent} alerte(s) envoyée(s)")
    return sent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args()

    if args.test:
        send_telegram("✅ Bot Dealabs connecté !")
        return
    if not args.loop:
        run_once(args.dry_run)
        return
    while True:
        try:
            run_once(args.dry_run)
        except Exception as e:  # le bot ne doit jamais s'arrêter
            print(f"[!] {e}", file=sys.stderr)
        time.sleep(LOOP_INTERVAL_S + random.randint(0, 30))


if __name__ == "__main__":
    main()
