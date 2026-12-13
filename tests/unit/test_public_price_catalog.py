from datetime import datetime, timedelta, timezone
import json

import pytest

from physical_agent.hardware.price_index import Offer
from physical_agent.hardware.public_price_catalog import make_snapshot, price_panel

NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)


def sample(**overrides):
    row = dict(merchant="Example", sku="motor-1", title="Motor <script>alert(1)</script>",
               url="https://merchant.example/products/motor", currency="USD",
               destination="US", price_minor=800, pack_size=1, stock_packs=None,
               checked_at=NOW-timedelta(days=2), source="private operator note",
               part_id="private-bom-123", exact_match_reviewed=True)
    row.update(overrides)
    return Offer(**row)


def test_public_snapshot_strips_private_fields_and_escapes_html(tmp_path):
    snapshot = make_snapshot([sample()])
    encoded = json.dumps(snapshot)
    assert "private operator" not in encoded and "private-bom" not in encoded
    assert "exact_match_reviewed" not in encoded
    path = tmp_path / "catalog.json"
    path.write_text(encoded)
    panel = price_panel(path, "motor", now=NOW)
    assert "&lt;script&gt;" in panel and "<script>" not in panel
    assert "USD 8.00" in panel and "stale" in panel and "Unknown" in panel
    assert "https://merchant.example/products/motor" in panel
    assert "No matching" in price_panel(path, "gps", now=NOW)


@pytest.mark.parametrize("overrides", [
    {"destination": "US 20872"},
    {"url": "https://merchant.example/product?token=private"},
    {"url": "https://127.0.0.1/product"},
])
def test_public_snapshot_refuses_private_destination_or_url(overrides):
    with pytest.raises(ValueError):
        make_snapshot([sample(**overrides)])


def test_catalog_is_opt_in_and_fail_closed(tmp_path):
    assert "No public price catalog configured" in price_panel(None)
    assert "unavailable" in price_panel(tmp_path / "absent.json")


def test_standalone_catalog_only_renders_projected_offers(tmp_path):
    import runpy
    from pathlib import Path

    render = runpy.run_path(str(Path(__file__).parents[2] / "scripts/public-shopping.py"))["render"]
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(make_snapshot([sample()])))
    page = render(path)
    assert "private-bom" not in page and "private operator" not in page
    assert "&lt;script&gt;" in page and "View retailer" in page
    assert "action='/shopping'" not in page
    path.write_text(json.dumps(make_snapshot([])))
    with pytest.raises(ValueError):
        render(path)


def test_static_catalog_rechecks_age_without_republishing(tmp_path):
    import runpy
    from pathlib import Path

    render = runpy.run_path(str(Path(__file__).parents[2] / "scripts/public-shopping.py"))["render"]
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(make_snapshot([sample()])))
    page = render(path)
    assert "setInterval(markStale,60000)" in page
    assert " (stale)" in page
