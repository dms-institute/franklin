from datetime import datetime, timezone

import pytest

from physical_agent.hardware.merchant_feed import discover_candidates, parse_feed

NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)
HEADER = "id,title,link,price,pack_size,stock_packs,availability\n"


def parse(body):
    return parse_feed((HEADER + body).encode(), merchant="Example", allowed_host="shop.example",
                      destination="US", observed_at=NOW)


def test_feed_normalizes_prices_and_preserves_unknown_stock():
    rows = parse("M1504,1504 2300KV motor,https://shop.example/products/m,6.99 USD,1,,in_stock\n"
                 "P4,Gemfan 4023,https://shop.example/products/p,3.99 USD,4,8,in_stock\n"
                 "P5,Gemfan 4024,https://shop.example/products/q,3.99 USD,4,8,out_of_stock\n")
    assert [o.price_minor for o in rows] == [699, 399, 399]
    assert [o.pack_size for o in rows] == [1, 4, 4]
    assert [o.stock_packs for o in rows] == [None, 8, 0]
    assert not any(o.exact_match_reviewed for o in rows)


def test_feed_rejects_ambiguous_duplicate_variant():
    line = "M1504,1504 2300KV motor,https://shop.example/products/m,6.99 USD,1,5,in_stock\n"
    with pytest.raises(ValueError, match="duplicate"):
        parse(line + line)


def test_feed_skips_missing_pack_and_external_link():
    rows = parse("M1,Motor,https://shop.example/products/m,6.99 USD,,5,in_stock\n"
                 "M2,Motor,https://other.example/products/m,6.99 USD,1,5,in_stock\n")
    assert rows == []


def test_discovery_maps_candidates_but_never_approves():
    offers = parse("M1504,1504 2300KV motor,https://shop.example/products/m,6.99 USD,1,5,in_stock\n"
                   "M2207,2207 2400KV motor,https://shop.example/products/n,8.99 USD,1,5,in_stock\n")
    result = discover_candidates({"order": [{"part_id": "motor", "order_as": "1504 2300KV motor"},
                                            {"part_id": "gps", "order_as": "GPS compass"}]}, offers)
    assert result["purchase_authorized"] is False
    assert result["lines"][0]["candidates"][0]["offer"]["sku"] == "M1504"
    assert result["lines"][0]["candidates"][0]["status"] == "requires_review"
    assert result["lines"][1]["candidates"] == []
