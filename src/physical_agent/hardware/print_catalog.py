"""Franklin Print searchable catalog, fit/failure logs, stale media checks,
and offline Hardware Collections (Roadmap Ch. 07 & Ch. 08).

Keeps evidence stages strictly separated (`concept` < `simulation` <
`physical_prototype` < `independent_reproduction` < `field_use`), flags
obsolete media/guides whenever `revision_sha256` changes, and packages
resumable offline field collections without safety-critical parts.
"""

from __future__ import annotations

import hashlib
import json
from typing import Literal
from urllib.parse import urlencode

from pydantic import BaseModel, Field

EvidenceStage = Literal[
    "concept",
    "simulation",
    "physical_prototype",
    "independent_reproduction",
    "field_use",
]

EVIDENCE_RANK: dict[EvidenceStage, int] = {
    "concept": 0,
    "simulation": 1,
    "physical_prototype": 2,
    "independent_reproduction": 3,
    "field_use": 4,
}

SkillLevel = Literal["beginner", "intermediate", "advanced"]
ChannelKind = Literal["download", "kit", "finished_part", "custom_design"]


class FitAttemptRecord(BaseModel):
    builder_id: str
    revision_sha256: str
    reserved_dim_name: str
    target_mm: float
    measured_mm: float
    tolerance_mm: float = Field(gt=0)
    passed: bool
    scrap_g: float = Field(default=0.0, ge=0.0)
    failure_reason: str | None = None
    independent: bool = True


class LinkedMediaAsset(BaseModel):
    asset_id: str
    kind: Literal["video", "guide", "view_3d"]
    revision_sha256: str
    uri: str
    size_mb: float = Field(default=0.0, ge=0.0)


class OfferChannel(BaseModel):
    channel: ChannelKind
    price_usd: float | None = Field(default=None, ge=0.0)
    direct_cost_usd: float | None = Field(default=None, ge=0.0)
    lead_time_days: int | None = Field(default=None, ge=0)
    available: bool = True

    @property
    def contribution_usd(self) -> float | None:
        if self.price_usd is None or self.direct_cost_usd is None:
            return None
        return round(self.price_usd - self.direct_cost_usd, 4)


class CatalogDesignEntry(BaseModel):
    design_id: str
    title: str
    category: str
    compatible_variants: list[str] = Field(default_factory=list)
    required_tools: list[str] = Field(default_factory=list)
    skill_level: SkillLevel = "beginner"
    license_spdx: str = "Apache-2.0"
    revision_sha256: str
    evidence_stage: EvidenceStage = "concept"
    safety_critical: bool = False
    source_mb: float = Field(default=5.0, ge=0.0)
    guide_mb: float = Field(default=2.0, ge=0.0)
    video_mb: float = Field(default=30.0, ge=0.0)
    offers: list[OfferChannel] = Field(default_factory=list)
    fit_attempts: list[FitAttemptRecord] = Field(default_factory=list)
    media: list[LinkedMediaAsset] = Field(default_factory=list)


class CatalogSearchResult(BaseModel):
    entries: list[CatalogDesignEntry]
    total: int
    share_query_url: str
    requires_login: bool = False


class ReproductionSummary(BaseModel):
    design_id: str
    revision_sha256: str
    total_attempts: int
    independent_attempts: int
    independent_passes: int
    independent_success_rate: float | None
    failure_reasons: list[str]
    total_scrap_g: float
    physical_validation: bool


class OfflineCollectionBundle(BaseModel):
    collection_id: str
    title: str
    include_video: bool
    included_design_ids: list[str]
    excluded_safety_critical_ids: list[str]
    total_mb: float
    estimated_download_minutes: float
    bandwidth_mbps: float
    resumable_chunks: list[dict[str, object]]
    manifest_sha256: str
    requires_login: bool = False


def detect_stale_media(entry: CatalogDesignEntry) -> list[LinkedMediaAsset]:
    """Return any guide/video/view asset whose revision hash lags the current geometry."""
    return [m for m in entry.media if m.revision_sha256 != entry.revision_sha256]


def reproduction_summary(entry: CatalogDesignEntry) -> ReproductionSummary:
    """Summarize physical fit attempts and independent reproduction rate honestly."""
    rev_attempts = [a for a in entry.fit_attempts if a.revision_sha256 == entry.revision_sha256]
    indep = [a for a in rev_attempts if a.independent]
    indep_pass = [a for a in indep if a.passed]
    rate = round(len(indep_pass) / len(indep), 4) if indep else None
    reasons = [a.failure_reason for a in rev_attempts if not a.passed and a.failure_reason]
    scrap = round(sum(a.scrap_g for a in rev_attempts), 3)
    return ReproductionSummary(
        design_id=entry.design_id,
        revision_sha256=entry.revision_sha256,
        total_attempts=len(rev_attempts),
        independent_attempts=len(indep),
        independent_passes=len(indep_pass),
        independent_success_rate=rate,
        failure_reasons=reasons,
        total_scrap_g=scrap,
        physical_validation=len(indep_pass) > 0,
    )


def search_catalog(
    entries: list[CatalogDesignEntry],
    *,
    query: str | None = None,
    category: str | None = None,
    compatibility: str | None = None,
    tool: str | None = None,
    skill: SkillLevel | None = None,
    max_price_usd: float | None = None,
    min_evidence_stage: EvidenceStage | None = None,
    exclude_safety_critical: bool = False,
) -> CatalogSearchResult:
    """Filter catalog entries and return a shareable URL that opens without login."""
    out: list[CatalogDesignEntry] = []
    q_low = (query or "").strip().lower()
    cat_low = (category or "").strip().lower()
    comp_low = (compatibility or "").strip().lower()
    tool_low = (tool or "").strip().lower()
    min_rank = EVIDENCE_RANK[min_evidence_stage] if min_evidence_stage else 0

    for e in entries:
        if exclude_safety_critical and e.safety_critical:
            continue
        if q_low and q_low not in e.title.lower() and q_low not in e.design_id.lower():
            continue
        if cat_low and e.category.lower() != cat_low:
            continue
        if comp_low and not any(comp_low in v.lower() for v in e.compatible_variants):
            continue
        if tool_low and not any(tool_low in t.lower() for t in e.required_tools):
            continue
        if skill and e.skill_level != skill:
            continue
        if EVIDENCE_RANK[e.evidence_stage] < min_rank:
            continue
        if max_price_usd is not None:
            prices = [o.price_usd for o in e.offers if o.available and o.price_usd is not None]
            if not prices or min(prices) > max_price_usd:
                continue
        out.append(e)

    params: dict[str, str] = {}
    if query:
        params["q"] = query
    if category:
        params["category"] = category
    if compatibility:
        params["compat"] = compatibility
    if tool:
        params["tool"] = tool
    if skill:
        params["skill"] = skill
    if max_price_usd is not None:
        params["max_price"] = str(max_price_usd)
    if min_evidence_stage:
        params["min_evidence"] = min_evidence_stage
    if exclude_safety_critical:
        params["safe_only"] = "1"

    qs = urlencode(params)
    url = f"/print/catalog?{qs}" if qs else "/print/catalog"
    return CatalogSearchResult(
        entries=out, total=len(out), share_query_url=url, requires_login=False
    )


def build_offline_collection(
    collection_id: str,
    title: str,
    entries: list[CatalogDesignEntry],
    *,
    include_video: bool = False,
    bandwidth_mbps: float = 1.0,
) -> OfflineCollectionBundle:
    """Package a resumable offline field collection excluding safety-critical items."""
    if bandwidth_mbps <= 0:
        raise ValueError("bandwidth_mbps must be positive")

    included: list[CatalogDesignEntry] = []
    excluded_ids: list[str] = []
    for e in entries:
        if e.safety_critical:
            excluded_ids.append(e.design_id)
        else:
            included.append(e)

    total_mb = 0.0
    chunks: list[dict[str, object]] = []
    for e in included:
        size = e.source_mb + e.guide_mb + (e.video_mb if include_video else 0.0)
        total_mb += size
        chunks.append(
            {
                "design_id": e.design_id,
                "revision_sha256": e.revision_sha256,
                "size_mb": round(size, 3),
                "includes_video": include_video,
            }
        )

    # 1 MB = 8 megabits; minutes = (MB * 8) / (Mbps * 60)
    dl_minutes = round((total_mb * 8.0) / (bandwidth_mbps * 60.0), 2)
    payload = json.dumps(
        {"collection_id": collection_id, "include_video": include_video, "chunks": chunks},
        sort_keys=True,
    ).encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()

    return OfflineCollectionBundle(
        collection_id=collection_id,
        title=title,
        include_video=include_video,
        included_design_ids=[e.design_id for e in included],
        excluded_safety_critical_ids=excluded_ids,
        total_mb=round(total_mb, 3),
        estimated_download_minutes=dl_minutes,
        bandwidth_mbps=bandwidth_mbps,
        resumable_chunks=chunks,
        manifest_sha256=digest,
        requires_login=False,
    )
