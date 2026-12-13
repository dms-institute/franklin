"""Read structured product offers from merchant-authorized public pages.

Used by the local procurement CLI, never as a public server-side URL fetcher.
No bulk crawling, login, CAPTCHA bypass, cart access, or checkout. A candidate
is not an exact BOM match until explicitly reviewed.
"""
from __future__ import annotations

import json
import re
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from .price_index import Offer

USER_AGENT = "FranklinProcurement/1.0"
MAX_BYTES = 2_000_000


class _StructuredProducts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_script = False
        self.buffer = []
        self.documents = []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("type") == "application/ld+json":
            self.in_script = True
            self.buffer = []

    def handle_data(self, data):
        if self.in_script:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.in_script:
            self.in_script = False
            try:
                self.documents.append(json.loads("".join(self.buffer)))
            except ValueError:
                pass


def _nodes(value):
    if isinstance(value, list):
        for item in value:
            yield from _nodes(item)
    elif isinstance(value, dict):
        yield value
        for key in ("@graph", "mainEntity", "hasVariant"):
            yield from _nodes(value.get(key))


def _is_type(node, name):
    types = node.get("@type", [])
    return name in ([types] if isinstance(types, str) else types)


def parse_product_page(html, url, *, merchant, destination, now=None):
    """Extract candidate offers only; unknown pack size/stock stays unverified."""
    parser = _StructuredProducts()
    parser.feed(html)
    now = now or datetime.now(timezone.utc)
    result = []
    for node in _nodes(parser.documents):
        if not _is_type(node, "Product"):
            continue
        raw_offers = node.get("offers", [])
        for raw in raw_offers if isinstance(raw_offers, list) else [raw_offers]:
            if not isinstance(raw, dict) or not _is_type(raw, "Offer"):
                continue
            currency = raw.get("priceCurrency")
            # This initial adapter supports currencies with two minor decimals.
            if currency not in {"USD", "CAD", "EUR", "GBP", "AUD", "NZD"}:
                continue
            sku = raw.get("sku") or node.get("sku") or node.get("mpn")
            title = node.get("name")
            if not sku or not title:
                continue
            try:
                price = Decimal(str(raw.get("price"))) * 100
                if not price.is_finite() or price < 0 or price != price.to_integral_value():
                    continue
            except (InvalidOperation, ValueError):
                continue
            # Same-merchant direct links only. Explicit stock counts are rare.
            direct = urljoin(url, str(raw.get("url") or node.get("url") or url))
            if urlsplit(direct).hostname != urlsplit(url).hostname:
                direct = url
            availability = str(raw.get("availability", "")).rsplit("/", 1)[-1]
            stock = 0 if availability in {"OutOfStock", "SoldOut", "Discontinued"} else None
            inventory = raw.get("inventoryLevel")
            if availability == "InStock" and isinstance(inventory, dict):
                value = inventory.get("value")
                if type(value) is int and value >= 0:
                    stock = value
            result.append(Offer(
                merchant=merchant, sku=str(sku), title=str(title), url=direct,
                currency=currency, destination=destination, price_minor=int(price),
                stock_packs=stock, checked_at=now, source="merchant_json_ld",
                exact_match_reviewed=False,
            ))
    return result


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("redirect refused; use the canonical merchant URL")


def fetch_page(url, *, allowed_host, merchant, destination):
    """Local, explicit, one-page lookup with conservative robots checks.

    The operator is responsible for merchant permission and terms. No
    arbitrary user URL is accepted by a hosted endpoint.
    """
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname != allowed_host
            or parsed.username or parsed.password or parsed.port is not None
            or not re.fullmatch(r"[a-zA-Z0-9.-]+", allowed_host)
            or "." not in allowed_host):
        raise ValueError("URL must be HTTPS on the explicitly approved merchant host")
    opener = urllib.request.build_opener(_NoRedirect())
    def read(target):
        req = urllib.request.Request(target, headers={"User-Agent": USER_AGENT})
        with opener.open(req, timeout=12) as response:
            content = response.read(MAX_BYTES + 1)
            if len(content) > MAX_BYTES:
                raise ValueError("merchant response too large")
            return content.decode("utf-8", errors="replace")

    # Fail closed if robots cannot be retrieved or if directives use wildcard
    # semantics the standard-library parser cannot fully interpret.
    robots_text = read(f"https://{allowed_host}/robots.txt")
    if any(("*" in line.split(":", 1)[-1] or "$" in line.split(":", 1)[-1])
           for line in robots_text.splitlines()
           if line.lower().startswith(("allow:", "disallow:"))):
        raise ValueError("merchant robots directives need manual review; import a feed instead")
    robots = RobotFileParser()
    robots.parse(robots_text.splitlines())
    if not robots.can_fetch(USER_AGENT, url):
        raise ValueError("merchant robots policy disallows this lookup")
    return parse_product_page(read(url), url, merchant=merchant, destination=destination)
