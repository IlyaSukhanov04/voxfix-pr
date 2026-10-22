"""Checks the CEP extension: manifest, host script behaviour and ES3 syntax."""

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

CEP = Path(__file__).resolve().parent.parent / "cep-panel"
JSX = CEP / "jsx" / "premiere.jsx"


def test_manifest_targets_premiere_and_real_files():
    root = ET.parse(CEP / "CSXS" / "manifest.xml").getroot()
    host = root.find(".//Host")
    assert (host.get("Name"), host.get("Version")) == ("PPRO", "[22.0,25.99]")
    assert (CEP / root.findtext(".//ScriptPath")).is_file()
    declared = root.find("ExtensionList/Extension").get("Id")
    assert root.find("DispatchInfoList/Extension").get("Id") == declared
    assert ET.parse(CEP / ".debug").getroot().find("Extension").get("Id") == declared


def test_host_script_uses_only_es3_syntax():
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", JSX.read_text(encoding="utf-8"), flags=re.DOTALL)
    for modern in (
        r"\blet\b",
        r"\bconst\b",
        r"=>",
        r"`",
        r"\bJSON\.",
        r",\s*[}\]]",
        r"\.forEach\(",
    ):
        assert not re.search(modern, code), modern


def test_panel_script_only_uses_elements_that_exist():
    page = (CEP / "panel" / "index.html").read_text(encoding="utf-8")
    ids = re.findall(r'\bid="([^"]+)"', page)
    assert len(ids) == len(set(ids))
    script = (CEP / "panel" / "app.js").read_text(encoding="utf-8")
    assert set(re.findall(r'\$\("([\w-]+)"\)', script)) <= set(ids)


def test_panel_only_calls_host_functions_that_exist():
    exported = set(re.findall(r"(\w+): guarded\(", JSX.read_text(encoding="utf-8")))
    called = set()
    for script in (CEP / "panel").glob("*.js"):
        called |= set(re.findall(r'VoxHost\.call\("(\w+)"', script.read_text(encoding="utf-8")))
    assert called == exported


@pytest.fixture(scope="module")
def host():
    if shutil.which("node") is None:
        pytest.skip("needs Node.js")
    harness = Path(__file__).with_name("host_harness.js")
    done = subprocess.run(
        ["node", str(harness), str(JSX)], capture_output=True, text=True, encoding="utf-8"
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_sequence_reports_the_first_audible_voice_track(host):
    sequence = host["sequence"]
    assert sequence["ok"] is True
    assert sequence["name"] == 'Reel "v1" \u2713'
    assert (sequence["fps"], sequence["duration"], sequence["track"]) == (25, 20, "A2")
    assert sequence["clips"] == [
        {
            "media_path": "C:\\cam\\a.mp4",
            "start": 1,
            "end": 5,
            "in_point": 10,
            "out_point": 14,
        }
    ]


def test_in_and_out_points_fall_back_to_the_full_sequence(host):
    assert host["sequence"]["range"] == {"start": 0, "end": 20}
    assert host["marked"] == {"start": 2.5, "end": 8}


def test_captions_import_into_their_own_bin(host):
    assert host["captions"] == {"item": "a.srt", "ok": True}
    assert host["captionCalls"] == [["a.srt", 0, 7]]
    assert host["bins"] == ["VoxFix"]
    assert host["missing"] == {"ok": False, "error": "File not found: /out/missing.srt"}


def test_overlay_goes_to_v2_unless_something_is_there(host):
    assert host["overlay"]["track"] == "V2"
    assert host["overlayPlaced"] == [["o.mov", 1.5]]
    assert host["overlayBusy"]["track"] == "V3"
    assert host["untouched"] == []


def test_markers_replace_only_our_own(host):
    assert host["markers"] == {"added": 2, "removed": 2, "ok": True}
    assert host["markerList"] == [
        {"name": "My chapter"},
        {"name": "VoxFix: own > alone", "at": 1.25, "color": 4},
        {"name": "VoxFix: whisper ex > WhisperX", "at": 2, "color": 0},
    ]


def test_seek_token_and_missing_sequence(host):
    assert host["playhead"] == str(int(1.5 * 254016000000))
    assert host["token"]["token"] == "tok-en"
    assert host["closed"] == {"ok": False, "error": "Open a sequence first."}
