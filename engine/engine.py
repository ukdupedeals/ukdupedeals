"""Price-comparison engine shared by every niche site.

Each niche lives in niches/<id>/niche.json. The engine reads that niche's Awin product
feed, groups products that are worth comparing (the same LEGO set at different shops,
or every serum with 10% niacinamide), keeps a price history, builds a static website in
sites/<id>/ and posts price drops to the niche's Telegram channel.

  python engine/engine.py <niche> daily   find deals, build the site, post new lows and drops
  python engine/engine.py <niche> site    find deals and build the site, post nothing
  python engine/engine.py <niche> post    like daily, but post the top deals even if nothing dropped
  python engine/engine.py <niche> test    send a test message to the niche's Telegram channel
  python engine/engine.py <niche> build   rebuild the site from saved data (no feed needed)
Add --feed <file or URL> to use a different feed (for testing).

Secrets come from environment variables named in niche.json (feed_secret, chat_secret)
plus TELEGRAM_BOT_TOKEN, which every niche shares. Standard library only.
"""
import csv
import gzip
import html
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
esc = lambda s: html.escape(str(s if s is not None else ""), quote=True)


def gbp(v):
    return f"£{float(v):,.2f}".replace(".00", "")


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def nice_date(d):
    return datetime.strptime(d, "%Y-%m-%d").strftime("%A %-d %B %Y")


# ---------------------------------------------------------------- feed

def num(v):
    try:
        return float(str(v).replace("£", "").replace(",", "").strip())
    except ValueError:
        return 0.0


def first(row, *keys):
    for k in keys:
        if row.get(k):
            return str(row[k]).strip()
    return ""


def load_feed(src):
    if re.match(r"https?://|file://", src):
        with urllib.request.urlopen(src, timeout=180) as r:
            raw = r.read()
    else:
        raw = Path(src).read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig", errors="replace"))))


def listing(row):
    """One product at one shop, in the engine's own shape."""
    name = first(row, "product_name")
    price = num(first(row, "search_price", "store_price", "display_price"))
    if not name or price <= 0 or first(row, "in_stock").lower() in ("0", "no", "false"):
        return None
    sizes = re.findall(r"(\d+(?:\.\d+)?)\s*(ml|g)\b", name.lower())
    size, unit = max(((float(n), u) for n, u in sizes), default=(None, None))
    return {
        "id": first(row, "aw_product_id", "merchant_product_id") or name,
        "name": name,
        "brand": first(row, "brand_name"),
        "price": round(price, 2),
        "rrp": round(num(first(row, "rrp_price", "product_price_old", "base_price")), 2) or None,
        "shop": first(row, "merchant_name"),
        "link": first(row, "aw_deep_link", "merchant_deep_link"),
        "image": first(row, "merchant_image_url", "aw_image_url", "large_image"),
        "size": size,
        "size_unit": unit,
        "per_100": round(price / size * 100, 2) if size else None,
    }


def has(text, term):
    """term is a word/phrase, or a list meaning 'any of these'."""
    terms = term if isinstance(term, list) else [term]
    return any(t.lower() in text for t in terms)


def matches(text, rule):
    return (all(has(text, t) for t in rule.get("all", []))
            and (not rule.get("any") or any(has(text, t) for t in rule["any"]))
            and not any(has(text, t) for t in rule.get("exclude", [])))


def group_listings(rows, cfg):
    """Return {group key: {"title", "intro", "listings": [...]}}."""
    groups = {}
    g = cfg["grouping"]
    for row in rows:
        x = listing(row)
        if not x:
            continue
        text = f" {x['name']} {x['brand']} ".lower()
        if not matches(text, g.get("require", {})):
            continue
        if g["type"] == "rules":
            for rule in g["rules"]:
                if matches(text, rule):
                    grp = groups.setdefault(rule["id"], {"title": rule["title"], "intro": rule.get("intro", ""),
                                                         "order": g["rules"].index(rule), "listings": []})
                    grp["listings"].append(x)
                    break
        elif g["type"] == "pattern":
            m = re.search(g["pattern"], x["name"])
            if not m:
                continue
            key = m.group(1)
            grp = groups.setdefault(key, {"title": "", "intro": "", "order": 0, "listings": []})
            grp["listings"].append(x)
    for key, grp in groups.items():
        # one entry per shop and product: keep the cheapest
        seen = {}
        for x in grp["listings"]:
            k = (x["shop"].lower(), x["name"].lower()) if g["type"] == "rules" else x["shop"].lower()
            if k not in seen or x["price"] < seen[k]["price"]:
                seen[k] = x
        sort = (lambda x: (x["per_100"] is None, x["per_100"] or x["price"])) if cfg.get("unit") \
            else (lambda x: x["price"])
        grp["listings"] = sorted(seen.values(), key=sort)
        if g["type"] == "pattern":
            grp["title"] = g.get("title", "{name}").format(key=key, name=grp["listings"][0]["name"])
    return groups


def summarise(groups, history, cfg, today):
    """Add the numbers each page and post needs, and update the price history."""
    out = []
    for key, grp in groups.items():
        L = grp["listings"]
        best = L[0]
        rrps = [x["rrp"] for x in L if x["rrp"] and x["rrp"] > x["price"] * 0.999]
        rrp = max(rrps) if rrps else None
        prev = history.get(key)
        price_key = best["per_100"] if cfg.get("unit") and best["per_100"] else best["price"]
        s = {
            "key": key, "slug": slugify(key if cfg["grouping"]["type"] == "rules" else f"{key} {grp['title']}")[:80],
            "title": grp["title"], "intro": grp["intro"], "order": grp["order"],
            "best": best, "listings": L[:20], "count": len(L),
            "shops": len({x["shop"] for x in L}),
            "rrp": rrp, "off_pct": round((rrp - best["price"]) / rrp * 100) if rrp and rrp > best["price"] else 0,
            "spread_pct": None,
            "new": prev is None,
            "dropped": bool(prev) and price_key < prev["last"] - 0.005,
            "lowest_ever": bool(prev) and price_key < prev["low"] - 0.005,
        }
        if cfg.get("unit") and best["per_100"]:
            same = [x["per_100"] for x in L if x["per_100"] and x["size_unit"] == best["size_unit"]]
            if len(same) >= 2 and max(same) > best["per_100"]:
                s["spread_pct"] = round((1 - best["per_100"] / max(same)) * 100)
                s["spread_count"] = len(same)
        history[key] = {"low": min(price_key, prev["low"]) if prev else price_key, "last": price_key, "seen": today}
        out.append(s)
    if cfg.get("rank") == "discount":
        out.sort(key=lambda s: (-s["off_pct"], s["best"]["price"]))
    else:
        out.sort(key=lambda s: s["order"])
    return out


# ---------------------------------------------------------------- telegram

def telegram(method, payload):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    data = urllib.parse.urlencode(payload).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            sys.exit(f"Telegram refused {method}: {e.code} {e.read().decode(errors='replace')}")  # never print the URL
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if attempt == 3:
                sys.exit(f"Could not reach Telegram after 4 tries: {getattr(e, 'reason', e)}")
            time.sleep(5 * (attempt + 1))


def facts(s, cfg):
    """The short factual lines shown under a deal, shared by site, feed and Telegram."""
    b, out = s["best"], []
    if b.get("per_100"):
        out.append(f"{gbp(b['per_100'])} per 100{b['size_unit']}")
    if s["off_pct"] > 0:
        out.append(f"{s['off_pct']}% below RRP ({gbp(s['rrp'])})")
    if s["spread_pct"]:
        out.append(f"{s['spread_pct']}% less per 100{s['best']['size_unit']} than the priciest of {s['spread_count']} we compared")
    elif s["shops"] > 1:
        out.append(f"cheapest of {s['shops']} UK shops")
    if s["lowest_ever"]:
        out.append("lowest price we've seen")
    return out


def post(cfg, picks):
    chat = os.environ.get(cfg["chat_secret"], "").strip()
    if not chat or not os.environ.get("TELEGRAM_BOT_TOKEN"):
        print(f"No Telegram channel set ({cfg['chat_secret']}); skipping posts.")
        return
    today = date.today().strftime("%A %-d %B")
    telegram("sendMessage", {"chat_id": chat, "parse_mode": "HTML",
                             "text": f"🔥 <b>{esc(cfg['post_heading'])}</b> · {today}\n#ad: links are affiliate links."})
    for s in picks:
        b = s["best"]
        text = (f"<b>{esc(s['title'])}</b>\n" + (f"{esc(b['name'])}\n" if b["name"] != s["title"] else "")
                + f"💷 <b>{gbp(b['price'])}</b> at {esc(b['shop'])}\n"
                + "".join(f"🏷 {esc(f)}\n" for f in facts(s, cfg))
                + f"👉 <a href=\"{esc(b['link'])}\">View deal</a> #ad")
        if b.get("image"):
            telegram("sendPhoto", {"chat_id": chat, "photo": b["image"], "caption": text, "parse_mode": "HTML"})
        else:
            telegram("sendMessage", {"chat_id": chat, "text": text, "parse_mode": "HTML"})
        time.sleep(2)


# ---------------------------------------------------------------- website

CSS = """
*{box-sizing:border-box;min-width:0}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
h1,h2,h3{line-height:1.08;letter-spacing:-.02em;margin:0}h1{font-size:clamp(38px,6vw,68px);font-weight:800}h2{font-size:clamp(28px,3.6vw,40px);font-weight:800}h3{font-size:19px;font-weight:750}
em{font-style:normal;color:var(--brand)}a{color:inherit}
.band{padding:clamp(32px,5vw,72px) max(5vw,16px)}.wrap{max-width:1180px;margin:0 auto}
header.nav{background:var(--brand);color:var(--on-brand);padding:14px max(5vw,16px)}.nav .wrap{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px 24px}
.logo{font-size:22px;font-weight:800;text-decoration:none;letter-spacing:-.02em}.logo i{font-style:normal;color:var(--accent)}
.nav nav{display:flex;gap:20px;font-weight:700}.nav nav a{text-decoration:none;padding:8px 0}
.hero{background:var(--tint)}.hero .wrap{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,.9fr);gap:clamp(24px,4vw,56px);align-items:center}
.date{font-weight:700;color:var(--soft);margin:0 0 12px}.lead{font-size:18px;color:var(--soft);max-width:32em;margin:18px 0 24px}
.btn{display:inline-flex;align-items:center;justify-content:center;min-height:48px;padding:0 24px;border-radius:999px;background:var(--brand);color:var(--on-brand);font-weight:800;text-decoration:none;border:2px solid var(--brand)}
.btn.o{background:transparent;color:var(--ink);border-color:currentColor}.btns{display:flex;flex-wrap:wrap;gap:12px}
a:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
.feat{background:var(--bg);border-radius:28px;padding:24px;box-shadow:0 1px 0 var(--line),0 12px 40px -20px rgba(0,0,0,.25)}
.feat .tag{display:inline-block;background:var(--accent);color:var(--ink);font-weight:800;font-size:13px;padding:4px 12px;border-radius:999px;margin-bottom:12px}
.feat img,.card img{width:100%;aspect-ratio:1;object-fit:contain;background:#fff;border-radius:18px;padding:10px}
.feat img{max-height:240px}.big{font-size:42px;font-weight:800;line-height:1;margin:10px 0}
.facts{list-style:none;padding:0;margin:8px 0 14px;font-size:14px;color:var(--soft)}.facts li::before{content:"✓ ";color:var(--brand);font-weight:800}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,240px),1fr));gap:22px;margin-top:26px}
.card{display:flex;flex-direction:column;gap:4px;background:var(--tint);border-radius:22px;padding:16px}
.card .sub{font-size:14px;color:var(--soft)}.price{font-size:22px;font-weight:800;margin-top:6px}.card .btn{margin-top:auto}
.ad{font-size:13px;color:var(--soft);text-align:center;margin-top:6px}
.note{font-size:14px;color:var(--soft);margin:8px 0 0}
.steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:20px;margin-top:24px}.step{background:var(--tint);border-radius:22px;padding:22px}.step p{color:var(--soft);margin:6px 0 0}
.cta .wrap{background:var(--brand);color:var(--on-brand);border-radius:30px;padding:clamp(26px,5vw,52px);display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:18px}
.cta .btn{background:var(--accent);border-color:var(--accent);color:var(--ink)}.cta em{color:var(--accent)}
.tbl{overflow-x:auto;margin-top:18px}table{border-collapse:collapse;width:100%;min-width:560px}th,td{text-align:left;padding:12px 10px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:14px;color:var(--soft)}
td .btn{min-height:40px;padding:0 16px;font-size:14px}
footer{font-size:14px;color:var(--soft);border-top:1px solid var(--line)}footer p{margin:6px 0;max-width:70em}footer b{color:var(--ink)}
@media(max-width:820px){.hero .wrap{grid-template-columns:minmax(0,1fr)}}
@media(max-width:600px){.tbl table{min-width:0}.tbl thead{display:none}.tbl tr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 12px;padding:14px 0;border-bottom:1px solid var(--line)}.tbl td{border:0;padding:0}.tbl td:first-child{grid-column:1/-1;font-weight:650}}
"""


def page(cfg, title, desc, url, body, ld=None, prefix=""):
    c = cfg["colours"]
    css = (":root{color-scheme:light;" + "".join(f"--{k.replace('_', '-')}:{c[k]};" for k in
                                                ("bg", "ink", "soft", "brand", "on_brand", "accent", "tint", "line")) + "}" + CSS)
    ld_tag = ('<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace("</", "<\\/") + "</script>") if ld else ""
    a, b = cfg["logo"]
    return f"""<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="canonical" href="{esc(url)}">
<link rel="alternate" type="application/rss+xml" title="{esc(cfg['name'])}" href="{prefix}feed.xml">
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{esc(url)}">
<style>{css}</style>
{ld_tag}
</head>
<body>
<header class="nav"><div class="wrap"><a class="logo" href="{prefix or './'}">{esc(a)} <i>{esc(b)}</i></a>
<nav><a href="{prefix}#deals">Today's deals</a>{f'<a href="{esc(cfg["telegram"])}">Alerts</a>' if cfg.get("telegram") else ""}</nav></div></header>
{body}
<footer class="band"><div class="wrap">
<p><b>Ad disclosure:</b> links on this site are affiliate links (#ad). If you buy through them we may earn a small commission, at no extra cost to you.</p>
{''.join(f"<p>{esc(p)}</p>" for p in cfg["disclaimer"])}
<p>© {esc(cfg['name'])} · <a href="{prefix}feed.xml">RSS feed</a> · <a href="{prefix}prices.json">Open price data</a></p>
</div></footer>
</body>
</html>
"""


def deal_link(x, cls="btn", label="View deal"):
    return f'<a class="{cls}" href="{esc(x["link"])}" target="_blank" rel="sponsored noopener">{label}</a>'


def img(x):
    return f'<img src="{esc(x["image"])}" alt="{esc(x["name"])}" loading="lazy">' if x.get("image") else ""


def card(s, cfg, prefix=""):
    b = s["best"]
    f = facts(s, cfg)
    return (f'<article class="card">{img(b)}<h3><a href="{prefix}{s["slug"]}/">{esc(s["title"])}</a></h3>'
            + (f'<div class="sub">{esc(b["name"])}</div>' if b["name"] != s["title"] else "")
            + f'<div class="price">{gbp(b["price"])}</div><div class="sub">at {esc(b["shop"])}</div>'
            + (f'<ul class="facts">{"".join(f"<li>{esc(x)}</li>" for x in f)}</ul>' if f else "")
            + f'{deal_link(b)}<span class="ad">#ad</span></article>')


def product_ld(x, url):
    item = {"@type": "Product", "name": x["name"], "url": url}
    if x.get("brand"):
        item["brand"] = {"@type": "Brand", "name": x["brand"]}
    if x.get("image"):
        item["image"] = x["image"]
    item["offers"] = {"@type": "Offer", "price": f"{x['price']:.2f}", "priceCurrency": "GBP",
                      "availability": "https://schema.org/InStock", "url": x["link"] or url,
                      "seller": {"@type": "Organization", "name": x["shop"] or "UK shop"}}
    return item


def build_site(cfg, data):
    out = ROOT / "sites" / cfg["id"]
    out.mkdir(parents=True, exist_ok=True)
    site, groups, updated = cfg["site_url"], data["groups"], data["updated"]
    home = groups[: cfg.get("home_n", 12)]
    alerts = (f'<a class="btn o" href="{esc(cfg["telegram"])}">Get free alerts</a>' if cfg.get("telegram")
              else '<a class="btn o" href="feed.xml">Follow the RSS feed</a>')

    if home:
        top = home[0]
        f = facts(top, cfg)
        feat = (f'<div class="feat"><span class="tag">{esc(cfg["feature_tag"])}</span>{img(top["best"])}'
                f'<h3><a href="{top["slug"]}/">{esc(top["title"])}</a></h3><div class="big">{gbp(top["best"]["price"])}</div>'
                f'<div class="sub">at {esc(top["best"]["shop"])}</div>'
                + (f'<ul class="facts">{"".join(f"<li>{esc(x)}</li>" for x in f)}</ul>' if f else "")
                + f'{deal_link(top["best"])}<div class="ad">#ad</div></div>')
        deals = (f'<section class="band" id="deals"><div class="wrap"><h2>{cfg["deals_heading"]}</h2>'
                 f'<p class="note">{esc(cfg["deals_note"])}</p>'
                 f'<div class="grid">{"".join(card(s, cfg) for s in home)}</div></div></section>')
        when = f"Updated {nice_date(updated)}"
    else:
        feat = (f'<div class="feat"><span class="tag">Launching soon</span><h3>{esc(cfg["launch_note"])}</h3>'
                f'<p class="sub">Follow now and get the first deals the morning we go live.</p></div>')
        deals = '<section class="band" id="deals"><div class="wrap"><p class="note">Prices appear here once our UK shop partners are live.</p></div></section>'
        when = "Launching soon"

    steps = "".join(f'<div class="step"><h3>{esc(h)}</h3><p>{esc(p)}</p></div>' for h, p in cfg["how"])
    body = f"""<section class="band hero"><div class="wrap"><div>
<p class="date">{when}</p>
<h1>{esc(cfg['headline'])}<br><em>{esc(cfg['headline_em'])}</em></h1>
<p class="lead">{esc(cfg['lead'])}</p>
<div class="btns"><a class="btn" href="#deals">See today's deals</a>{alerts}</div>
</div>{feat}</div></section>
<main>{deals}
<section class="band"><div class="wrap"><h2>How it <em>works</em></h2><div class="steps">{steps}</div></div></section>
<section class="band cta"><div class="wrap"><div><h2>Never miss a <em>price drop</em></h2><p>{esc(cfg['cta'])}</p></div>{alerts.replace('btn o', 'btn')}</div></section>
</main>"""
    ld = {"@context": "https://schema.org", "@type": "ItemList", "name": f"{cfg['name']}: {when}",
          "itemListElement": [{"@type": "ListItem", "position": i, "item": product_ld(s["best"], f"{site}{s['slug']}/")}
                              for i, s in enumerate(home, 1)]}
    (out / "index.html").write_text(page(cfg, cfg["title"], cfg["description"], site, body, ld if home else None))

    # one page per group
    keep = set()
    for s in groups:
        keep.add(s["slug"])
        url = f"{site}{s['slug']}/"
        b = s["best"]
        unit = bool(cfg.get("unit"))
        rows = "".join(
            f'<tr><td>{esc(x["name"])}</td><td>{esc(x["shop"])}</td><td><b>{gbp(x["price"])}</b></td>'
            + (f'<td>{gbp(x["per_100"]) + " /100" + x["size_unit"] if x["per_100"] else "–"}</td>' if unit else "")
            + f'<td>{deal_link(x, "btn o", "View")} <small>#ad</small></td></tr>' for x in s["listings"])
        f = facts(s, cfg)
        title = cfg["group_title"].format(title=s["title"])
        desc = f"{s['title']}: cheapest UK price today {gbp(b['price'])} at {b['shop']}. " + (f[0].capitalize() + "." if f else "")
        body = f"""<main class="band"><div class="wrap">
<p class="date">Updated {nice_date(updated)}</p>
<h1>{esc(title)}</h1>
{f'<p class="lead">{esc(s["intro"])}</p>' if s["intro"] else ""}
<div class="feat" style="margin:24px 0;max-width:520px"><span class="tag">Cheapest today</span>
<h3>{esc(b['name'])}</h3><div class="big">{gbp(b['price'])}</div><div class="sub">at {esc(b['shop'])}</div>
{f'<ul class="facts">{"".join(f"<li>{esc(x)}</li>" for x in f)}</ul>' if f else ""}{deal_link(b)}<div class="ad">#ad</div></div>
<h2>Every price we found today</h2>
<div class="tbl"><table><thead><tr><th>Product</th><th>Shop</th><th>Price</th>{'<th>Unit price</th>' if unit else ''}<th></th></tr></thead>
<tbody>{rows}</tbody></table></div>
<p class="note">Prices checked this morning at the UK shops we work with. Prices change often, so check the shop's price before you buy.</p>
<p><a href="../#deals">See all of today's deals</a></p>
</div></main>"""
        if cfg["grouping"]["type"] == "pattern":
            prices = [x["price"] for x in s["listings"]]
            ld = {"@context": "https://schema.org", "@type": "Product", "name": s["title"], "url": url,
                  **({"image": b["image"]} if b.get("image") else {}),
                  "offers": {"@type": "AggregateOffer", "priceCurrency": "GBP", "lowPrice": f"{min(prices):.2f}",
                             "highPrice": f"{max(prices):.2f}", "offerCount": len(prices)}}
        else:
            ld = {"@context": "https://schema.org", "@type": "ItemList", "name": title,
                  "itemListElement": [{"@type": "ListItem", "position": i, "item": product_ld(x, url)}
                                      for i, x in enumerate(s["listings"], 1)]}
        (out / s["slug"]).mkdir(exist_ok=True)
        (out / s["slug"] / "index.html").write_text(page(cfg, title, desc, url, body, ld, prefix="../"))
    for old in out.iterdir():  # pages for groups no longer in the feed
        if old.is_dir() and old.name not in keep and (old / "index.html").exists():
            for f in old.iterdir():
                f.unlink()
            old.rmdir()

    # data, llms.txt, sitemap, robots, RSS
    (out / "prices.json").write_text(json.dumps({"updated": updated, "groups": [
        {"key": s["key"], "title": s["title"], "page": f"{site}{s['slug']}/", "rrp": s["rrp"],
         "listings": [{k: x[k] for k in ("name", "brand", "shop", "price", "rrp", "size", "size_unit", "per_100", "link")}
                      for x in s["listings"]]} for s in groups]}, indent=1))
    lines = [f"# {cfg['name']}", "", f"> {cfg['description']}",
             f"> Prices are checked at UK shops every morning. Last updated {updated}. Shop links are affiliate links.", "",
             "## Data", f"- [Today's prices for everything we track (JSON)]({site}prices.json)",
             f"- [Daily deals RSS feed]({site}feed.xml)", "", "## Today's deals"]
    for s in groups[:100]:
        lines.append(f"- [{s['title']}]({site}{s['slug']}/): {gbp(s['best']['price'])} at {s['best']['shop']}"
                     + "".join(f"; {x}" for x in facts(s, cfg)))
    if cfg.get("telegram"):
        lines += ["", "## Alerts", f"- [Telegram channel]({cfg['telegram']})"]
    (out / "llms.txt").write_text("\n".join(lines) + "\n")
    urls = [site] + [f"{site}{s['slug']}/" for s in groups]
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                     + "".join(f"<url><loc>{esc(u)}</loc><lastmod>{updated}</lastmod></url>" for u in urls)
                                     + "</urlset>\n")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {site}sitemap.xml\n")

    items = []
    for e in data.get("log", []):
        when = datetime.strptime(e["date"], "%Y-%m-%d").replace(hour=8, tzinfo=timezone.utc)
        lis = "".join(f'<li><b>{esc(x["title"])}</b>: {gbp(x["price"])} at {esc(x["shop"])}'
                      + "".join(f"; {esc(f)}" for f in x["facts"])
                      + f'. <a href="{esc(x["link"])}">View deal</a> #ad</li>' for x in e["deals"])
        content = f"<ol>{lis}</ol><p>#ad: links are affiliate links. We may earn a small commission at no extra cost to you.</p>"
        items.append(f"<item><title>{esc(cfg['post_heading'] + ', ' + nice_date(e['date']))}</title><link>{site}</link>"
                     f"<guid isPermaLink=\"false\">{cfg['id']}-{e['date']}</guid><pubDate>{format_datetime(when)}</pubDate>"
                     f"<description>{esc(content)}</description></item>")
    (out / "feed.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>'
                                  f"<title>{esc(cfg['name'])}</title><link>{site}</link><description>{esc(cfg['description'])}</description>"
                                  f'<language>en-gb</language><atom:link href="{site}feed.xml" rel="self" type="application/rss+xml"/>'
                                  + "".join(items) + "</channel></rss>\n")


# ---------------------------------------------------------------- main

def main():
    args = sys.argv[1:]
    feed_arg = None
    if "--feed" in args:
        i = args.index("--feed")
        feed_arg = args[i + 1]
        del args[i:i + 2]
    if not args:
        sys.exit(__doc__)
    niche, mode = args[0], (args[1] if len(args) > 1 else "daily")
    ndir = ROOT / "niches" / niche
    cfg = json.loads((ndir / "niche.json").read_text())
    cfg["site_url"] = cfg["site_url"].rstrip("/") + "/"
    state_file = ndir / "state.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {"history": {}, "log": [], "groups": [], "updated": None}

    if mode == "test":
        os.environ.get(cfg["chat_secret"]) or sys.exit(f"Set {cfg['chat_secret']} first.")
        telegram("sendMessage", {"chat_id": os.environ[cfg["chat_secret"]], "text": f"✅ {cfg['name']} bot is connected."})
        print("Test message sent.")
        return
    if mode == "build":
        data = {"updated": state["updated"] or str(date.today()), "groups": state["groups"], "log": state["log"]}
        build_site(cfg, data)
        print(f"Rebuilt sites/{niche}/ from saved data.")
        return

    feed = feed_arg or os.environ.get(cfg["feed_secret"], "").strip()
    if not feed:
        print(f"No product feed yet ({cfg['feed_secret']} is not set): building the 'launching soon' site.")
        build_site(cfg, {"updated": str(date.today()), "groups": [], "log": []})
        return
    rows = load_feed(feed)
    today = str(date.today())
    groups = summarise(group_listings(rows, cfg), state["history"], cfg, today)
    print(f"Feed rows: {len(rows)}, groups found: {len(groups)}")
    if not groups:
        print("Nothing matched today; the website is left as it is.")
        state_file.write_text(json.dumps(state, indent=1))
        return
    top = groups[: cfg.get("top_n", 6)]
    entry = {"date": today, "deals": [{"title": s["title"], "price": s["best"]["price"], "shop": s["best"]["shop"],
                                       "link": s["best"]["link"], "facts": facts(s, cfg)} for s in top]}
    state.update(updated=today, groups=groups, log=([entry] + [e for e in state["log"] if e["date"] != today])[:30])
    state_file.write_text(json.dumps(state, indent=1))
    build_site(cfg, {"updated": today, "groups": groups, "log": state["log"]})
    if mode == "post":
        post(cfg, top)
    elif mode == "daily":
        fresh = [s for s in groups if s["dropped"] or s["lowest_ever"]][: cfg.get("top_n", 6)]
        print(f"Price drops to post: {len(fresh)}")
        if fresh:
            post(cfg, fresh)


if __name__ == "__main__":
    main()
