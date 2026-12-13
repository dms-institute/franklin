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


def test_delivered_cost_terms_deadline_and_sku():
    import pytest
    lines = {"order": [{"part_id": "m", "quantity": 2, "sku": "m"}]}
    offers = [offer("m", "a", 500), offer("m", "b", 495),
              offer("m", "a", 1).model_copy(update={"sku": "m2"})]
    terms = {"a": dict(tax_bps=750, shipping_taxable=True, delivery_days=4,
                       discount_minor=100, discount_threshold_minor=1000,
                       free_shipping_threshold_minor=900),
             "b": dict(tax_bps=500, shipping_taxable=False, delivery_days=2)}
    def run(**kw):
        return optimize_basket(lines, offers, {"a": 100, "b": 50}, currency="USD",
                               destination="US", now=NOW, delivery_terms=terms, **kw)
    result = run()
    assert (result["known_total_minor"], result["tax_minor"], result["delivery_days"]) == (968, 68, 4)
    assert run(max_delivery_days=2)["known_total_minor"] == 1090
    assert run(max_delivery_days=1)["missing_parts"] == ["m"]
    terms["b"]["tax_bps"] = -1
    with pytest.raises(ValueError):
        run()


def test_new_feed_observation_invalidates_older_reviewed_stock():
    old = offer("m", "a", 500, age=2)
    new = offer("m", "a", 490, stock=0, reviewed=False).model_copy(update={"part_id": None})
    result = optimize_basket({"order": [{"part_id": "m", "quantity": 1}]}, [old, new],
                             {"a": 0}, currency="USD", destination="US", now=NOW)
    assert result["missing_parts"] == ["m"]


def test_refresh_requires_permission_and_exact_variant(tmp_path):
    import pytest
    from physical_agent.hardware.procurement_cli import refresh
    index = PriceIndex(tmp_path / "index.db")
    item = offer("m", "a", 10, reviewed=False)
    source = dict(merchant="a", destination="US", allowed_host="a.example",
                  url=item.url, sku="m", permission=True)
    try:
        with pytest.raises(ValueError):
            refresh(index, [source, dict(source, permission=False)], lambda *a, **k: pytest.fail())
        result = refresh(index, [source, dict(source, sku="m2")], lambda *a, **k: [item])
        assert result["submitted"] == 1 and result["failures"][0]["sku"] == "m2"
        assert index.observations() == [item]
    finally:
        index.close()
