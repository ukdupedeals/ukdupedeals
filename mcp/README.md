# UK Dupe Deals MCP server

Lets AI assistants (ChatGPT, Claude and others) answer "what's a cheap dupe for X in the UK?"
with your live prices and affiliate links. It reads `prices.json` and `dupes.json` from the
website, so it updates itself every morning with no extra work.

Tools: `find_dupe` (search by designer perfume or dupe name), `todays_deals`, `list_dupes`.

## Put it online (free Cloudflare account, about 10 minutes)

1. Sign up at https://dash.cloudflare.com/sign-up
2. On your computer, in this `mcp` folder, run:
   ```
   npx wrangler login
   npx wrangler deploy
   ```
3. Wrangler prints an address like `https://ukdupedeals-mcp.<you>.workers.dev`.
   Your server is at that address plus `/mcp`.

## Try it

- **Claude:** Settings → Connectors → Add custom connector → paste the `/mcp` address.
- **ChatGPT:** Settings → Apps & Connectors → Developer mode → Create → paste the `/mcp` address.

Then ask: "What's the cheapest dupe for Creed Aventus in the UK today?"

## Get listed

Once it works, submit it to the ChatGPT app directory (OpenAI's plugin submission portal) and the
Claude connectors directory, and to the public MCP registries (e.g. registry.modelcontextprotocol.io).
