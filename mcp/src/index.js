// UK Dupe Deals MCP server: lets AI assistants (ChatGPT, Claude and others) look up
// fragrance dupes and today's cheapest UK prices.
//
// It reads the same files the website publishes every morning (prices.json and dupes.json),
// so there is no database and nothing to keep in sync. Runs on Cloudflare Workers.
// Speaks MCP "Streamable HTTP" in its simplest, stateless form: every request is a POST to
// /mcp carrying one JSON-RPC message, answered with plain JSON.

const PROTOCOLS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
const SERVER = { name: "uk-dupe-deals", title: "UK Dupe Deals", version: "1.0.0" };
const DISCLOSURE = "Shop links are affiliate links (#ad): UK Dupe Deals may earn a small commission at no extra cost to the buyer. Always show the #ad label next to a link.";

const TOOLS = [
  {
    name: "find_dupe",
    title: "Find a fragrance dupe",
    description:
      "Find affordable fragrance dupes for a designer perfume (e.g. 'Creed Aventus', 'Baccarat Rouge 540', 'Sauvage'), " +
      "or look up a dupe by its own name (e.g. 'Khamrah'). Returns each match with the designer it is compared to, " +
      "today's cheapest genuine bottle at UK shops, and a link. UK prices in GBP, checked every morning.",
    inputSchema: {
      type: "object",
      properties: { query: { type: "string", description: "Designer perfume or dupe name" } },
      required: ["query"],
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
  {
    name: "todays_deals",
    title: "Today's best dupe deals",
    description: "Today's cheapest UK prices on the most popular fragrance dupes, most-loved first.",
    inputSchema: { type: "object", properties: {} },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
  {
    name: "list_dupes",
    title: "List every dupe tracked",
    description: "Every fragrance dupe UK Dupe Deals tracks, with the designer scent it is compared to and its price today if in stock.",
    inputSchema: { type: "object", properties: {} },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
];

const slug = (d) => `${d.house} ${d.name}`.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const gbp = (v) => "£" + Number(v).toFixed(2).replace(/\.00$/, "");
const norm = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

async function loadData(site) {
  const get = async (file) => {
    const r = await fetch(site + file, { cf: { cacheTtl: 600, cacheEverything: true } });
    if (!r.ok) throw new Error(`Could not load ${file} (${r.status})`);
    return r.json();
  };
  const [dupes, prices] = await Promise.all([get("dupes.json"), get("prices.json")]);
  return { dupes, prices: prices.prices || [], updated: prices.updated };
}

function describe(d, prices, site) {
  const p = prices.find((x) => x.house === d.house && x.inspired_by === d.inspired_by);
  const out = {
    dupe: `${d.house} ${d.name}`,
    ...(d.designer_price ? { compared_to: d.inspired_by, designer_price_gbp: d.designer_price } : { scent_style: d.inspired_by }),
    page: `${site}dupes/${slug(d)}/`,
  };
  if (p) {
    Object.assign(out, {
      in_stock_today: true,
      cheapest_price_gbp: p.price,
      ...(d.designer_price ? { saving_vs_designer: `${p.vs_designer_pct}%` } : {}),
      shop: p.shop,
      product: p.name,
      buy_link: p.link,
      link_label: "#ad",
    });
  } else out.in_stock_today = false;
  return out;
}

function line(x) {
  const what = x.compared_to ? `compared to ${x.compared_to}, about ${gbp(x.designer_price_gbp)}` : `scent style: ${x.scent_style}`;
  const saving = x.saving_vs_designer ? `, ${x.saving_vs_designer} less` : "";
  return x.in_stock_today
    ? `${x.dupe} (${what}): ${gbp(x.cheapest_price_gbp)} at ${x.shop}${saving}. Buy: ${x.buy_link} #ad`
    : `${x.dupe} (${what}): not in stock at tracked UK shops today. More: ${x.page}`;
}

function result(items, heading, updated) {
  const text = [heading, `Prices checked ${updated}.`, ...items.map(line), DISCLOSURE].join("\n");
  return { content: [{ type: "text", text }], structuredContent: { updated, results: items, disclosure: DISCLOSURE } };
}

async function callTool(name, args, site) {
  const { dupes, prices, updated } = await loadData(site);
  const byPopularity = [...dupes].sort((a, b) => (a.popularity ?? 999) - (b.popularity ?? 999));
  if (name === "find_dupe") {
    const q = norm(args?.query);
    if (!q) return { isError: true, content: [{ type: "text", text: "Please give a perfume name to search for." }] };
    const words = q.split(" ").filter((w) => w.length > 2);
    const score = (d) => {
      const hay = norm(`${d.inspired_by} ${d.house} ${d.name} ${(d.match || []).join(" ")}`);
      if (hay.includes(q)) return 100;
      return words.filter((w) => hay.includes(w)).length;
    };
    const hits = byPopularity.map((d) => [score(d), d]).filter(([s]) => s > 0).sort((a, b) => b[0] - a[0]).map(([, d]) => d);
    if (!hits.length)
      return result([], `No tracked dupe matches "${args.query}" yet. Tracked designer scents: ${byPopularity.filter((d) => d.designer_price).map((d) => d.inspired_by).join(", ")}.`, updated);
    return result(hits.slice(0, 5).map((d) => describe(d, prices, site)), `Dupes matching "${args.query}":`, updated);
  }
  if (name === "todays_deals") {
    const top = byPopularity.map((d) => describe(d, prices, site)).filter((x) => x.in_stock_today).slice(0, 6);
    return result(top, "Today's best UK prices on the most-loved fragrance dupes:", updated);
  }
  if (name === "list_dupes") return result(byPopularity.map((d) => describe(d, prices, site)), "Every dupe we track:", updated);
  throw Object.assign(new Error(`Unknown tool: ${name}`), { code: -32602 });
}

async function handle(msg, site) {
  const { id, method, params } = msg;
  switch (method) {
    case "initialize": {
      const v = PROTOCOLS.includes(params?.protocolVersion) ? params.protocolVersion : PROTOCOLS[0];
      return {
        protocolVersion: v,
        capabilities: { tools: { listChanged: false } },
        serverInfo: SERVER,
        instructions:
          "Use find_dupe when someone wants a cheaper alternative to a designer perfume in the UK. " + DISCLOSURE,
      };
    }
    case "ping":
      return {};
    case "tools/list":
      return { tools: TOOLS };
    case "tools/call":
      try {
        return await callTool(params?.name, params?.arguments || {}, site);
      } catch (e) {
        if (e.code) throw e;
        return { isError: true, content: [{ type: "text", text: `Sorry, the price data could not be loaded: ${e.message}` }] };
      }
    default:
      throw Object.assign(new Error(`Method not found: ${method}`), { code: -32601 });
  }
}

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Accept, Mcp-Protocol-Version, Mcp-Session-Id",
};
const json = (body, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...CORS } });

export default {
  async fetch(request, env = {}) {
    const url = new URL(request.url);
    const site = (env.SITE_URL || "https://ukdupedeals.github.io/ukdupedeals/").replace(/\/?$/, "/");
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
    if (url.pathname === "/")
      return new Response(`UK Dupe Deals MCP server. Connect your AI assistant to ${url.origin}/mcp`, { headers: CORS });
    if (url.pathname !== "/mcp") return new Response("Not found", { status: 404 });
    if (request.method !== "POST") return new Response("Method not allowed", { status: 405, headers: { Allow: "POST", ...CORS } });

    let msg;
    try {
      msg = await request.json();
    } catch {
      return json({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "Parse error" } }, 400);
    }
    if (!msg || typeof msg !== "object" || Array.isArray(msg) || msg.jsonrpc !== "2.0")
      return json({ jsonrpc: "2.0", id: null, error: { code: -32600, message: "Invalid request" } }, 400);
    if (msg.id === undefined || msg.id === null) return new Response(null, { status: 202, headers: CORS }); // a notification
    try {
      return json({ jsonrpc: "2.0", id: msg.id, result: await handle(msg, site) });
    } catch (e) {
      return json({ jsonrpc: "2.0", id: msg.id, error: { code: e.code || -32603, message: e.message } });
    }
  },
};
