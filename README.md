# UK Dupe Deals

The six best UK price drops on fragrance dupes, every morning.

- **Website:** `docs/` (served by GitHub Pages)
- **Telegram channel:** https://t.me/ukdupedeals
- **Bot:** `bot/bot.py`, run daily by `.github/workflows/daily.yml`
- **Dupe list:** `data/dupes.json` (which dupe is inspired by which designer scent)
- **Pages for search engines and AI tools:** `bot/site_builder.py` writes the deals into plain HTML every morning, plus one page per dupe (`docs/dupes/`), `llms.txt`, `sitemap.xml`, an RSS feed (`feed.xml`) and `prices.json`. Run `python bot/site_builder.py` to rebuild by hand. If the site moves to its own domain, set a `SITE_URL` variable in the workflow.

Secrets needed (Settings → Secrets and variables → Actions): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `AWIN_FEED_URL`.

All links are affiliate links and are labelled #ad.
