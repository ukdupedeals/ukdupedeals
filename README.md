# UK Dupe Deals

The six best UK price drops on fragrance dupes, every morning.

- **Website:** `docs/` (served by GitHub Pages)
- **Telegram channel:** https://t.me/ukdupedeals
- **Bot:** `bot/bot.py`, run daily by `.github/workflows/daily.yml`
- **Dupe list:** `data/dupes.json` (which dupe is inspired by which designer scent)
- **Pages for search engines and AI tools:** `bot/site_builder.py` writes the deals into plain HTML every morning, plus one page per dupe (`docs/dupes/`), `llms.txt`, `sitemap.xml`, an RSS feed (`feed.xml`) and `prices.json`. Run `python bot/site_builder.py` to rebuild by hand. If the site moves to its own domain, set a `SITE_URL` variable in the workflow.

Secrets needed (Settings → Secrets and variables → Actions): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `AWIN_FEED_URL`.

All links are affiliate links and are labelled #ad.

## More sites from the same engine

`engine/engine.py` runs any niche set up in `niches/<id>/niche.json` (wording, colours, matching
rules) and builds it into `sites/<id>/`, which `.github/workflows/niches.yml` publishes to
Cloudflare Pages every morning. Current niches: `skincare` (same active ingredient, price per 100ml)
and `bricks` (LEGO® sets matched by set number). Try one locally with a sample feed:
`python engine/engine.py bricks site --feed my-sample.csv`.

The plan and who does what: [PROJECT.md](PROJECT.md).
