"""UK Dupe Deals bot.

Modes:
  python bot/bot.py test   -> posts one test message to the Telegram channel
  python bot/bot.py post   -> like daily, but posts all of today's six even if no price dropped
  python bot/bot.py site   -> like daily, but only updates the website (no Telegram posts)
  python bot/bot.py daily  -> reads the Awin product feed, finds the six best dupe deals,
                              writes docs/deals.json for the website and posts them to Telegram

Settings come from environment variables (GitHub secrets), never from this file:
  TELEGRAM_BOT_TOKEN  the token BotFather gave you
  TELEGRAM_CHAT_ID    the channel, e.g. @ukdupedeals
  AWIN_FEED_URL       the download link of your Awin "Create-a-Feed" product feed (CSV)
Only the Python standard library is used, so there is nothing to install.
"""
import csv
import html
import gzip
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DUPES = ROOT / "data" / "dupes.json"
HISTORY = ROOT / "data" / "price_history.json"
SITE_DEALS = ROOT / "docs" / "deals.json"
SITE_CATALOG = ROOT / "docs" / "catalog.json"
TOP_N = 6


def env(name, required=True):
    value = os.environ.get(name, "").strip()
    if required and not value:
        sys.exit(f"Missing setting {name}. Add it under GitHub > Settings > Secrets and variables > Actions.")
    return value


def telegram(method, payload):
    token = env("TELEGRAM_BOT_TOKEN")
    data = urllib.parse.urlencode(payload).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            # Never print the URL: it contains the token.
            sys.exit(f"Telegram refused {method}: {e.code} {e.read().decode(errors='replace')}")
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if attempt == 3:
                sys.exit(f"Could not reach Telegram after 4 tries: {getattr(e, 'reason', e)}")
            time.sleep(5 * (attempt + 1))  # network blip: wait and try again


def money(v):
    return f"£{v:,.2f}".replace(".00", "")


def num(v):
    try:
        return float(str(v).replace("£", "").replace(",", "").strip())
    except ValueError:
        return 0.0


def load_feed(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        raw = r.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig", errors="replace"))))


def first(row, *keys):
    for k in keys:
        if row.get(k):
            return row[k].strip()
    return ""


# Only full bottles of perfume: skip deodorants, oils, minis, sets and so on.
NOT_PERFUME = ("deodorant", "deo ", "body spray", "body mist", "hair mist", "roll-on", "roll on", "oil",
               "attar", "sample", "tester", "travel", "mini", "gift set", "set ", "bundle", "lotion",
               "shower", "candle", "bakhoor", "diffuser", "air freshener", "car ")
IS_PERFUME = ("edp", "edt", "eau de parfum", "eau de toilette", "parfum", "perfume", "extrait")


def is_full_bottle(name):
    n = f" {name} "
    if any(w in n for w in NOT_PERFUME) or not any(w in n for w in IS_PERFUME):
        return False
    ml = [int(x) for x in __import__("re").findall(r"(\d+)\s*ml", n)]
    return not ml or max(ml) >= 50


HOUSES = ("lattafa", "armaf", "afnan", "rasasi", "al haramain", "maison alhambra", "fragrance world",
          "ard al zaafaran", "zara", "paris corner", "french avenue", "emir", "al wataniah", "khadlaj")


def other_house(name, house):
    """True if the product is clearly made by a different house than the dupe we know."""
    return any(h in name for h in HOUSES if h != house.lower())


def find_deals(rows, dupes, history):
    """Match feed products to known dupes and work out each one's saving."""
    best = {}
    for row in rows:
        name = first(row, "product_name").lower()
        if not name or first(row, "in_stock") in ("0", "no", "false"):
            continue
        if not is_full_bottle(name):
            continue
        # site shows £ prices: skip shops that price in euros or other currencies
        cur = first(row, "currency").upper()
        if cur and cur != "GBP":
            continue
        for d in dupes:
            if (not any(m in name for m in d["match"]) or any(x in name for x in d.get("exclude", []))
                    or other_house(name, d["house"])):
                continue
            price = num(first(row, "search_price", "store_price", "display_price"))
            was = num(first(row, "product_price_old", "rrp_price", "base_price"))
            pid = first(row, "aw_product_id", "merchant_product_id") or name
            seen = history.get(pid, {})
            usual = max(was, seen.get("high", 0))
            if price <= 0:
                continue
            if usual <= price:
                usual = price
            deal = {
                "id": pid,
                "popularity": d.get("popularity", 999),
                "name": first(row, "product_name"),
                "house": d["house"],
                "inspired_by": d["inspired_by"],
                "designer_price": d["designer_price"],
                "price": round(price, 2),
                "was": round(usual, 2),
                "off_pct": round((usual - price) / usual * 100),
                "vs_designer_pct": round((1 - price / d["designer_price"]) * 100),
                "shop": first(row, "merchant_name"),
                "link": first(row, "aw_deep_link", "merchant_deep_link"),
                "image": first(row, "merchant_image_url", "aw_image_url", "large_image"),
            }
            deal["new"] = pid not in history
            deal["dropped"] = bool(seen) and price < seen.get("last", price)
            history[pid] = {"high": max(usual, seen.get("high", 0)), "last": price, "seen": str(date.today())}
            key = d["name"]
            # keep the cheapest listing of each dupe
            if key not in best or deal["price"] < best[key]["price"]:
                best[key] = deal
            break
    # rank: most popular dupe first (see "popularity" in data/dupes.json); each one links to its cheapest listing
    return sorted(best.values(), key=lambda x: x["popularity"])[:TOP_N]


# Houses known for dupes / inspired-by scents. Search only lists these (plus anything whose
# description says "inspired by ..."), so genuine designer bottles at full price don't show up.
DUPE_HOUSES = HOUSES + ("alhambra", "dumont", "milestone", "gulf orchid", "nabeel", "asdaaf", "orientica",
                        "riiffs", "le falcone", "pendora", "zimaya", "camara", "fa paris", "ahmed al maghribi",
                        "arabiyat", "my perfumes", "otoori", "surrati", "swiss arabian", "ajmal", "al rehab",
                        "rayhaan", "jo milano", "dua fragrances", "alexandria fragrances", "zakat",
                        "maison asrar", "sapil", "adyan", "anfar", "khalis", "vitesse", "ard al zafaraan",
                        "ard al-zaafaran", "al-rehab", "bujairami", "louis cardin", "rue broca", "reef ")
# Shops that sell almost only Arabian / inspired-by scents: any perfume of theirs is searchable, even
# from a house we haven't listed (their clothes and wallets are not).
DUPE_SHOPS = ("opulensi",)
SCENT_WORDS = IS_PERFUME + ("extrait", "concentrated oil", "roll on", "roll-on")
DESIGNERS = ("tom ford", "xerjoff", "creed", "dior", "chanel", "kilian", "francis kurkdjian", "ysl", "saint laurent",
             "armani", "versace", "paco rabanne", "rabanne", "jo malone", "parfums de marly", "initio", "byredo",
             "le labo", "gucci", "prada", "valentino", "carolina herrera", "mugler", "lancome", "lancôme", "givenchy",
             "hermes", "hermès", "burberry", "dolce", "viktor", "montale", "mancera", "amouage", "roja", "clive christian",
             "nishane", "louis vuitton", "bvlgari", "guerlain", "narciso", "hugo boss", "calvin klein", "marc jacobs",
             "tiziana terenzi", "kayali", "ariana grande", "sol de janeiro", "juliette has a gun", "baccarat", "maison margiela",
             "diptyque", "jean paul gaultier", "lacoste", "issey miyake", "kenzo", "estee lauder", "estée lauder", "azzaro", "bogart", "boucheron", "chloe", "chloé")
INSPIRED = __import__("re").compile(r"(?:inspired by|similar to|alternative to|reminiscent of|dupe of|impression of)\s+([^.;:!?\n<]{3,60})", __import__("re").I)


def build_catalog(rows):
    """Every in-stock product priced in pounds, for the site's search box: [name, price, shop, link, inspired-by]."""
    best = {}
    for row in rows:
        name = first(row, "product_name")
        if not name or first(row, "in_stock") in ("0", "no", "false"):
            continue
        cur = first(row, "currency").upper()
        if cur and cur != "GBP":
            continue
        price = num(first(row, "search_price", "store_price", "display_price"))
        link = first(row, "aw_deep_link", "merchant_deep_link")
        if price <= 0 or not link:
            continue
        text = " ".join(first(row, k) for k in ("description", "product_short_description", "specifications", "keywords"))
        m = INSPIRED.search(html.unescape(text))
        insp = m.group(1).strip(" ,-") if m else ""
        hay = (name + " " + first(row, "brand_name")).lower()
        dupe_house = any(h in hay for h in DUPE_HOUSES)
        shop = first(row, "merchant_name")
        dupe_shop = (any(s in shop.lower() for s in DUPE_SHOPS) and any(w in name.lower() for w in SCENT_WORDS))
        if not any(d in insp.lower() for d in DESIGNERS):
            insp = ""  # only keep "inspired by" text that names a designer scent
        if not insp and not dupe_house and not dupe_shop:
            continue  # a designer original or something else, not a dupe
        if not dupe_house and any(d in hay for d in DESIGNERS):
            continue  # the designer's own product (e.g. a Tom Ford body spray), not a dupe
        key = (name.lower(), shop)
        if key not in best or price < best[key][1]:
            best[key] = [name, round(price, 2), shop, link, insp]
    return sorted(best.values(), key=lambda x: x[1])


def post_deals(deals):
    chat = env("TELEGRAM_CHAT_ID")
    today = date.today().strftime("%A %-d %B")
    head = (f"🔥 <b>Today's best prices on the most-loved dupes</b> · {today}\n"
            "We compare UK shops every morning for the cheapest genuine bottle.\n#ad: links are affiliate links.")
    telegram("sendMessage", {"chat_id": chat, "text": head, "parse_mode": "HTML"})
    for i, d in enumerate(deals, 1):
        d = {k: html.escape(v) if isinstance(v, str) and k != "image" else v for k, v in d.items()}
        text = (
            f"<b>{i}. {d['name']}</b> ({d['house']})\n"
            f"Inspired by {d['inspired_by']}\n"
            f"💷 <b>{money(d['price'])}</b>"
            + (f" <s>{money(d['was'])}</s> ({d['off_pct']}% off)" if d["off_pct"] > 0 else "")
            + f"\n🏷 {d['vs_designer_pct']}% less than the designer (about {money(d['designer_price'])})\n"
            f"🛒 {d['shop']}\n"
            f"👉 <a href=\"{d['link']}\">View deal</a> #ad"
        )
        if d.get("image"):
            telegram("sendPhoto", {"chat_id": chat, "photo": d["image"], "caption": text, "parse_mode": "HTML"})
        else:
            telegram("sendMessage", {"chat_id": chat, "text": text, "parse_mode": "HTML"})
        time.sleep(2)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "daily"
    if mode == "site":  # refresh the website only, post nothing
        os.environ["POST_TO_TELEGRAM"] = "0"
    if mode == "test":
        telegram("sendMessage", {
            "chat_id": env("TELEGRAM_CHAT_ID"),
            "text": "✅ UK Dupe Deals bot is connected. Daily fragrance dupe deals are coming soon!",
        })
        print("Test message sent.")
        return
    dupes = json.loads(DUPES.read_text())
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else {}
    rows = load_feed(env("AWIN_FEED_URL"))
    print(f"Feed rows: {len(rows)}")
    deals = find_deals(rows, dupes, history)
    print(f"Deals found: {len(deals)}")
    HISTORY.write_text(json.dumps(history, indent=1, sort_keys=True))
    if not deals:
        print("No matching dupes in the feed today; website and channel left as they are.")
        return
    SITE_DEALS.write_text(json.dumps({"updated": str(date.today()), "sample": False, "deals": deals}, indent=1))
    (ROOT / "docs" / "dupes.json").write_text(json.dumps(dupes, indent=1))
    catalog = build_catalog(rows)
    SITE_CATALOG.write_text(json.dumps({"updated": str(date.today()), "items": catalog}, separators=(",", ":"), ensure_ascii=False))
    print(f"Search catalogue: {len(catalog)} products")
    fresh = deals if mode == "post" else [d for d in deals if d["new"] or d["dropped"]]
    print(f"New or cheaper than last time: {len(fresh)}")
    if fresh and os.environ.get("POST_TO_TELEGRAM", "1") == "1":
        post_deals(fresh)


if __name__ == "__main__":
    main()
