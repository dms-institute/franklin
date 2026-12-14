from __future__ import annotations

import pytest

from physical_agent.project.portable_manifest import (
    OfflineJobQueue,
    build_portable_manifest,
    verify_portable_restore,
)
from physical_agent.tutorials.media_pipeline import build_revision_media_bundle


def test_portable_manifest_roundtrip_and_tamper_detection(tmp_path):
    (tmp_path / "design.json").write_text('{"name":"clip"}\n', encoding="utf-8")
    (tmp_path / "guide.md").write_text("# Guide\n", encoding="utf-8")

    manifest = build_portable_manifest(
        tmp_path,
        project_id="proj-clip",
        title="Trim Clip Repair",
        rel_paths=["design.json", "guide.md"],
        workspace_domain="public",
    )
    ok_res = verify_portable_restore(tmp_path, manifest)
    assert ok_res.ok is True
    assert ok_res.within_100mb_mobile_target is True
    assert manifest.requires_login_offline is False

    # Modify a file -> restore verification must catch hash mismatch
    (tmp_path / "design.json").write_text('{"name":"tampered"}\n', encoding="utf-8")
    bad_res = verify_portable_restore(tmp_path, manifest)
    assert bad_res.ok is False
    assert bad_res.hash_mismatches == ["design.json"]


def test_offline_job_queue_enforces_remote_opt_in_and_idempotency():
    q = OfflineJobQueue()
    with pytest.raises(PermissionError):
        q.submit(
            idempotency_key="job-r1",
            job_kind="cad_export",
            execution_target="remote",
            remote_opt_in=False,
        )

    j1 = q.submit(idempotency_key="job-l1", job_kind="cad_export", execution_target="local")
    j2 = q.submit(idempotency_key="job-l1", job_kind="cad_export", execution_target="local")
    assert j1 is j2
    assert len(q.list_jobs()) == 1


def test_revision_media_bundle_labels_simulations_and_flags_stale_revisions():
    b1 = build_revision_media_bundle("trim-clip", "Trim Clip", "sha_v1", includes_simulation=True)
    assert len(b1.deliverables) == 9
    assert all(d.simulation_labeled for d in b1.deliverables)
    assert all(not d.spend_approved for d in b1.deliverables)
    assert b1.stale_deliverable_ids == []

    b2 = build_revision_media_bundle(
        "trim-clip",
        "Trim Clip",
        "sha_v2",
        includes_simulation=True,
        prior_deliverables=b1.deliverables,
    )
    assert len(b2.stale_deliverable_ids) == 9
