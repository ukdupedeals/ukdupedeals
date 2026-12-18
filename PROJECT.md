# Project plan

Goal: income that doesn't depend on Google search traffic. Small sites built on real price data that
AI assistants can read and cite, each with its own audience (alerts) that no platform can take away.

Claude leads and builds. The owner does the steps only a person can do: accounts, approvals,
payments and legal calls.

## The sites

| Site | Idea | Status |
|---|---|---|
| UK Dupe Deals (fragrance) | Cheapest UK price on popular dupes | Live on GitHub Pages, Telegram live |
| UK Skincare Dupes | Same active ingredient, ranked by price per 100ml | Built; waiting for shop approvals |
| UK Brick Deals (LEGO®) | Same set number across shops, % below RRP, lowest-ever alerts | Built; waiting for shop approvals |
| AI assistant server (`mcp/`) | Lets ChatGPT/Claude look up fragrance dupes and prices | Built; waiting for Cloudflare |

## Owner's to-do list (in order)

1. **Merge the work.** Ask Claude to open a pull request, then press *Merge* on GitHub.
2. **Awin, fragrance:** add the second approved shop to the existing product feed. If the feed's
   download link changes, update the `AWIN_FEED_URL` secret.
3. **Awin, new sites:** in Awin's advertiser directory, apply to 3–5 UK skincare shops and 3–5 UK
   shops that sell LEGO®. Add the new sites as promotional spaces in your Awin profile (the
   addresses are below). Once approved, make one product feed per site and save its download link as
   the GitHub secret `AWIN_FEED_URL_SKINCARE` or `AWIN_FEED_URL_BRICKS`.
4. **Cloudflare (free):** sign up, then create an API token from the "Edit Cloudflare Workers"
   template, adding the *Cloudflare Pages: Edit* permission. Save two GitHub secrets:
   `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` (shown on the Cloudflare dashboard). From
   then on, both new sites and the AI assistant server publish themselves.
5. **Telegram:** create a channel for each new site, add the existing bot as an admin, and save
   each channel's name (e.g. `@ukbrickdeals`) as the secret `TELEGRAM_CHAT_ID_SKINCARE` or
   `TELEGRAM_CHAT_ID_BRICKS`. Tell Claude the channel links.
6. **Domains:** check and buy the `.co.uk` names you want (e.g. ukdupedeals.co.uk,
   ukskincaredupes.co.uk, ukbrickdeals.co.uk). Avoid "lego" in any domain. Tell Claude which you bought.
7. **Decision:** whether the fragrance site keeps naming designer brands (see the legal note in the
   chat of 18 December 2026). Options: stop naming them, get a CAP Copy Advice / IP solicitor check, or
   accept the risk.

Where secrets go: GitHub → this repository → Settings → Secrets and variables → Actions.

## Claude's next steps

- Connect domains and update `site_url` in each `niches/*/niche.json` once bought.
- Tune the matching rules on the first real feeds (check which products match and which are missed).
- Add an email signup that turns each site's RSS feed into a daily email.
- Move the fragrance site onto the shared engine once the new sites have run well for a few weeks.
- Submit the AI assistant server to the ChatGPT and Claude directories once it is live.

## Planned addresses (until domains are bought)

- https://ukskincaredupes.pages.dev/
- https://ukbrickdeals.pages.dev/
- AI assistant server: `https://ukdupedeals-mcp.<your-account>.workers.dev/mcp`
