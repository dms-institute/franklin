"""Local Franklin price comparison CLI: import, search, history, fetch, optimize."""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from .merchant_feed import discover_candidates, read_feed
from .merchant_offers import fetch_page
from .price_index import PriceIndex, load_offers, optimize_basket


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("franklin-prices.sqlite3"))
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import", help="Import normalized merchant or reviewed AI offers")
    imp.add_argument("file", type=Path)
    feed = sub.add_parser("import-feed", help="Import an authorized merchant CSV/TSV product feed")
    feed.add_argument("file", type=Path)
    feed.add_argument("--merchant", required=True)
    feed.add_argument("--allowed-host", required=True)
    feed.add_argument("--destination", required=True)
    feed.add_argument("--observed-at", required=True, type=datetime.fromisoformat)
    feed.add_argument("--tsv", action="store_true")
    feed.add_argument("--merchant-permission", action="store_true", required=True)
    discover = sub.add_parser("discover", help="Find indexed candidates for each BOM line")
    discover.add_argument("request", type=Path)
    discover.add_argument("--limit", type=int, default=8)
    search = sub.add_parser("search")
    search.add_argument("query")
    sub.add_parser("history")
    fetch = sub.add_parser("fetch", help="Explicit single merchant product page lookup")
    fetch.add_argument("url")
    fetch.add_argument("--allowed-host", required=True)
    fetch.add_argument("--merchant", required=True)
    fetch.add_argument("--destination", required=True)
    fetch.add_argument("--merchant-permission", action="store_true", required=True)
    opt = sub.add_parser("optimize")
    opt.add_argument("request", type=Path)
    opt.add_argument("shipping", type=Path, help="Confirmed flat shipping per merchant in minor units")
    opt.add_argument("--currency", required=True)
    opt.add_argument("--destination", required=True)
    opt.add_argument("--max-age-hours", type=int, default=24)
    args = parser.parse_args()
    db = PriceIndex(args.db)
    try:
        if args.command == "import":
            rows = load_offers(args.file)
            db.record(rows)
            result = {"observations_submitted": len(rows)}
        elif args.command == "import-feed":
            rows = read_feed(args.file, merchant=args.merchant, allowed_host=args.allowed_host,
                             destination=args.destination, observed_at=args.observed_at,
                             delimiter="\t" if args.tsv else ",")
            db.record(rows)
            result = {"observations_submitted": len(rows), "status": "candidates_only"}
        elif args.command == "discover":
            request = json.loads(args.request.read_text())
            if "procurement" in request:
                request = request["procurement"]
            if "request" in request:
                request = request["request"]
            result = discover_candidates(request, db.observations(), limit=args.limit)
        elif args.command == "fetch":
            rows = fetch_page(args.url, allowed_host=args.allowed_host,
                              merchant=args.merchant, destination=args.destination)
            db.record(rows)
            result = [row.model_dump(mode="json") for row in rows]
        elif args.command in {"history", "search"}:
            rows = db.observations() if args.command == "history" else db.search(args.query)
            result = [row.model_dump(mode="json") for row in rows]
        else:
            request = json.loads(args.request.read_text())
            if "request" in request:
                request = request["request"]
            result = optimize_basket(request, db.observations(), json.loads(args.shipping.read_text()),
                                     currency=args.currency, destination=args.destination,
                                     max_age_hours=args.max_age_hours)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    main()
