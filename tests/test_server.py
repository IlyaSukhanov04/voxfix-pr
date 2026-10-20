import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from companion import server
from companion.srt import parse_srt

from .helpers import SCRIPT


@pytest.fixture
def app(tmp_path):
    return server.create_app(data_dir=tmp_path / "home")


@pytest.fixture
def api(app, tmp_path):
    token = (tmp_path / "home" / "token").read_text()
    return TestClient(app, base_url="http://localhost", headers={"X-Voxfix-Token": token})


def heard(api):
    return api.post("/transcribe", json={"backend": "mock"}).json()["words"]


def test_health_needs_no_token(app):
    body = TestClient(app, base_url="http://localhost").get("/health").json()
    assert body["ok"] is True
    assert body["backends"]["mock"] is True


@pytest.mark.parametrize("token", [None, "", "wrong", "\u00e9"])
def test_other_routes_need_the_token(app, token):
    headers = {} if token is None else {"X-Voxfix-Token": token.encode("latin-1")}
    client = TestClient(app, base_url="http://localhost", headers=headers)
    assert client.post("/repair", json={"words": []}).status_code == 401
    assert client.get("/glossary").status_code == 401


def test_foreign_hosts_and_origins_are_refused(app, api):
    assert TestClient(app, base_url="http://evil.test").get("/health").status_code == 400
    evil = api.get("/health", headers={"Origin": "https://evil.test"})
    assert "access-control-allow-origin" not in evil.headers
    panel = api.get("/health", headers={"Origin": "null"})
    assert panel.headers["access-control-allow-origin"] == "null"


def test_token_survives_restarts(tmp_path):
    first = server.load_token(tmp_path)
    assert len(first) >= 32
    assert server.load_token(tmp_path) == first


def test_transcribe_repair_export_flow(api, tmp_path):
    words = heard(api)
    result = api.post("/repair", json={"words": words, "script": SCRIPT}).json()
    assert " ".join(w["text"] for w in result["words"]) == SCRIPT
    assert result["warnings"] == []
    first = result["fixes"][0]
    assert (first["original"], first["replacement"]) == ("own", "alone")
    assert first["start"] == words[3]["start"] and first["end"] == words[3]["end"]
    assert first["source"][0]["text"] == "own"

    out = api.post(
        "/captions/srt",
        json={"words": result["words"], "name": "My Reel / v1", "out_dir": str(tmp_path)},
    ).json()
    path = Path(out["path"])
    assert path.parent == tmp_path and path.name.startswith("My-Reel-v1-")
    cues = parse_srt(path.read_text(encoding="utf-8"))
    assert len(cues) == out["cues"] == len(result["words"])
    assert [c.start for c in cues] == [w["start"] for w in result["words"]]


def test_exports_never_overwrite(api):
    body = {"words": [{"text": "hi", "start": 0, "end": 1}]}
    paths = {api.post("/captions/srt", json=body).json()["path"] for _ in range(3)}
    assert len(paths) == 3


def test_clips_are_mapped_and_trimmed_to_the_range(api):
    clip = {"media_path": "a.mp4", "start": 100, "end": 120, "in_point": 0, "out_point": 20}
    body = {"backend": "mock", "clips": [clip], "range_start": 102, "range_end": 105}
    words = api.post("/transcribe", json=body).json()["words"]
    assert words
    assert all(102 <= w["start"] and w["end"] <= 105 for w in words)


def test_srt_import(api, tmp_path):
    path = tmp_path / "in.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:02,000\nown\n", encoding="utf-8")
    body = {"backend": "srt", "srt_path": str(path)}
    assert api.post("/transcribe", json=body).json()["words"][0]["text"] == "own"


@pytest.mark.parametrize(
    ("url", "body", "message"),
    [
        ("/transcribe", {"backend": "srt"}, "SRT"),
        ("/transcribe", {"backend": "nope", "clips": []}, "no clips"),
        ("/captions/srt", {"words": []}, "no words"),
        ("/captions/srt", {"words": [], "out_dir": "relative"}, "absolute"),
    ],
)
def test_problems_come_back_as_readable_errors(api, url, body, message):
    response = api.post(url, json=body)
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_backwards_words_are_rejected(api):
    body = {"words": [{"text": "a", "start": 2, "end": 1}]}
    assert api.post("/repair", json=body).status_code == 422


def test_failed_llm_pass_keeps_the_other_fixes(api):
    llm = {"model": "m", "base_url": "http://127.0.0.1:9/v1"}
    result = api.post("/repair", json={"words": heard(api), "llm": llm}).json()
    assert "language model" in result["warnings"][0]
    assert "WhisperX" in [f["replacement"] for f in result["fixes"]]


def test_glossary_edit_changes_repairs(api):
    assert any(t["term"] == "SCADA" for t in api.get("/glossary").json()["terms"])
    mine = {"terms": [{"term": "voxfix", "aliases": ["box fix"]}]}
    assert api.put("/glossary", json=mine).json()["ok"] is True
    assert api.get("/glossary").json() == mine
    words = [{"text": "box", "start": 0, "end": 0.2}, {"text": "fix", "start": 0.2, "end": 0.5}]
    assert api.post("/repair", json={"words": words}).json()["words"][0]["text"] == "voxfix"
    assert api.put("/glossary", json={"terms": [{}]}).status_code == 422
    assert api.get("/glossary").json() == mine


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs FFmpeg")
def test_overlay_export(api):
    body = {
        "words": [{"text": "alone", "start": 1.5, "end": 1.8}],
        "frame": {"width": 160, "height": 90, "fps": 24},
    }
    out = api.post("/captions/mov", json=body).json()
    assert out["start"] == 1.5
    assert Path(out["path"]).stat().st_size > 0


def test_bad_style_is_a_readable_error(api):
    body = {"words": [{"text": "a", "start": 0, "end": 1}], "style": {"color": "nope"}}
    assert api.post("/captions/mov", json=body).status_code == 400
