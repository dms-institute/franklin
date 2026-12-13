import json
from pathlib import Path

import pytest

from physical_agent.datasets import generate_episodes, validate_dataset, write_dataset
from physical_agent.tutorials import render_tutorial


def verified_trace() -> list[dict[str, object]]:
    return [
        {
            "operation_id": "install_rail",
            "description": "Install rail loosely",
            "status": "pass",
            "after_hash": "a" * 64,
            "objects": ["linear_rail", "fasteners"],
            "tools": ["hex_driver_4mm"],
            "checks": ["all fasteners present"],
        },
        {
            "operation_id": "tighten_rail",
            "description": "Tighten in a cross pattern",
            "status": "pass",
            "after_hash": "b" * 64,
            "objects": ["linear_rail"],
            "tools": ["hex_driver_4mm"],
            "checks": ["parallelism <= 0.2 mm"],
            "torque_nm": 6,
            "acceptance_test": True,
        },
    ]


def test_episode_generation_is_deterministic() -> None:
    kwargs = {
        "scenario_id": "printer_axis",
        "count": 4,
        "base_seed": 10,
        "model_version": "analytic-v0",
        "source_hashes": {"scenario_sha256": "c" * 64},
    }
    first = generate_episodes(verified_trace(), **kwargs)
    second = generate_episodes(verified_trace(), **kwargs)
    assert [item.model_dump() for item in first] == [item.model_dump() for item in second]
    assert [item.kind.value for item in first] == [
        "nominal",
        "perturbation",
        "failure",
        "recovery",
    ]


def test_episode_generation_pairs_both_failure_families() -> None:
    episodes = generate_episodes(
        verified_trace(),
        scenario_id="printer_axis",
        count=8,
        base_seed=30,
        model_version="analytic-v0",
        source_hashes={"scenario_sha256": "e" * 64},
    )
    assert {item.failure_type for item in episodes if item.failure_type} == {
        "shifted_rail",
        "dropped_fastener",
    }
    recoveries = [item for item in episodes if item.kind.value == "recovery"]
    assert {item.intervention for item in recoveries} == {
        "loosen fasteners, realign rail, and reverify parallelism",
        "retrieve fastener and regrasp",
    }


def test_episode_generation_consumes_explicit_category_seeds() -> None:
    schedule = [
        {"kind": "nominal", "seed": 101},
        {"kind": "perturbation", "seed": 102},
        {"kind": "failure", "failure_family": "dropped_fastener", "seed": 103},
        {"kind": "recovery", "failure_family": "dropped_fastener", "seed": 104},
        {"kind": "failure", "failure_family": "shifted_rail", "seed": 105},
        {"kind": "recovery", "failure_family": "shifted_rail", "seed": 106},
    ]
    episodes = generate_episodes(
        verified_trace(),
        scenario_id="printer_axis",
        count=len(schedule),
        base_seed=999,
        model_version="analytic-v0",
        source_hashes={"scenario_sha256": "f" * 64},
        episode_specs=schedule,
    )
    assert [item.seed for item in episodes] == [item["seed"] for item in schedule]
    assert [item.kind.value for item in episodes] == [item["kind"] for item in schedule]
    assert episodes[2].failure_type == "dropped_fastener"
    assert episodes[4].failure_type == "shifted_rail"


def test_episode_generation_rejects_schedule_overflow() -> None:
    with pytest.raises(ValueError, match="authored seed schedule"):
        generate_episodes(
            verified_trace(),
            scenario_id="printer_axis",
            count=2,
            base_seed=1,
            model_version="analytic-v0",
            source_hashes={},
            episode_specs=[{"kind": "nominal", "seed": 1}],
        )


def test_dataset_round_trip_and_lerobot_adapter(tmp_path: Path) -> None:
    episodes = generate_episodes(
        verified_trace(),
        scenario_id="printer_axis",
        count=4,
        base_seed=20,
        model_version="analytic-v0",
        source_hashes={"scenario_sha256": "d" * 64},
    )
    root = write_dataset(episodes, tmp_path / "dataset", format_name="lerobot")
    result = validate_dataset(root)
    assert result["episode_count"] == 4
    assert (root / "lerobot" / "meta" / "info.json").is_file()


def test_dataset_refuses_unverified_trace() -> None:
    trace = verified_trace()
    trace[0]["status"] = "fail"
    with pytest.raises(ValueError, match="fully verified"):
        generate_episodes(
            trace,
            scenario_id="printer_axis",
            count=1,
            base_seed=1,
            model_version="v0",
            source_hashes={},
        )


def test_tutorial_is_trace_derived(tmp_path: Path) -> None:
    root = render_tutorial(
        verified_trace(),
        tmp_path / "tutorial",
        title="Printer-axis assembly",
        mode="beginner",
    )
    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["validation"]["all_operations_verified"] is True
    assert "Install rail loosely" in (root / "tutorial-beginner.md").read_text()


def test_tutorial_refuses_failed_trace(tmp_path: Path) -> None:
    trace = verified_trace()
    trace[-1]["status"] = "fail"
    with pytest.raises(ValueError, match="failed operations"):
        render_tutorial(trace, tmp_path, title="Bad trace")


def test_tutorial_requires_final_acceptance_test(tmp_path: Path) -> None:
    trace = verified_trace()
    trace[-1].pop("acceptance_test")
    with pytest.raises(ValueError, match="acceptance test"):
        render_tutorial(trace, tmp_path, title="Incomplete trace")


def test_tutorial_video_tracks_and_chapters(tmp_path: Path) -> None:
    import shutil
    import subprocess

    pytest.importorskip("PIL")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("video integration requires FFmpeg and ffprobe")
    trace = verified_trace()
    render_tutorial(trace, tmp_path, title="Assembly")
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    video = manifest["video"]
    assert video["status"] == "rendered"
    assert [c["operation_id"] for c in video["chapters"]] == [r["operation_id"] for r in trace]
    assert 0 < video["chapters"][1]["start_ms"] < video["duration_ms"]
    assert "Install rail loosely" in (tmp_path / video["captions"]).read_text()
    assert video["file"] in (tmp_path / "tutorial-beginner.html").read_text()
    probe = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
        "-of", "json", str(tmp_path / video["file"]),
    ])
    codecs = {s["codec_name"] for s in json.loads(probe)["streams"]}
    assert {"h264", "mov_text"} <= codecs
    assert ("aac" in codecs) == video["narrated"]


def test_missing_encoder_keeps_text_and_removes_stale_video(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PATH", "")
    movie = tmp_path / "tutorial-beginner.mp4"
    movie.write_bytes(b"old revision")
    render_tutorial(verified_trace(), tmp_path, title="Assembly")
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["video"]["status"] == "unavailable"
    assert not movie.exists()
    assert "<video" not in (tmp_path / "tutorial-beginner.html").read_text()
    assert (tmp_path / "tutorial-beginner.md").exists()


def test_screw_joint_follows_pitch_and_seats_without_bottoming() -> None:
    from physical_agent.tutorials.screw_joint import DEPTH, END, FPS, LENGTH, PITCH, PLATE, pose

    previous = 0.0
    for frame in range(END * FPS + 1):
        state = pose(frame / FPS)
        assert state["turns"] >= previous
        if state["turns"] > previous:
            assert state["keyLift"] == state["offsetX"] == state["lift"] == 0
            assert LENGTH - state["headZ"] == pytest.approx(PITCH * state["turns"])
        assert LENGTH - state["headZ"] < DEPTH
        previous = state["turns"]
    assert previous == pytest.approx(6)
    assert pose(END)["headZ"] == pytest.approx(PLATE)
    assert pose(END)["keyLift"] > 0


def test_screw_motion_refuses_unrelated_trace(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="does not match"):
        render_tutorial(verified_trace(), tmp_path, title="Rail", motion="screw_joint")
    assert not list(tmp_path.iterdir())
