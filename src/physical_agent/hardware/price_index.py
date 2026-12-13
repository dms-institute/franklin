"""Native, provider-independent price index and exact basket optimizer.

Local data only. Merchant feeds and explicit shopper-approved mappings are
inputs; no implicit SKU equivalence, currency conversion, or checkout.
Prices are in integer minor units. A shipping quote is flat per merchant
for the stated destination, and only valid if the user confirms that model.
"""
from __future__ import annotations

import itertools
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Offer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant: str = Field(min_length=1)
    sku: str = Field(min_length=1)
    title: str = Field(min_length=1)
    url: str
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    destination: str = Field(min_length=1)
    price_minor: int = Field(ge=0)
    pack_size: int = Field(default=1, gt=0)
    stock_packs: int | None = Field(default=None, ge=0)
    checked_at: datetime
    source: str = Field(min_length=1)
    # Explicitly reviewed by the caller against the BOM, not inferred from title.
    part_id: str | None = None
    exact_match_reviewed: bool = False

    @field_validator("url")
    @classmethod
    def public_product_url(cls, value):
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("a direct HTTPS product URL is required")
        return value

    @field_validator("checked_at")
    @classmethod
    def timezone_required(cls, value):
        if value.utcoffset() is None:
            raise ValueError("checked_at must include a timezone")
        return value.astimezone(timezone.utc)


class PriceIndex:
    """Append-only offer observations in a user-owned SQLite file."""

    def __init__(self, path: str | Path):
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS offers "
            "(merchant TEXT, sku TEXT, currency TEXT, destination TEXT, "
            "checked_at TEXT, part_id TEXT, payload TEXT, "
            "PRIMARY KEY (merchant, sku, currency, destination, checked_at, part_id))"
        )

    def close(self):
        self.db.close()

    def record(self, offers: list[Offer]):
        with self.db:
            self.db.executemany(
                "INSERT OR IGNORE INTO offers VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(o.merchant, o.sku, o.currency, o.destination,
                  o.checked_at.isoformat(), o.part_id or "", o.model_dump_json())
                 for o in offers],
            )

    def observations(self) -> list[Offer]:
        return [Offer.model_validate_json(row[0]) for row in self.db.execute(
            "SELECT payload FROM offers ORDER BY checked_at DESC, merchant, sku"
        )]

    def search(self, query: str) -> list[Offer]:
        """Search titles/SKUs of the newest observations, not the open web."""
        tokens = query.casefold().split()
        latest = {}
        for offer in self.observations():
            key = (offer.merchant, offer.sku, offer.currency, offer.destination, offer.part_id)
            latest.setdefault(key, offer)
        return [o for o in latest.values()
                if all(t in f"{o.title} {o.sku}".casefold() for t in tokens)]


def optimize_basket(
    request: dict,
    offers: list[Offer],
    shipping_minor: dict[str, int],
    *,
    currency: str,
    destination: str,
    max_age_hours: int = 24,
    now: datetime | None = None,
    combination_limit: int = 250_000,
) -> dict:
    """Find the minimum known merchandise + flat merchant shipping cost.

    One offer per BOM line; repeated identical BOM IDs are combined. Unknown
    stock/shipping, stale prices, and unreviewed substitutions cannot win.
    No tax estimates are invented. Exceeding the search cap fails explicitly.
    """
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None or max_age_hours <= 0 or combination_limit <= 0:
        raise ValueError("invalid freshness or search bounds")
    if any(type(v) is not int or v < 0 for v in shipping_minor.values()):
        raise ValueError("shipping values must be nonnegative integer minor units")
    needs = {}
    blocked = set()
    for item in request.get("order", []):
        part, qty = item["part_id"], item["quantity"]
        if not part or type(qty) is not int or qty <= 0:
            raise ValueError("invalid BOM line")
        needs[part] = needs.get(part, 0) + qty
        if item.get("supply_warning"):
            blocked.add(part)
    # Newest observation wins even if it is out of stock.
    latest = {}
    for offer in sorted(offers, key=lambda o: o.checked_at, reverse=True):
        key = (offer.merchant, offer.sku, offer.currency, offer.destination, offer.part_id)
        latest.setdefault(key, offer)
    options = []
    missing = []
    for part, qty in sorted(needs.items()):
        choices = []
        for o in latest.values():
            if (part in blocked or o.part_id != part or not o.exact_match_reviewed
                    or o.currency != currency or o.destination != destination
                    or o.checked_at < now - timedelta(hours=max_age_hours)
                    or o.checked_at > now or o.merchant not in shipping_minor):
                continue
            packs = (qty + o.pack_size - 1) // o.pack_size
            if o.stock_packs is not None and o.stock_packs >= packs:
                choices.append((o, packs))
        if choices:
            options.append(choices)
        else:
            missing.append(part)
    count = math.prod(map(len, options))
    if count > combination_limit:
        raise ValueError("basket search exceeds exact-search limit; narrow offers")
    best = None
    for basket in itertools.product(*options):
        sellers = {o.merchant for o, _ in basket}
        # A single SKU may not be independently allocated to multiple BOM lines.
        used = {}
        for o, packs in basket:
            key = (o.merchant, o.sku)
            used[key] = used.get(key, 0) + packs
        if any(used[o.merchant, o.sku] > o.stock_packs for o, _ in basket):
            continue
        merchandise = sum(o.price_minor * packs for o, packs in basket)
        shipping = sum(shipping_minor[s] for s in sellers)
        score = (merchandise + shipping, len(sellers))
        if best is None or score < best[0]:
            best = (score, basket, merchandise, shipping)
    if best is None:
        return {"status": "no_feasible_basket", "purchase_authorized": False}
    _, basket, merchandise, shipping = best
    unresolved = request.get("unresolved", [])
    return {
        "status": "partial" if missing or unresolved or not needs else "complete_purchased_lines",
        "currency": currency, "destination": destination,
        "items": [{"offer": o.model_dump(mode="json"), "packs": packs,
                   "units": packs * o.pack_size, "subtotal_minor": packs * o.price_minor}
                  for o, packs in basket],
        "missing_parts": missing, "unresolved": unresolved,
        "fabricate": request.get("fabricate", []),
        "merchandise_minor": merchandise, "shipping_minor": shipping,
        "known_total_minor": merchandise + shipping, "tax_minor": None,
        "purchase_authorized": False,
        "scope": "Lowest among reviewed fresh offers with known stock and flat shipping; "
                 "excludes tax, fabrication costs and unlisted retailers.",
    }


def load_offers(path: Path) -> list[Offer]:
    return [Offer.model_validate(row) for row in json.loads(path.read_text())]
