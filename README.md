# Bot Dealabs → Telegram

Alertes envoyées :
- 🔥 deal publié il y a **< 60 min** avec **≥ 100°**
- 🚨 **toute nouvelle erreur de prix** (groupe « Erreur de prix » de Dealabs + titres contenant « erreur de prix », « bug de prix »…), publiée il y a moins de 12 h

Réglages modifiables par variables d'environnement : `MIN_TEMP`, `MAX_AGE_MIN`, `PRICE_ERR_MAX_AGE_H`, `LOOP_INTERVAL_S`.

## 1. Créer le bot Telegram (2 min)
1. Dans Telegram, écris à **@BotFather** → `/newbot` → choisis un nom → il te donne un **token**.
2. Envoie un message quelconque à ton nouveau bot.
3. Ouvre `https://api.telegram.org/bot<TON_TOKEN>/getUpdates` dans ton navigateur → récupère `"chat":{"id": ...}` → c'est ton **chat ID**.

⚠️ Le token = la clé de ton bot. Ne le colle nulle part en public.

## 2a. Option gratuite : GitHub Actions (tourne 24/7 sans ton PC)
1. Crée un repo GitHub **public** (gratuit et illimité ; en privé, le quota de 2 000 min/mois serait dépassé avec un passage toutes les 5 min). Mets-y tous les fichiers de ce dossier (avec `.github/workflows/`). Ton token reste caché dans les Secrets.
2. Repo → Settings → Secrets and variables → Actions → ajoute `TELEGRAM_TOKEN` et `TELEGRAM_CHAT_ID`.
3. Onglet Actions → « Bot Dealabs » → **Run workflow** pour tester.

Limites : en repo public, GitHub peut désactiver le workflow après 60 jours sans activité (il suffit de le réactiver dans l'onglet Actions). GitHub lance le job toutes les ~5-15 min (pas à la seconde près), et Dealabs peut bloquer les serveurs GitHub. Si tu vois des erreurs 403 dans les logs → option 2b.

## 2b. Sur ton PC / un Raspberry Pi / un VPS
```bash
pip install -r requirements.txt
export TELEGRAM_TOKEN="..."      # Windows PowerShell : $env:TELEGRAM_TOKEN="..."
export TELEGRAM_CHAT_ID="..."
python dealabs_bot.py --test     # message de test
python dealabs_bot.py --dry-run  # affiche les alertes sans les envoyer
python dealabs_bot.py --loop     # tourne en continu (vérif toutes les ~3 min)
```
