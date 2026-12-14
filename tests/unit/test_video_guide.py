from email.message import Message
from types import SimpleNamespace
import pytest
from physical_agent.hardware.assembly_traveler import build_assembly_traveler
from physical_agent.hardware.samples import build_sample
from physical_agent.tutorials.video import chapters, trace_for_video, studio_video
from physical_agent.tutorials.renderer import _canonical_hash


def test_sequence_integrity():
    a = build_sample("chair")
    t = build_assembly_traveler(a).as_dict()
    scene = a.scene()
    records = trace_for_video(t, scene)
    assert len(chapters(records, {})) == len(t["work_instructions"])
    with pytest.raises(ValueError, match="different traveler"):
        trace_for_video(t, scene, {"traveler": "stale"})
    with pytest.raises(ValueError, match="Unknown deferred"):
        chapters(records, {"defer": ["missing geometry"]})
    t["passed"] = False
    with pytest.raises(ValueError, match="digest"):
        trace_for_video(t, scene)
    del t["artifact_sha256"]
    t["artifact_sha256"] = _canonical_hash(t)
    with pytest.raises(ValueError, match="passing"):
        trace_for_video(t, scene)


def test_studio_export(tmp_path, monkeypatch):
    headers = Message()
    headers["Host"] = "localhost:8000"
    headers["Content-Type"] = "application/json"
    h = SimpleNamespace(
        headers=headers,
        client_address=("127.0.0.1", 1),
        workspace=tmp_path,
        session=SimpleNamespace(assembly=build_sample("chair")),
        _json=lambda result, status: (status, result),
        _send_binary=lambda data, **kw: (data, kw),
    )
    assert studio_video(h)[0] == 403
    headers["Origin"] = "http://localhost:8000"
    monkeypatch.setattr(
        "physical_agent.tutorials.video.render_video", lambda a, t, p: p.write_bytes(b"sample")
    )
    assert studio_video(h)[0] == b"sample"
