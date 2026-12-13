from datetime import datetime, timedelta, timezone
import json

from physical_agent.hardware.merchant_offers import parse_product_page
from physical_agent.hardware.price_index import Offer, PriceIndex, optimize_basket

NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)


def offer(part, seller, price, *, age=0, stock=5, pack=1, reviewed=True):
    return Offer(merchant=seller, sku=part, title=part, part_id=part,
                 url=f"https://{seller}.example/products/{part}", currency="USD",
                 destination="US", price_minor=price, stock_packs=stock, pack_size=pack,
                 checked_at=NOW-timedelta(hours=age), source="fixture",
                 exact_match_reviewed=reviewed)


def test_optimizer_prefers_combined_shipping_and_pack_sizes(tmp_path):
    request = {"order": [{"part_id": "motor", "quantity": 4},
                         {"part_id": "gps", "quantity": 1}]}
    offers = [offer("motor", "a", 100, pack=2),
              offer("gps", "b", 100), offer("gps", "a", 150)]
    index = PriceIndex(tmp_path / "prices.sqlite")
    try:
        index.record(offers)
        index.record(offers)
        assert len(index.observations()) == 3
        assert len(index.search("gps")) == 2
        result = optimize_basket(request, index.observations(), {"a": 100, "b": 100},
                                 currency="USD", destination="US", now=NOW)
        assert result["status"] == "complete_purchased_lines"
        assert result["known_total_minor"] == 450
        assert {i["offer"]["merchant"] for i in result["items"]} == {"a"}
        assert result["tax_minor"] is None
        assert result["purchase_authorized"] is False
    finally:
        index.close()


def test_unknown_stale_or_unreviewed_cannot_win():
    request = {"order": [{"part_id": "motor", "quantity": 4}]}
    offers = [offer("motor", "a", 100, age=1),
              offer("motor", "a", 100, stock=0),
              offer("motor", "b", 1, age=48),
              offer("motor", "c", 1, reviewed=False),
              offer("motor", "d", 1, stock=None)]
    result = optimize_basket(request, offers, dict.fromkeys("abcd", 0),
                             currency="USD", destination="US", now=NOW)
    assert result["status"] == "partial"
    assert result["missing_parts"] == ["motor"]


def test_structured_product_data_is_candidate_not_reviewed():
    data = {"@type": "Product", "name": "Motor", "sku": "M1",
            "offers": {"@type": "Offer", "price": "7.99", "priceCurrency": "USD",
                       "availability": "https://schema.org/InStock"}}
    html = '<script type="application/ld+json">' + json.dumps(data) + '</script>'
    rows = parse_product_page(html, "https://a.example/products/motor",
                              merchant="a", destination="US", now=NOW)
    assert rows[0].price_minor == 799
    assert rows[0].stock_packs is None
    assert not rows[0].exact_match_reviewed
