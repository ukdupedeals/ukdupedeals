"""Builds the parts of the website that search engines and AI assistants read.

Most AI crawlers don't run JavaScript, so everything important is written into
plain HTML here:
  docs/index.html          today's deals and the full dupe table, pre-filled
  docs/dupes/<slug>/       one page per dupe ("X, inspired by Y: best UK price today")
  docs/llms.txt            a short plain-text guide to the site for AI tools
  docs/sitemap.xml         every page, for Google / Bing Webmaster Tools
  docs/feed.xml            RSS feed of each day's deals (also drives an email digest)
  docs/prices.json         today's cheapest price for every dupe we track

Run on its own to rebuild from the saved data:  python bot/site_builder.py
"""
import html
import json
import os
import re
from datetime import date, datetime, timezone
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
FEED_LOG = ROOT / "data" / "feed_log.json"
SITE = os.environ.get("SITE_URL", "https://ukdupedeals.github.io/ukdupedeals/").rstrip("/") + "/"
TELEGRAM = "https://t.me/ukdupedeals"

esc = lambda s: html.escape(str(s if s is not None else ""), quote=True)


def gbp(v):
    return f"£{float(v):.2f}".replace(".00", "")


def slug(d):
    return re.sub(r"[^a-z0-9]+", "-", f"{d['house']} {d['name']}".lower()).strip("-")


def nice_date(d):
    return datetime.strptime(d, "%Y-%m-%d").strftime("%A %-d %B %Y")


def like(x, bold=False):
    """'inspired by Creed Aventus' for a designer scent, 'scent style: ...' when no designer is named."""
    name = f"<b>{esc(x['inspired_by'])}</b>" if bold else esc(x["inspired_by"])
    return f"inspired by {name}" if x.get("designer_price") else f"scent style: {name}"


def saving(x):
    if x.get("designer_price") and x.get("vs_designer_pct") is not None:
        return f"{x['vs_designer_pct']}% less than the designer"
    return "Make savings on dupes"


def link_attrs(x):
    return f'href="{esc(x["link"])}" target="_blank" rel="sponsored noopener"' if x.get("link") else 'href="#today"'


def pic(x):
    return f'<img src="{esc(x["image"])}" alt="{esc(x["name"])}" loading="lazy">' if x.get("image") else ""


def replace_block(text, name, content):
    """Swap whatever sits between <!--name--> and <!--/name--> for new content."""
    pat = re.compile(rf"(<!--{name}-->).*?(<!--/{name}-->)", re.S)
    if not pat.search(text):
        raise SystemExit(f"docs/index.html is missing the <!--{name}--> markers")
    return pat.sub(lambda m: m.group(1) + content + m.group(2), text)


# ---------- the home page ----------

def dotd_html(top):
    off = f" · {top['off_pct']}% off its usual price" if top.get("off_pct", 0) > 0 else ""
    cmp = ""
    if top.get("designer_price"):
        width = max(3, round(top["price"] / top["designer_price"] * 100))
        cmp = (f'<div class="cmp"><div class="row"><span>Designer</span><div class="bar"><i style="width:100%"></i></div><span>{gbp(top["designer_price"])}</span></div>'
               f'<div class="row"><span>This dupe</span><div class="bar d"><i style="width:{width}%"></i></div><span>{gbp(top["price"])}</span></div></div>')
    return (f'<span class="tag">Most-loved dupe</span>{pic(top)}<div>'
            f'<h3>{esc(top["name"])}</h3><div class="like">{esc(top["house"])} · {like(top)}</div>'
            f'<div class="big">{gbp(top["price"])}</div>{cmp}'
            f'<a class="btn" {link_attrs(top)}>View deal</a><div class="ad" style="color:#d9bfc7">{esc(top.get("shop"))} · #ad{off}</div></div>')


def card_html(x, rank):
    off = f'<span class="off">−{x["off_pct"]}%</span>' if x.get("off_pct", 0) > 0 else ""
    was = f'<s>{gbp(x["was"])}</s>' if x.get("was", 0) > x["price"] else ""
    return (f'<article class="card"><div class="img">{pic(x)}{off}<span class="rank">{rank}</span></div>'
            f'<h3>{esc(x["name"])}</h3><div class="like">{esc(x["house"])} · {like(x, bold=True)}</div>'
            f'<div class="price">{gbp(x["price"])}{was}</div><div class="save">{saving(x)}</div>'
            f'<a class="btn o" {link_attrs(x)}>View deal</a><span class="ad">{esc(x.get("shop"))} · #ad</span></article>')


def table_html(dupes, prices):
    rows = []
    for d in sorted(dupes, key=lambda d: d.get("popularity", 999)):
        p = prices.get(d["name"])
        price = f'<a {link_attrs(p)}>{gbp(p["price"])}</a> <small>#ad</small>' if p else "Not in stock today"
        rows.append(f'<tr><td><a href="dupes/{slug(d)}/">{esc(d["house"])} {esc(d["name"])}</a></td>'
                    f'<td>{like(d).capitalize()}</td><td>{"about " + gbp(d["designer_price"]) if d.get("designer_price") else "–"}</td><td>{price}</td></tr>')
    return ('<table><thead><tr><th>Dupe</th><th>Smells like</th><th>Designer price</th><th>Cheapest UK price today</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def product_ld(x, page_url):
    """schema.org Product data, so search engines and AI tools can read the price reliably."""
    item = {"@type": "Product", "name": x["name"], "brand": {"@type": "Brand", "name": x["house"]},
            "description": (f"{x['house']} {x['name']}, a fragrance often compared to {x['inspired_by']}."
                            if x.get("designer_price") else f"{x['house']} {x['name']}, an affordable fragrance. Scent style: {x['inspired_by'].lower()}."),
            "url": page_url}
    if x.get("image"):
        item["image"] = x["image"]
    if x.get("price"):
        item["offers"] = {"@type": "Offer", "price": f"{x['price']:.2f}", "priceCurrency": "GBP",
                          "availability": "https://schema.org/InStock", "url": x.get("link") or page_url,
                          "seller": {"@type": "Organization", "name": x.get("shop") or "UK shop"}}
    return item


def ld_script(data):
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def build_home(data, dupes, prices):
    deals = data["deals"]
    page = (DOCS / "index.html").read_text()
    top = deals[0]
    page = replace_block(page, "date", f"Updated {nice_date(data['updated'])}")
    headline = (f"Smell like {gbp(top['designer_price'])}.<br><em>Pay {gbp(top['price'])}.</em>" if top.get("designer_price")
                else f"Today's most-loved dupe.<br><em>Just {gbp(top['price'])}.</em>")
    page = replace_block(page, "headline", headline)
    page = replace_block(page, "dotd", dotd_html(top))
    page = replace_block(page, "deals", "".join(card_html(x, i) for i, x in enumerate(deals[1:], 2)))
    page = replace_block(page, "note", '<p class="note">Sample deals for this preview.</p>' if data.get("sample") else "")
    page = replace_block(page, "table", table_html(dupes, prices))
    items = []
    for i, x in enumerate(deals, 1):
        d = next((d for d in dupes if d["inspired_by"] == x["inspired_by"] and d["house"] == x["house"]), None)
        url = SITE + (f"dupes/{slug(d)}/" if d else "")
        items.append({"@type": "ListItem", "position": i, "item": product_ld(x, url)})
    ld = {"@context": "https://schema.org", "@type": "ItemList",
          "name": f"Best UK fragrance dupe prices, {nice_date(data['updated'])}", "itemListElement": items}
    page = replace_block(page, "ld", ld_script(ld))
    (DOCS / "index.html").write_text(page)


# ---------- one page per dupe ----------

DUPE_PAGE = """<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<title>{title}</title>
<meta name="description" content="{desc}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="canonical" href="{url}">
<meta property="og:title" content="{title}"><meta property="og:description" content="{desc}"><meta property="og:url" content="{url}">{og_image}
<style>
:root{{color-scheme:light dark;--bg:light-dark(#fffdfb,#160b0f);--ink:light-dark(#22121a,#f6eaee);--soft:light-dark(#6e5a62,#c4adb5);--oud:#4a1426;--saff:#f2a516;--card:light-dark(#fbf1ee,#22121a);--line:light-dark(#efdfda,#3a1d26)}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:17px/1.6 system-ui,sans-serif}}
header{{background:var(--oud);color:#fbeee9;padding:14px max(5vw,16px)}}header a{{color:inherit;font-weight:800;font-size:22px;text-decoration:none}}header i{{color:var(--saff);font-style:normal}}
main{{max-width:760px;margin:0 auto;padding:32px max(5vw,16px) 56px}}
h1{{font-size:clamp(30px,5vw,44px);line-height:1.1;letter-spacing:-.02em;margin:0 0 12px}}h2{{font-size:24px;margin:36px 0 8px}}
.soft{{color:var(--soft)}}.box{{background:var(--card);border-radius:24px;padding:24px;display:grid;grid-template-columns:minmax(0,160px) minmax(0,1fr);gap:24px;align-items:center;margin:24px 0}}
.box img{{width:100%;background:#fff;border-radius:16px;padding:8px}}.big{{font-size:44px;font-weight:800;line-height:1}}
.btn{{display:inline-flex;align-items:center;min-height:50px;padding:0 28px;border-radius:999px;background:var(--saff);color:#22121a;font-weight:800;text-decoration:none;margin-top:14px}}
a:focus-visible{{outline:3px solid var(--saff);outline-offset:3px}}table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line)}}
footer{{font-size:14px;color:var(--soft);border-top:1px solid var(--line);padding:24px max(5vw,16px)}}
@media(max-width:520px){{.box{{grid-template-columns:minmax(0,1fr)}}.box img{{max-width:180px}}}}
</style>
{ld}
</head>
<body>
<header><a href="../../">UK Dupe <i>Deals</i></a></header>
<main>
<p class="soft">Updated {updated}</p>
<h1>{h1}</h1>
<p>{intro} We check UK shops every morning for the cheapest genuine bottle.</p>
{offer}
<h2>{name} at a glance</h2>
<table>
<tr><th>Made by</th><td>{house}</td></tr>
{glance}
<tr><th>Cheapest UK price today</th><td>{today}</td></tr>
</table>
<h2>Get price-drop alerts</h2>
<p>Our free <a href="{telegram}">Telegram channel</a> posts the moment a tracked dupe gets cheaper. You can also follow the <a href="../../feed.xml">RSS feed</a>.</p>
<p><a href="../../#finder">See every dupe we track</a></p>
</main>
<footer><p><b>Ad disclosure:</b> links on this page are affiliate links (#ad). If you buy through them we may earn a small commission, at no extra cost to you.</p>
<p>{house} {name} is not made by, or connected with, any designer brand named. "Often compared to" describes how people describe the scent, not an official link. Prices change often, so check the shop's price before you buy.</p></footer>
</body>
</html>
"""


def build_dupe_pages(dupes, prices, updated):
    out = DOCS / "dupes"
    keep = set()
    for d in dupes:
        s = slug(d)
        keep.add(s)
        url = f"{SITE}dupes/{s}/"
        p = prices.get(d["name"])
        if p:
            off = f" ({p['off_pct']}% off its usual price)" if p.get("off_pct", 0) > 0 else ""
            offer = (f'<div class="box">{pic(p)}<div><div class="soft">Cheapest today at {esc(p.get("shop"))}</div>'
                     f'<div class="big">{gbp(p["price"])}</div><div>{saving(p)}{off}</div>'
                     f'<a class="btn" {link_attrs(p)}>View deal</a> <span class="soft">#ad</span></div></div>')
            today = f'{gbp(p["price"])} at {esc(p.get("shop"))}'
        else:
            offer = '<p class="soft">Not in stock at the UK shops we track today. Join the Telegram channel to hear when it is.</p>'
            today = "Not in stock today"
        named = bool(d.get("designer_price"))
        title = (f"{d['house']} {d['name']}, {like(d)}: best UK price today" if named
                 else f"{d['house']} {d['name']} ({d['inspired_by'].lower()}): best UK price today")
        about = (f"{d['house']} {d['name']} is often compared to {d['inspired_by']} (about {gbp(d['designer_price'])})." if named
                 else f"{d['house']} {d['name']} is an affordable fragrance. Scent style: {d['inspired_by'].lower()}.")
        intro = (f"{esc(d['house'])} {esc(d['name'])} is an independent fragrance often compared to <b>{esc(d['inspired_by'])}</b>, "
                 f"which costs about {gbp(d['designer_price'])}." if named
                 else f"{esc(d['house'])} {esc(d['name'])} is an affordable fragrance. Scent style: {esc(d['inspired_by'].lower())}.")
        glance = (f"<tr><th>Often compared to</th><td>{esc(d['inspired_by'])}</td></tr>"
                  f"<tr><th>Designer price</th><td>about {gbp(d['designer_price'])}</td></tr>" if named
                  else f"<tr><th>Scent style</th><td>{esc(d['inspired_by'])}</td></tr>")
        desc = (about + " "
                + (f"Cheapest genuine UK bottle today: {gbp(p['price'])}." if p else "Checked at UK shops every morning."))
        ld = product_ld({**d, **(p or {}), "name": f"{d['house']} {d['name']}"}, url)
        ld = {"@context": "https://schema.org", **ld}
        page = DUPE_PAGE.format(
            title=esc(title), desc=esc(desc), url=esc(url), h1=esc(title),
            og_image=f'<meta property="og:image" content="{esc(p["image"])}">' if p and p.get("image") else "",
            ld=ld_script(ld), updated=nice_date(updated), house=esc(d["house"]), name=esc(d["name"]),
            intro=intro, glance=glance, offer=offer, today=today,
            telegram=TELEGRAM)
        (out / s).mkdir(parents=True, exist_ok=True)
        (out / s / "index.html").write_text(page)
    # remove pages for dupes that were taken off the list
    if out.exists():
        for old in out.iterdir():
            if old.is_dir() and old.name not in keep:
                for f in old.iterdir():
                    f.unlink()
                old.rmdir()


# ---------- llms.txt, sitemap, RSS ----------

def build_llms(dupes, prices, updated):
    lines = [
        "# UK Dupe Deals",
        "",
        "> Daily UK prices for popular fragrance dupes (affordable perfumes often compared to designer scents).",
        f"> Prices are checked at UK shops every morning. Last updated {updated}. All shop links are affiliate links.",
        "",
        "## Data",
        f"- [Today's cheapest price for every dupe (JSON)]({SITE}prices.json)",
        f"- [Which dupe is compared to which designer scent (JSON)]({SITE}dupes.json)",
        f"- [Today's top 6 deals (JSON)]({SITE}deals.json)",
        f"- [Daily deals RSS feed]({SITE}feed.xml)",
        "",
        "## Dupes we track",
    ]
    for d in sorted(dupes, key=lambda d: d.get("popularity", 999)):
        p = prices.get(d["name"])
        price = f"{gbp(p['price'])} today at {p.get('shop')}" if p else "not in stock today"
        what = (f"often compared to {d['inspired_by']} (about {gbp(d['designer_price'])})" if d.get("designer_price")
                else f"scent style: {d['inspired_by']}")
        lines.append(f"- [{d['house']} {d['name']}]({SITE}dupes/{slug(d)}/): {what}; {price}")
    lines += ["", "## Contact and alerts", f"- [Telegram channel]({TELEGRAM})", ""]
    (DOCS / "llms.txt").write_text("\n".join(lines))


def build_sitemap(dupes, updated):
    urls = [SITE] + [f"{SITE}dupes/{slug(d)}/" for d in dupes]
    body = "".join(f"<url><loc>{esc(u)}</loc><lastmod>{updated}</lastmod></url>" for u in urls)
    (DOCS / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                      f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>\n')


def build_feed(data):
    log = json.loads(FEED_LOG.read_text()) if FEED_LOG.exists() else []
    if not data.get("sample"):
        log = [e for e in log if e["date"] != data["updated"]]
        log.insert(0, {"date": data["updated"], "deals": data["deals"]})
        log = log[:30]
        FEED_LOG.write_text(json.dumps(log, indent=1))
    items = []
    for e in log:
        when = datetime.strptime(e["date"], "%Y-%m-%d").replace(hour=8, tzinfo=timezone.utc)
        lis = "".join(
            f'<li><b>{esc(x["name"])}</b> ({esc(x["house"])}), {like(x)}: '
            f'<b>{gbp(x["price"])}</b>. {saving(x)}. '
            f'<a {link_attrs(x)}>View deal</a> #ad</li>' for x in e["deals"])
        content = (f"<p>Today's cheapest UK prices on the most-loved fragrance dupes.</p><ol>{lis}</ol>"
                   "<p>#ad: links are affiliate links. We may earn a small commission at no extra cost to you.</p>")
        items.append(f"<item><title>{esc('Best dupe prices, ' + nice_date(e['date']))}</title>"
                     f"<link>{SITE}#{e['date']}</link><guid isPermaLink=\"false\">ukdupedeals-{e['date']}</guid>"
                     f"<pubDate>{format_datetime(when)}</pubDate><description>{esc(content)}</description></item>")
    rss = ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>'
           f"<title>UK Dupe Deals</title><link>{SITE}</link><description>The best UK prices on fragrance dupes, every morning.</description>"
           f'<language>en-gb</language><atom:link href="{SITE}feed.xml" rel="self" type="application/rss+xml"/>'
           + "".join(items) + "</channel></rss>\n")
    (DOCS / "feed.xml").write_text(rss)


def build(data, dupes, all_deals=None):
    """data = the contents of docs/deals.json; all_deals = the cheapest listing of every dupe today."""
    all_deals = all_deals if all_deals is not None else data["deals"]
    prices = {}
    for x in all_deals:
        d = next((d for d in dupes if d["inspired_by"] == x["inspired_by"] and d["house"] == x["house"]), None)
        if d:
            # the dupe list is the source of truth for designer prices (a scent style has none)
            x["designer_price"] = d.get("designer_price")
            if not x["designer_price"]:
                x["vs_designer_pct"] = None
            prices[d["name"]] = x
    for x in data["deals"]:
        x.update({k: v for k, v in next((p for p in all_deals if p.get("id") == x.get("id")), {}).items()
                  if k in ("designer_price", "vs_designer_pct")})
    (DOCS / "prices.json").write_text(json.dumps({"updated": data["updated"], "prices": all_deals}, indent=1))
    build_home(data, dupes, prices)
    build_dupe_pages(dupes, prices, data["updated"])
    build_llms(dupes, prices, data["updated"])
    build_sitemap(dupes, data["updated"])
    build_feed(data)


if __name__ == "__main__":
    deals = json.loads((DOCS / "deals.json").read_text())
    dupes = json.loads((ROOT / "data" / "dupes.json").read_text())
    saved = DOCS / "prices.json"
    build(deals, dupes, json.loads(saved.read_text())["prices"] if saved.exists() else None)
    print("Site rebuilt.")
