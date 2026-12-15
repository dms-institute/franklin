"""Local Franklin price comparison CLI: import, search, history, fetch, optimize."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from .merchant_feed import discover_candidates, read_feed
from .merchant_offers import fetch_page
from .price_index import PriceIndex, load_offers, optimize_basket


def refresh(index, sources, fetcher=fetch_page):
    """Refresh operator-approved product pages, retaining prior history on failure."""
    if not isinstance(sources, list) or not 1 <= len(sources) <= 50:
        raise ValueError("expected 1–50 authorized page entries")
    for source in sources:
        if set(source) != {"merchant", "allowed_host", "destination", "url", "sku", "permission"}:
            raise ValueError("invalid refresh source")
        if source["permission"] is not True or not source["sku"]:
            raise ValueError("each source needs permission and an exact SKU")
    failures = []
    recorded = 0
    for source in sources:
        try:
            rows = fetcher(source["url"], allowed_host=source["allowed_host"],
                           merchant=source["merchant"], destination=source["destination"])
            matches = [row for row in rows if row.sku == source["sku"]]
            if len(matches) != 1:
                raise ValueError("missing or ambiguous product variant")
            index.record(matches)
            recorded += 1
        except (OSError, ValueError, TimeoutError) as exc:
            failures.append({"sku": source["sku"], "error": type(exc).__name__})
    return {"submitted": recorded, "failures": failures, "purchase_authorized": False}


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
    update = sub.add_parser("refresh", help="Refresh a local list of explicitly authorized product pages")
    update.add_argument("sources", type=Path)
    opt = sub.add_parser("optimize")
    opt.add_argument("request", type=Path)
    opt.add_argument("shipping", type=Path, help="Confirmed flat shipping per merchant in minor units")
    opt.add_argument("--terms", type=Path, help="Confirmed delivery terms by merchant")
    opt.add_argument("--max-delivery-days", type=int)
    opt.add_argument("--currency", required=True)
    opt.add_argument("--destination", required=True)
    opt.add_argument("--max-age-hours", type=int, default=24)
    trade = sub.add_parser("trade", help="Compare complete supplied candidate budgets")
    trade.add_argument("contract", type=Path)
    campaign = sub.add_parser("campaign", help="Rank engineering candidates and reviewed price baskets together")
    campaign.add_argument("plan", type=Path)
    mode = campaign.add_mutually_exclusive_group(required=True)
    mode.add_argument("--episode", type=Path, help="Existing hashed engineering episode")
    mode.add_argument("--engineering-contract", type=Path, help="Run the existing gated engineering harness")
    campaign.add_argument("--workspace", type=Path, help="Explicit local workspace for a new engineering episode")
    args = parser.parse_args()
    if args.command == "trade":
        from .system_trade import compare_systems
        result = compare_systems(json.loads(args.contract.read_text()))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    db = PriceIndex(args.db)
    try:
        if args.command == "campaign":
            from .system_trade_campaign import rank_campaign
            plan = json.loads(args.plan.read_text())
            if args.episode:
                episode = json.loads(args.episode.read_text())
            else:
                if args.workspace is None:
                    parser.error("--engineering-contract requires --workspace")
                from .engineering_harness import run_engineering_episode
                contract = json.loads(args.engineering_contract.read_text())
                if contract.get("save_document_id") or contract.get("max_candidates") is not None:
                    parser.error("campaign requires all candidates and must not adopt a saved document")
                episode = run_engineering_episode(contract=contract, workspace=args.workspace,
                                                  save_transcript=False)
            result = rank_campaign(plan, episode, db.observations(), now=datetime.now(timezone.utc))
        elif args.command == "refresh":
            result = refresh(db, json.loads(args.sources.read_text()))
        elif args.command == "import":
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
            request = request.get("procurement", request)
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
            request = request.get("procurement", request)
            if "request" in request:
                request = request["request"]
            result = optimize_basket(request, db.observations(), json.loads(args.shipping.read_text()),
                                     currency=args.currency, destination=args.destination,
                                     max_age_hours=args.max_age_hours,
                                     delivery_terms=json.loads(args.terms.read_text()) if args.terms else None,
                                     max_delivery_days=args.max_delivery_days)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if args.command == "refresh" and result["failures"]:
            raise SystemExit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
