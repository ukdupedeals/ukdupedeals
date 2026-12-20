# UK Dupe Deals

The six best UK price drops on fragrance dupes, every morning.

- **Website:** `docs/` (served by GitHub Pages)
- **Telegram channel:** https://t.me/ukdupedeals
- **Bot:** `bot/bot.py`, run daily by `.github/workflows/daily.yml`
- **Dupe list:** `data/dupes.json` (which dupe is inspired by which designer scent)

Secrets needed (Settings → Secrets and variables → Actions): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `AWIN_FEED_URL`.

All links are affiliate links and are labelled #ad.

## Self-fixing (no human in the loop)

1. **Reports:** visitors message [@ukdealdrops_bot](https://t.me/ukdealdrops_bot). Every hour `bot/reports.py`
   (run by `.github/workflows/reports.yml`) turns each message into a GitHub issue labelled `report`.
   Only the message text is stored, never names or chat ids.
2. **Fixes:** every two hours `.github/workflows/ai-fix.yml` gives the oldest report to Claude, which finds the
   cause, fixes it and adds a test.
3. **Safety checks before it goes live:** only `bot/`, `docs/`, `tests/` and `data/dupes.json` may change;
   nothing about affiliate links or #ad labels may be removed; every test must pass, and `tests/test_bot.py`
   may not be edited.
4. **Automatic undo:** after going live the bot is run for real; if that fails, the fix is reverted.

Anything that fails a check is labelled `needs-owner`. Extra secret needed: `ANTHROPIC_API_KEY`
(or `CLAUDE_CODE_OAUTH_TOKEN`).
