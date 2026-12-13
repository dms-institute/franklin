"""Explicitly approved public price snapshots, separate from private price history.

The public shopping page reads only this projected dataset. It never opens
the operator's SQLite database, fetches arbitrary URLs or exposes BOM mappings.
"""
from __future__ import annotations

import argparse
import html
import ipaddress
import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .price_index import Offer

SCHEMA = "franklin.public-price-catalog.v1"
MAX_BYTES = 2_000_000
MAX_OFFERS = 5000
TWO_DECIMAL_CURRENCIES = frozenset({"USD", "CAD", "EUR", "GBP", "AUD", "NZD"})


class PublicOffer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant: str = Field(min_length=1, max_length=150)
    sku: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=500)
    url: str = Field(max_length=1500)
    currency: str
    country: str = Field(pattern=r"^[A-Z]{2}$")
    price_minor: int = Field(ge=0)
    pack_size: int = Field(gt=0)
    stock_packs: int | None = Field(default=None, ge=0)
    checked_at: datetime

    @field_validator("url")
    @classmethod
    def public_link(cls, value):
        u = urlsplit(value)
        host = u.hostname or ""
        if (u.scheme != "https" or not re.fullmatch(r"[a-z0-9.-]+", host)
                or "." not in host or u.username or u.password
                or u.port is not None or u.query or u.fragment):
            raise ValueError("public links must be canonical HTTPS merchant pages without query strings")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError("literal IP links are not permitted")
        if host.endswith((".local", ".internal", ".localhost", ".test")):
            raise ValueError("private hostname")
        return value

    @field_validator("currency")
    @classmethod
    def supported_currency(cls, value):
        if value not in TWO_DECIMAL_CURRENCIES:
            raise ValueError("unsupported currency minor-unit convention")
        return value

    @field_validator("checked_at")
    @classmethod
    def aware_time(cls, value):
        if value.utcoffset() is None:
            raise ValueError("observation time must be timezone-aware")
        return value.astimezone(timezone.utc)


def make_snapshot(approved: list[Offer]) -> dict:
    """Project explicitly selected, reviewed-for-publication records only.

    A country-level destination is required. Free-text source notes, BOM IDs,
    compatibility reviews and any private metadata are not exported.
    """
    if len(approved) > MAX_OFFERS:
        raise ValueError("too many public offers")
    latest = {}
    for offer in sorted(approved, key=lambda row: row.checked_at, reverse=True):
        row = PublicOffer(
            merchant=offer.merchant, sku=offer.sku, title=offer.title, url=offer.url,
            currency=offer.currency, country=offer.destination,
            price_minor=offer.price_minor, pack_size=offer.pack_size,
            stock_packs=offer.stock_packs, checked_at=offer.checked_at,
        )
        latest.setdefault((row.merchant, row.sku, row.country, row.currency), row)
    return {"schema": SCHEMA, "offers": [r.model_dump(mode="json") for r in latest.values()]}


def load_snapshot(path: Path) -> list[PublicOffer]:
    with path.open("rb") as handle:
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("public catalog exceeds size limit")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise ValueError("unsupported public catalog")
    rows = data.get("offers")
    if not isinstance(rows, list) or len(rows) > MAX_OFFERS:
        raise ValueError("invalid public offer list")
    return [PublicOffer.model_validate(row) for row in rows]


def price_panel(path: str | Path | None, query: str = "", *, now=None) -> str:
    """Render bounded, escaped read-only product search; no outbound requests."""
    query = query[:200]
    esc = lambda value: html.escape(str(value), quote=True)
    form = (
        "<h2>Franklin price index</h2>"
        "<p>Compare recorded merchant offers by product name or SKU. "
        "Prices are observations, not live quotes or compatibility approvals.</p>"
        "<form action='/shopping' method='get'><label for='price-search'>Product or SKU</label> "
        f"<input id='price-search' name='q' maxlength='200' value='{esc(query)}'> "
        "<button type='submit'>Search prices</button></form>"
    )
    if path is None:
        return form + "<p>No public price catalog configured.</p>"
    try:
        rows = load_snapshot(Path(path))
    except (OSError, ValueError, TypeError):
        return form + "<p>Public price catalog unavailable.</p>"
    words = query.casefold().split()
    rows = [r for r in rows if all(w in f"{r.title} {r.sku} {r.merchant}".casefold() for w in words)]
    rows.sort(key=lambda r: (r.currency, r.country, Decimal(r.price_minor) / r.pack_size, r.merchant, r.sku))
    now = now or datetime.now(timezone.utc)
    if not rows:
        return form + "<p>No matching recorded offers.</p>"
    parts = [form, f"<p>{len(rows)} matching offers; showing up to 100. "
             "Compare only within the same currency and country; shipping and tax excluded.</p>",
             "<table><thead><tr><th>Product</th><th>Merchant</th><th>Pack price</th>"
             "<th>Stock</th><th>Observed (UTC)</th><th>Purchase link</th></tr></thead><tbody>"]
    for row in rows[:100]:
        stale = not (now - timedelta(hours=24) <= row.checked_at <= now)
        stock = "Unknown" if row.stock_packs is None else f"{row.stock_packs} packs"
        price = f"{row.currency} {Decimal(row.price_minor) / 100:.2f} / {row.pack_size}"
        stamp = row.checked_at.strftime("%Y-%m-%d %H:%M") + (" (stale)" if stale else "")
        parts.append(
            f"<tr><td>{esc(row.title)}<br><small>{esc(row.sku)}</small></td>"
            f"<td>{esc(row.merchant)} ({esc(row.country)})</td><td>{esc(price)}</td>"
            f"<td>{esc(stock)}</td><td>{esc(stamp)}</td>"
            f"<td><a href='{esc(row.url)}' target='_blank' rel='noopener noreferrer'>View retailer</a></td></tr>"
        )
    parts.append("</tbody></table>")
    return "".join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("approved", type=Path, help="Explicitly selected public-safe normalized offers JSON")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = json.loads(args.approved.read_text())
    snapshot = make_snapshot([Offer.model_validate(row) for row in data])
    args.output.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
