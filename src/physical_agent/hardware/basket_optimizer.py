"""Multi-seller procurement basket optimizer and staged fulfillment rehearsal.

Implements DMSI-Implementation.md Procurement, Optimizer & Shop requirements
while strictly honoring AGENTS.md Invariant 8 (never executes purchases;
exports cart requests with explicit checkout approval only).
"""

from __future__ import annotations

import itertools
import math
from typing import Literal

from pydantic import BaseModel, Field


class FeedOffer(BaseModel):
    merchant: str
    sku: str
    part_id: str
    feed_kind: Literal["fastener", "electronics", "other"] = "fastener"
    pack_size: int = Field(gt=0)
    pack_price_usd: float = Field(ge=0.0)
    currency: str = "USD"
    fetched_at_epoch: float
    in_stock: bool = True
    lead_time_days: int = Field(default=3, ge=0)
    shipping_usd: float | None = Field(default=None, ge=0.0)
    tax_rate: float | None = Field(default=None, ge=0.0, le=0.5)
    fee_usd: float = Field(default=0.0, ge=0.0)
    discount_usd: float = Field(default=0.0, ge=0.0)
    private_quote: bool = False


class FeedAuditReport(BaseModel):
    usable_offers: list[FeedOffer]
    stale_skus: list[str]
    duplicate_skus: list[str]
    excluded_private_skus: list[str]
    out_of_stock_skus: list[str]


class BasketLine(BaseModel):
    part_id: str
    required_qty: int
    merchant: str
    sku: str
    pack_size: int
    packs_ordered: int
    delivered_qty: int
    line_subtotal_usd: float
    lead_time_days: int


class BasketSolution(BaseModel):
    objective: Literal["cheapest_complete", "earliest_complete"]
    lines: list[BasketLine]
    merchants: list[str]
    merchandise_subtotal_usd: float
    shipping_total_usd: float | None
    tax_total_usd: float | None
    fees_total_usd: float
    discounts_total_usd: float
    delivered_total_usd: float | None
    max_lead_time_days: int
    firm_delivered_quote: bool
    missing_charge_fields: list[str]
    checkout_executed: bool = False
    requires_explicit_checkout_approval: bool = True


class BasketComparisonReport(BaseModel):
    complete: bool
    missing_parts: list[str]
    cheapest_complete: BasketSolution | None = None
    earliest_complete: BasketSolution | None = None
    combinations_evaluated: int = 0
    checkout_executed: bool = False


class RehearsalEvent(BaseModel):
    action: Literal["reserve", "cancel", "return"]
    order_ref: str
    quantity: int
    charged_usd: float = 0.0
    status: str


class StagedFulfillmentRehearsal(BaseModel):
    order_ref: str
    design_revision: str
    material: str
    quantity: int = Field(gt=0)
    lead_time_days: int = Field(ge=0)
    state: Literal["draft", "reserved", "cancelled", "returned"] = "draft"
    charged_usd: float = 0.0
    events: list[RehearsalEvent] = Field(default_factory=list)

    def reserve(self) -> None:
        self.state = "reserved"
        self.events.append(
            RehearsalEvent(
                action="reserve",
                order_ref=self.order_ref,
                quantity=self.quantity,
                charged_usd=0.0,
                status="reserved_without_payment",
            )
        )

    def cancel(self) -> None:
        if self.state != "reserved":
            raise ValueError("Can only cancel a reserved staged order.")
        self.state = "cancelled"
        self.events.append(
            RehearsalEvent(
                action="cancel",
                order_ref=self.order_ref,
                quantity=self.quantity,
                charged_usd=0.0,
                status="cancelled_no_charge",
            )
        )

    def rehearse_return(self) -> None:
        if self.state != "reserved":
            raise ValueError("Can only rehearse return on a reserved staged order.")
        self.state = "returned"
        self.events.append(
            RehearsalEvent(
                action="return",
                order_ref=self.order_ref,
                quantity=self.quantity,
                charged_usd=0.0,
                status="returned_no_charge",
            )
        )


def audit_feed_offers(
    offers: list[FeedOffer],
    *,
    now_epoch: float,
    max_age_hours: float = 24.0,
    public_export: bool = True,
) -> FeedAuditReport:
    """Detect stale, duplicate, out-of-stock, and private offers."""
    seen: set[tuple[str, str]] = set()
    usable: list[FeedOffer] = []
    stale: list[str] = []
    dups: list[str] = []
    priv: list[str] = []
    oos: list[str] = []
    max_age_sec = max_age_hours * 3600.0

    for o in offers:
        if public_export and o.private_quote:
            priv.append(o.sku)
            continue
        key = (o.merchant, o.sku)
        if key in seen:
            dups.append(o.sku)
            continue
        seen.add(key)
        if not o.in_stock:
            oos.append(o.sku)
            continue
        if (now_epoch - o.fetched_at_epoch) > max_age_sec:
            stale.append(o.sku)
            continue
        usable.append(o)

    return FeedAuditReport(
        usable_offers=usable,
        stale_skus=stale,
        duplicate_skus=dups,
        excluded_private_skus=priv,
        out_of_stock_skus=oos,
    )


def _score_assignment(
    objective: Literal["cheapest_complete", "earliest_complete"],
    requirements: dict[str, int],
    chosen: tuple[FeedOffer, ...],
) -> BasketSolution:
    lines: list[BasketLine] = []
    seller_subtotals: dict[str, float] = {}
    seller_offers: dict[str, FeedOffer] = {}
    max_lead = 0

    for (part_id, req_qty), offer in zip(requirements.items(), chosen, strict=True):
        packs = int(math.ceil(req_qty / offer.pack_size))
        sub = round(packs * offer.pack_price_usd, 4)
        lines.append(
            BasketLine(
                part_id=part_id,
                required_qty=req_qty,
                merchant=offer.merchant,
                sku=offer.sku,
                pack_size=offer.pack_size,
                packs_ordered=packs,
                delivered_qty=packs * offer.pack_size,
                line_subtotal_usd=sub,
                lead_time_days=offer.lead_time_days,
            )
        )
        seller_subtotals[offer.merchant] = round(seller_subtotals.get(offer.merchant, 0.0) + sub, 4)
        seller_offers.setdefault(offer.merchant, offer)
        max_lead = max(max_lead, offer.lead_time_days)

    merch_total = round(sum(seller_subtotals.values()), 4)
    missing_fields: list[str] = []
    shipping_total = 0.0
    tax_total = 0.0
    fees_total = 0.0
    discounts_total = 0.0

    for merchant, sample_offer in seller_offers.items():
        if sample_offer.shipping_usd is None:
            missing_fields.append(f"{merchant}:shipping_usd")
        else:
            shipping_total += sample_offer.shipping_usd
        if sample_offer.tax_rate is None:
            missing_fields.append(f"{merchant}:tax_rate")
        else:
            tax_total += seller_subtotals[merchant] * sample_offer.tax_rate
        fees_total += sample_offer.fee_usd
        discounts_total += sample_offer.discount_usd

    firm = len(missing_fields) == 0
    ship_out = (
        round(shipping_total, 4) if not any(":shipping_usd" in m for m in missing_fields) else None
    )
    tax_out = round(tax_total, 4) if not any(":tax_rate" in m for m in missing_fields) else None
    delivered = (
        round(merch_total + shipping_total + tax_total + fees_total - discounts_total, 4)
        if firm
        else None
    )

    return BasketSolution(
        objective=objective,
        lines=lines,
        merchants=sorted(seller_offers.keys()),
        merchandise_subtotal_usd=merch_total,
        shipping_total_usd=ship_out,
        tax_total_usd=tax_out,
        fees_total_usd=round(fees_total, 4),
        discounts_total_usd=round(discounts_total, 4),
        delivered_total_usd=delivered,
        max_lead_time_days=max_lead,
        firm_delivered_quote=firm,
        missing_charge_fields=missing_fields,
        checkout_executed=False,
        requires_explicit_checkout_approval=True,
    )


def optimize_baskets(
    requirements: dict[str, int],
    offers: list[FeedOffer],
    *,
    now_epoch: float,
    max_age_hours: float = 24.0,
    public_export: bool = True,
) -> BasketComparisonReport:
    """Compare cheapest-complete vs earliest-complete baskets by exact enumeration."""
    audit = audit_feed_offers(
        offers, now_epoch=now_epoch, max_age_hours=max_age_hours, public_export=public_export
    )
    by_part: dict[str, list[FeedOffer]] = {p: [] for p in requirements}
    for o in audit.usable_offers:
        if o.part_id in by_part:
            by_part[o.part_id].append(o)

    missing_parts = [p for p, lst in by_part.items() if not lst]
    if missing_parts:
        return BasketComparisonReport(
            complete=False,
            missing_parts=missing_parts,
            combinations_evaluated=0,
            checkout_executed=False,
        )

    part_order = list(requirements.keys())
    ordered_reqs = {p: requirements[p] for p in part_order}
    combos = list(itertools.product(*(by_part[p] for p in part_order)))

    scored = [_score_assignment("cheapest_complete", ordered_reqs, c) for c in combos]

    def _cost_key(sol: BasketSolution) -> tuple[int, float, int]:
        # Prefer firm quotes first, then lowest delivered or merchandise cost
        est = (
            sol.delivered_total_usd
            if sol.delivered_total_usd is not None
            else sol.merchandise_subtotal_usd
        )
        return (0 if sol.firm_delivered_quote else 1, est, sol.max_lead_time_days)

    def _lead_key(sol: BasketSolution) -> tuple[int, int, float]:
        est = (
            sol.delivered_total_usd
            if sol.delivered_total_usd is not None
            else sol.merchandise_subtotal_usd
        )
        return (sol.max_lead_time_days, 0 if sol.firm_delivered_quote else 1, est)

    cheapest = min(scored, key=_cost_key).model_copy(update={"objective": "cheapest_complete"})
    earliest = min(scored, key=_lead_key).model_copy(update={"objective": "earliest_complete"})

    return BasketComparisonReport(
        complete=True,
        missing_parts=[],
        cheapest_complete=cheapest,
        earliest_complete=earliest,
        combinations_evaluated=len(combos),
        checkout_executed=False,
    )
