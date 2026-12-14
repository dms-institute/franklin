"""Revision-linked Franklin Media pipeline (Roadmap Ch. 18).

Derives the per-build media bundle tied to an exact design `revision_sha256`:
- 1 YouTube walkthrough lesson
- 3 vertical cuts (Shorts, Reels, TikTok)
- 2 X engineering notes
- 2 paid ad drafts (spend_approved=False by default)
- 1 illustrated repository guide
Always labels simulations, keeps creative credits role-based (no personal names),
and flags stale assets whenever `revision_sha256` changes.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

MediaDeliverableKind = Literal[
    "youtube_walkthrough",
    "vertical_cut",
    "x_engineering_note",
    "paid_ad_draft",
    "repository_guide",
]


class MediaDeliverable(BaseModel):
    deliverable_id: str
    kind: MediaDeliverableKind
    channel: str
    revision_sha256: str
    design_link: str
    credit_role: str = "Franklin Engineering & Media"
    simulation_labeled: bool
    captioned: bool = True
    spend_approved: bool = False


class RevisionMediaBundle(BaseModel):
    design_id: str
    title: str
    revision_sha256: str
    includes_simulation: bool
    deliverables: list[MediaDeliverable] = Field(default_factory=list)
    stale_deliverable_ids: list[str] = Field(default_factory=list)
    physical_validation: bool = False


def build_revision_media_bundle(
    design_id: str,
    title: str,
    revision_sha256: str,
    *,
    includes_simulation: bool = True,
    prior_deliverables: list[MediaDeliverable] | None = None,
) -> RevisionMediaBundle:
    """Create the 9-asset revision-linked media bundle and detect stale prior assets."""
    link = f"/designs/{design_id}?rev={revision_sha256}"
    deliverables = [
        MediaDeliverable(
            deliverable_id=f"{design_id}-yt-walkthrough",
            kind="youtube_walkthrough",
            channel="YouTube",
            revision_sha256=revision_sha256,
            design_link=link,
            simulation_labeled=includes_simulation,
        ),
        MediaDeliverable(
            deliverable_id=f"{design_id}-cut-shorts",
            kind="vertical_cut",
            channel="YouTube Shorts",
            revision_sha256=revision_sha256,
            design_link=link,
            simulation_labeled=includes_simulation,
        ),
        MediaDeliverable(
            deliverable_id=f"{design_id}-cut-reels",
            kind="vertical_cut",
            channel="Instagram Reels",
            revision_sha256=revision_sha256,
            design_link=link,
            simulation_labeled=includes_simulation,
        ),
        MediaDeliverable(
            deliverable_id=f"{design_id}-cut-tiktok",
            kind="vertical_cut",
            channel="TikTok",
            revision_sha256=revision_sha256,
            design_link=link,
            simulation_labeled=includes_simulation,
        ),
        MediaDeliverable(
            deliverable_id=f"{design_id}-x-note-1",
            kind="x_engineering_note",
            channel="X",
            revision_sha256=revision_sha256,
            design_link=link,
            simulation_labeled=includes_simulation,
        ),
        MediaDeliverable(
            deliverable_id=f"{design_id}-x-note-2",
            kind="x_engineering_note",
            channel="X",
            revision_sha256=revision_sha256,
            design_link=link,
            simulation_labeled=includes_simulation,
        ),
        MediaDeliverable(
            deliverable_id=f"{design_id}-ad-repair",
            kind="paid_ad_draft",
            channel="Paid Social (Repair Demo)",
            revision_sha256=revision_sha256,
            design_link=link,
            simulation_labeled=includes_simulation,
            spend_approved=False,
        ),
        MediaDeliverable(
            deliverable_id=f"{design_id}-ad-price",
            kind="paid_ad_draft",
            channel="Paid Social (Price-Led)",
            revision_sha256=revision_sha256,
            design_link=link,
            simulation_labeled=includes_simulation,
            spend_approved=False,
        ),
        MediaDeliverable(
            deliverable_id=f"{design_id}-repo-guide",
            kind="repository_guide",
            channel="Hardware Repository",
            revision_sha256=revision_sha256,
            design_link=link,
            simulation_labeled=includes_simulation,
        ),
    ]

    stale = [
        d.deliverable_id for d in (prior_deliverables or []) if d.revision_sha256 != revision_sha256
    ]
    return RevisionMediaBundle(
        design_id=design_id,
        title=title,
        revision_sha256=revision_sha256,
        includes_simulation=includes_simulation,
        deliverables=deliverables,
        stale_deliverable_ids=stale,
        physical_validation=False,
    )
