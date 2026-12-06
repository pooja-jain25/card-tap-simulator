"""Fetch recent fintech and crypto headlines from public RSS feeds and write news.json.

Runs in GitHub Actions on a schedule (see .github/workflows/news.yml).
Uses only the Python standard library. A feed that fails is skipped, and
news.json is left unchanged if every feed fails.
"""
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

FEEDS = {
    "fintech": [
        ("Finextra", "https://www.finextra.com/rss/headlines.aspx"),
        ("PYMNTS", "https://www.pymnts.com/feed/"),
        ("Payments Dive", "https://www.paymentsdive.com/feeds/news/"),
    ],
    "crypto": [
        ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
        ("The Block", "https://www.theblock.co/rss.xml"),
        ("Cointelegraph", "https://cointelegraph.com/rss"),
        ("Decrypt", "https://decrypt.co/feed"),
    ],
}
PER_CATEGORY = 10
PER_SOURCE = 3          # keep any one site from filling the list
SKIP_URL_PARTS = ("/event-info/", "/events/", "/webinar")  # event listings, not news

# Topics, checked in order: an item gets the first topic whose keywords appear in its title.
# An item that matches no topic for its tab is left out, so each tab stays on-subject.
TOPICS = {
    "crypto": [
        ("Stablecoins", ["stablecoin", "stablecoins", "usdc", "usdt", "tether", "circle", "pyusd", "rlusd", "genius act", "tokenized deposit", "tokenized deposits"]),
        ("Crypto payments", ["card", "cards", "payment", "payments", "pay", "visa", "mastercard", "merchant", "merchants", "checkout", "remittance", "remittances", "cross-border", "settlement", "wallet", "wallets", "paypal", "stripe", "bridge"]),
        ("Regulation", ["sec", "cftc", "occ", "fincen", "regulator", "regulators", "regulation", "regulatory", "law", "bill", "senate", "congress", "license", "charter", "ban", "sanctions", "compliance", "trust bank", "mica"]),
        ("Infrastructure", ["exchange", "exchanges", "custody", "blockchain", "layer 2", "solana", "ethereum", "upgrade", "tokenization", "tokenized", "bank", "banks"]),
    ],
    "fintech": [
        ("Payments", ["payment", "payments", "pay", "card", "cards", "debit", "credit card", "visa", "mastercard", "amex", "american express", "fednow", "rtp", "checkout", "merchant", "merchants", "cross-border", "remittance", "wallet", "wallets", "bnpl", "interchange", "acquirer", "stripe", "adyen", "paypal", "square", "block"]),
        ("Banking", ["bank", "banks", "banking", "hsbc", "jpmorgan", "chase", "citi", "citigroup", "wells fargo", "goldman", "barclays", "santander", "neobank", "deposits", "lending", "lender", "loan", "loans", "credit union"]),
        ("Stablecoins & crypto", ["stablecoin", "stablecoins", "crypto", "bitcoin", "tokenized", "tokenization", "blockchain"]),
        ("Regulation", ["cfpb", "occ", "fdic", "regulator", "regulators", "regulation", "regulatory", "open banking", "compliance"]),
    ],
}


def topic_for(category, title):
    text = title.lower()
    for name, words in TOPICS[category]:
        for w in words:
            if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text):
                return name
    return None
ATOM = "{http://www.w3.org/2005/Atom}"


def parse_date(text):
    if not text:
        return None
    text = text.strip()
    try:
        return parsedate_to_datetime(text)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def fetch(source, url):
    req = urllib.request.Request(url, headers={"User-Agent": "card-tap-simulator-news/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        root = ET.fromstring(resp.read())
    items = []
    for it in root.iter("item"):  # RSS 2.0
        items.append((it.findtext("title"), it.findtext("link"), it.findtext("pubDate")))
    for it in root.iter(f"{ATOM}entry"):  # Atom
        link = it.find(f"{ATOM}link")
        items.append((it.findtext(f"{ATOM}title"), link.get("href") if link is not None else None,
                      it.findtext(f"{ATOM}updated") or it.findtext(f"{ATOM}published")))
    now = datetime.now(timezone.utc)
    out = []
    for title, link, date in items:
        d = parse_date(date)
        if not (title and link and d):
            continue
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        link = link.strip()
        # Skip future-dated items (event listings) and anything that isn't a news article.
        if d > now + timedelta(days=1) or any(part in link for part in SKIP_URL_PARTS):
            continue
        if not link.startswith(("http://", "https://")):
            continue
        out.append({"date": d, "title": " ".join(title.split()), "source": source, "url": link})
    return out


def main():
    result = {"updated": datetime.now(timezone.utc).date().isoformat()}
    any_ok = False
    for cat, feeds in FEEDS.items():
        collected = []
        for source, url in feeds:
            try:
                collected.extend(fetch(source, url))
                any_ok = True
            except Exception as e:  # keep going if one feed is down
                print(f"skip {source}: {e}", file=sys.stderr)
        seen, per_source, items = set(), {}, []
        for n in sorted(collected, key=lambda x: x["date"], reverse=True):
            key = n["title"].lower()
            if key in seen or per_source.get(n["source"], 0) >= PER_SOURCE:
                continue
            topic = topic_for(cat, n["title"])
            if topic is None:
                continue
            n = {**n, "topic": topic}
            seen.add(key)
            per_source[n["source"]] = per_source.get(n["source"], 0) + 1
            items.append({**n, "date": n["date"].date().isoformat()})
        result[cat] = items[:PER_CATEGORY]
    if not any_ok:
        print("every feed failed; leaving news.json unchanged", file=sys.stderr)
        return
    with open("news.json", "w") as f:
        json.dump(result, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
