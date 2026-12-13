"""Search authorized merchant product feeds without an aggregator.

The operator supplies an approved feed downloaded from a merchant. Product
matching produces candidates, never automatic engineering approvals. A hosted
shopping page cannot fetch arbitrary URLs or write the private price index.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

from .price_index import Offer

MAX_FEED_BYTES = 8_000_000
MAX_ROWS = 50_000
CURRENCIES = {"USD", "CAD", "EUR", "GBP", "AUD", "NZD"}


def _integer(value: str, *, minimum: int) -> int | None:
    if not value or not re.fullmatch(r"[0-9]{1,9}", value):
        return None
    number = int(value)
    return number if number >= minimum else None


def parse_feed(
    raw: bytes, *, merchant: str, allowed_host: str, destination: str,
    observed_at: datetime, delimiter: str = ",",
) -> list[Offer]:
    """Normalize a documented CSV/TSV product feed.

    Required headers: id,title,link,price. Price includes currency (e.g.
    19.95 USD). Optional pack_size and stock_packs must be exact counts.
    Unknown counts are never inferred from an 'in stock' string. Only explicit
    pack sizes are accepted, to avoid treating a four-pack as a single unit.
    """
    if len(raw) > MAX_FEED_BYTES or observed_at.utcoffset() is None:
        raise ValueError("feed too large or observation time is not timezone-aware")
    if not re.fullmatch(r"[A-Z]{2}", destination):
        raise ValueError("destination must be a country code")
    if not re.fullmatch(r"[a-z0-9.-]+", allowed_host) or "." not in allowed_host:
        raise ValueError("invalid approved merchant host")
    if delimiter not in {",", "\t"}:
        raise ValueError("unsupported delimiter")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter=delimiter)
    required = {"id", "title", "link", "price", "pack_size"}
    if not required.issubset(reader.fieldnames or []):
        raise ValueError("feed is missing required headers")
    if len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("duplicate feed headers")
    result = []
    seen = set()
    for count, row in enumerate(reader, 1):
        if count > MAX_ROWS:
            raise ValueError("feed exceeds row limit")
        if None in row or any(row.get(key) is None for key in required):
            raise ValueError(f"malformed feed row {count}")
        sku = row["id"].strip()
        title = row["title"].strip()
        url = row["link"].strip()
        price = row["price"].split()
        pack = _integer(row["pack_size"].strip(), minimum=1)
        if not sku or not title or not pack or len(price) != 2:
            continue
        if len(sku) > 200 or len(title) > 500 or len(url) > 1500:
            continue
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.hostname != allowed_host
                or parsed.username or parsed.password or parsed.port is not None):
            continue
        currency = price[1]
        if currency not in CURRENCIES:
            continue
        try:
            minor = Decimal(price[0]) * 100
            if not minor.is_finite() or minor < 0 or minor != minor.to_integral_value():
                continue
        except (InvalidOperation, ValueError):
            continue
        if minor > 10**12:
            continue
        key = (sku, currency)
        if key in seen:
            raise ValueError(f"ambiguous duplicate SKU in feed: {sku}")
        seen.add(key)
        stock = _integer((row.get("stock_packs") or "").strip(), minimum=0)
        availability = (row.get("availability") or "").strip().casefold().replace(" ", "_")
        if availability in {"out_of_stock", "sold_out", "discontinued"}:
            stock = 0
        result.append(Offer(
            merchant=merchant, sku=sku, title=title, url=url, currency=currency,
            destination=destination, price_minor=int(minor), pack_size=pack,
            stock_packs=stock, checked_at=observed_at.astimezone(timezone.utc),
            source="authorized_merchant_feed", exact_match_reviewed=False,
        ))
    return result


def read_feed(path: Path, **kwargs) -> list[Offer]:
    with path.open("rb") as handle:
        return parse_feed(handle.read(MAX_FEED_BYTES + 1), **kwargs)


def _tokens(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", value.casefold()))


def discover_candidates(request: dict, offers: list[Offer], *, limit: int = 8) -> dict:
    """Rank candidates using exact SKU and token evidence; never assert equivalence."""
    if not 1 <= limit <= 30:
        raise ValueError("limit must be between 1 and 30")
    order = request.get("order", [])
    if not isinstance(order, list) or len(order) > 500:
        raise ValueError("invalid or oversized BOM")
    latest = {}
    for offer in sorted(offers, key=lambda item: item.checked_at, reverse=True):
        key = (offer.merchant, offer.sku, offer.currency, offer.destination)
        latest.setdefault(key, offer)
    results = []
    for line in order:
        part_id = line["part_id"]
        label = str(line.get("sku") or line.get("order_as") or line.get("designation") or part_id)
        tokens = _tokens(label)
        if not tokens:
            results.append({"part_id": part_id, "query": label, "candidates": []})
            continue
        scored = []
        for offer in latest.values():
            if line.get("sku") and offer.sku != line["sku"]:
                continue
            words = _tokens(f"{offer.title} {offer.sku}")
            overlap = tokens & words
            if not line.get("sku") and len(overlap) < min(2, len(tokens)):
                continue
            # Explicitly recognize a full SKU as a strong clue; it is not
            # compatibility evidence (variants and revisions still matter).
            sku_words = _tokens(offer.sku)
            exact_sku = bool(sku_words and sku_words.issubset(tokens))
            coverage = len(overlap) / len(tokens)
            score = (int(exact_sku), coverage, len(overlap))
            scored.append((score, offer, sorted(overlap)))
        scored.sort(key=lambda item: (
            -item[0][0], -item[0][1], -item[0][2],
            item[1].merchant, item[1].sku, item[1].currency, item[1].destination,
        ))
        results.append({
            "part_id": part_id, "query": label, "supply_warning": line.get("supply_warning"),
            "candidates": [
                {"offer": o.model_dump(mode="json"), "matched_tokens": words,
                 "status": "requires_review"}
                for _, o, words in scored[:limit]
            ],
        })
    return {"status": "candidate_discovery", "scope": "Indexed authorized feeds and imported offers only",
            "purchase_authorized": False, "lines": results,
            "unresolved": request.get("unresolved", []), "fabricate": request.get("fabricate", [])}
