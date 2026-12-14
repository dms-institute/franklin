from __future__ import annotations

import pytest

from physical_agent.hardware.basket_optimizer import (
    FeedOffer,
    StagedFulfillmentRehearsal,
    audit_feed_offers,
    optimize_baskets,
)

NOW = 1_700_000_000.0


def test_feed_audit_filters_stale_duplicates_and_private_quotes():
    offers = [
        FeedOffer(
            merchant="FastCo",
            sku="M4-10",
            part_id="m4",
            pack_size=10,
            pack_price_usd=2.0,
            fetched_at_epoch=NOW - 100,
        ),
        FeedOffer(
            merchant="FastCo",
            sku="M4-10",
            part_id="m4",
            pack_size=10,
            pack_price_usd=2.0,
            fetched_at_epoch=NOW - 100,
        ),
        FeedOffer(
            merchant="OldCo",
            sku="M4-OLD",
            part_id="m4",
            pack_size=10,
            pack_price_usd=1.0,
            fetched_at_epoch=NOW - 100_000,
        ),
        FeedOffer(
            merchant="SecretCo",
            sku="M4-PRIV",
            part_id="m4",
            pack_size=10,
            pack_price_usd=0.5,
            fetched_at_epoch=NOW - 10,
            private_quote=True,
        ),
    ]
    audit = audit_feed_offers(offers, now_epoch=NOW, max_age_hours=24.0, public_export=True)
    assert len(audit.usable_offers) == 1
    assert audit.duplicate_skus == ["M4-10"]
    assert audit.stale_skus == ["M4-OLD"]
    assert audit.excluded_private_skus == ["M4-PRIV"]


def test_basket_optimizer_rounds_packs_adds_shipping_once_per_seller_and_compares():
    offers = [
        # Single slow cheap seller with both parts (shipping charged ONCE = $6)
        FeedOffer(
            merchant="BulkMart",
            sku="B-M4",
            part_id="m4_screw",
            pack_size=10,
            pack_price_usd=2.0,
            fetched_at_epoch=NOW,
            lead_time_days=7,
            shipping_usd=6.0,
            tax_rate=0.05,
        ),
        FeedOffer(
            merchant="BulkMart",
            sku="B-INS",
            part_id="brass_insert",
            pack_size=5,
            pack_price_usd=3.0,
            fetched_at_epoch=NOW,
            lead_time_days=7,
            shipping_usd=6.0,
            tax_rate=0.05,
        ),
        # Fast expensive seller (1 day lead)
        FeedOffer(
            merchant="NextDay",
            sku="N-M4",
            part_id="m4_screw",
            pack_size=10,
            pack_price_usd=4.0,
            fetched_at_epoch=NOW,
            lead_time_days=1,
            shipping_usd=12.0,
            tax_rate=0.05,
        ),
        FeedOffer(
            merchant="NextDay",
            sku="N-INS",
            part_id="brass_insert",
            pack_size=5,
            pack_price_usd=5.0,
            fetched_at_epoch=NOW,
            lead_time_days=1,
            shipping_usd=12.0,
            tax_rate=0.05,
        ),
    ]
    # Need 12 screws (2 packs of 10 = 20) and 6 inserts (2 packs of 5 = 10)
    res = optimize_baskets({"m4_screw": 12, "brass_insert": 6}, offers, now_epoch=NOW)
    assert res.complete is True
    assert res.checkout_executed is False
    assert res.cheapest_complete is not None
    assert res.earliest_complete is not None

    # Cheapest: BulkMart -> 2*$2 + 2*$3 = $10 merch + $6 shipping (once!) + $0.50 tax = $16.50
    assert res.cheapest_complete.merchants == ["BulkMart"]
    assert res.cheapest_complete.shipping_total_usd == pytest.approx(6.0)
    assert res.cheapest_complete.delivered_total_usd == pytest.approx(16.50)
    assert res.cheapest_complete.firm_delivered_quote is True
    assert res.cheapest_complete.requires_explicit_checkout_approval is True

    # Earliest: NextDay (1 day)
    assert res.earliest_complete.merchants == ["NextDay"]
    assert res.earliest_complete.max_lead_time_days == 1


def test_unknown_shipping_prevents_firm_delivered_quote():
    offers = [
        FeedOffer(
            merchant="MysteryShip",
            sku="X1",
            part_id="m4",
            pack_size=10,
            pack_price_usd=2.0,
            fetched_at_epoch=NOW,
            shipping_usd=None,
            tax_rate=0.08,
        ),
    ]
    res = optimize_baskets({"m4": 5}, offers, now_epoch=NOW)
    assert res.complete is True
    assert res.cheapest_complete is not None
    assert res.cheapest_complete.firm_delivered_quote is False
    assert res.cheapest_complete.delivered_total_usd is None
    assert "MysteryShip:shipping_usd" in res.cheapest_complete.missing_charge_fields


def test_staged_fulfillment_rehearsal_never_charges():
    r = StagedFulfillmentRehearsal(
        order_ref="stage-001",
        design_revision="rev_b2",
        material="PETG",
        quantity=2,
        lead_time_days=3,
    )
    r.reserve()
    r.rehearse_return()
    assert r.state == "returned"
    assert r.charged_usd == 0.0
    assert len(r.events) == 2
