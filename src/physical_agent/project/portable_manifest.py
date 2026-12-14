"""Portable DMSI project manifest, execution-target gating, and offline-resume job queue
(Roadmap Ch. 03 & DMSI-Implementation.md Platform / Access).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

WorkspaceDomain = Literal["public", "research", "hospital"]
ExecutionLocation = Literal["local", "campus", "remote"]


class ManifestFileEntry(BaseModel):
    rel_path: str
    sha256: str
    size_bytes: int = Field(ge=0)
    app_owner: Literal["franklin", "ai_coder", "physide", "planner", "papers", "media"] = "franklin"


class ExecutionJobSpec(BaseModel):
    idempotency_key: str
    job_kind: str
    execution_target: ExecutionLocation = "local"
    remote_opt_in: bool = False
    status: Literal["queued", "running", "completed", "blocked"] = "queued"
    attempts: int = Field(default=1, ge=1)


class PortableProjectManifest(BaseModel):
    schema_version: str = "dmsi.project_manifest.v1"
    project_id: str
    title: str
    workspace_domain: WorkspaceDomain = "public"
    units: Literal["SI"] = "SI"
    files: list[ManifestFileEntry] = Field(default_factory=list)
    jobs: list[ExecutionJobSpec] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    requires_login_offline: bool = False

    @property
    def total_size_mb(self) -> float:
        return round(sum(f.size_bytes for f in self.files) / (1024 * 1024), 4)


class RestoreVerificationReport(BaseModel):
    project_id: str
    ok: bool
    missing_files: list[str]
    hash_mismatches: list[str]
    within_100mb_mobile_target: bool


class OfflineJobQueue:
    """Idempotent local/Wi-Fi job queue that prevents duplicate jobs across disconnects."""

    def __init__(self) -> None:
        self._jobs: dict[str, ExecutionJobSpec] = {}

    def submit(
        self,
        *,
        idempotency_key: str,
        job_kind: str,
        execution_target: ExecutionLocation = "local",
        remote_opt_in: bool = False,
    ) -> ExecutionJobSpec:
        if execution_target == "remote" and not remote_opt_in:
            raise PermissionError("Remote execution requires explicit remote_opt_in=True.")
        if idempotency_key in self._jobs:
            # Disconnect/resume retry returns existing job without creating a duplicate.
            return self._jobs[idempotency_key]
        job = ExecutionJobSpec(
            idempotency_key=idempotency_key,
            job_kind=job_kind,
            execution_target=execution_target,
            remote_opt_in=remote_opt_in,
            status="queued",
        )
        self._jobs[idempotency_key] = job
        return job

    def list_jobs(self) -> list[ExecutionJobSpec]:
        return list(self._jobs.values())


def hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_portable_manifest(
    root_dir: Path,
    *,
    project_id: str,
    title: str,
    rel_paths: list[str],
    workspace_domain: WorkspaceDomain = "public",
    jobs: list[ExecutionJobSpec] | None = None,
) -> PortableProjectManifest:
    entries: list[ManifestFileEntry] = []
    for rel in sorted(rel_paths):
        p = (root_dir / rel).resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Manifest file not found: {rel}")
        entries.append(
            ManifestFileEntry(
                rel_path=rel,
                sha256=hash_file(p),
                size_bytes=p.stat().st_size,
            )
        )
    return PortableProjectManifest(
        project_id=project_id,
        title=title,
        workspace_domain=workspace_domain,
        files=entries,
        jobs=jobs or [],
        requires_login_offline=False,
    )


def verify_portable_restore(
    root_dir: Path, manifest: PortableProjectManifest
) -> RestoreVerificationReport:
    missing: list[str] = []
    mismatches: list[str] = []
    for f in manifest.files:
        p = root_dir / f.rel_path
        if not p.is_file():
            missing.append(f.rel_path)
            continue
        if hash_file(p) != f.sha256:
            mismatches.append(f.rel_path)
    return RestoreVerificationReport(
        project_id=manifest.project_id,
        ok=(not missing and not mismatches),
        missing_files=missing,
        hash_mismatches=mismatches,
        within_100mb_mobile_target=(manifest.total_size_mb < 100.0),
    )


def save_manifest(path: Path, manifest: PortableProjectManifest) -> None:
    path.write_text(json.dumps(manifest.model_dump(), indent=2) + "\n", encoding="utf-8")
