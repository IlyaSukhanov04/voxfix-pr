import json
import re
from pathlib import Path

from scripts.build_demo_data import SCRIPT, TARGET, build

PANEL = Path(__file__).resolve().parent.parent / "cep-panel" / "panel"


def test_recorded_preview_matches_the_current_engine():
    assert TARGET.read_text(encoding="utf-8") == build(), "run: python -m scripts.build_demo_data"


def test_recorded_preview_is_the_repaired_script():
    data = json.loads(TARGET.read_text(encoding="utf-8").split("VOXFIX_DEMO = ")[1].rstrip(";\n"))
    assert " ".join(w["text"] for w in data["guided"]["words"]) == SCRIPT == data["script"]
    assert data["words"][-1]["end"] < data["sequence"]["duration"]


def test_page_loads_only_local_files_that_exist():
    page = (PANEL / "index.html").read_text(encoding="utf-8")
    for name in re.findall(r'(?:src|href)="([^"]+)"', page):
        assert (PANEL / name).is_file(), name
