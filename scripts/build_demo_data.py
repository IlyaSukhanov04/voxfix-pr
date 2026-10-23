"""Record real engine output for the panel's offline browser preview.

Run from the repository root after changing the repair engine:

    python -m scripts.build_demo_data
"""

import json
from pathlib import Path

from companion.glossary import Glossary
from companion.repair import repair
from companion.transcribe import mock_transcript

TARGET = Path(__file__).resolve().parent.parent / "cep-panel" / "panel" / "demo-data.js"
SCRIPT = (
    "If you feel alone while editing, you're not. WhisperX nails the timing, but Premiere Pro "
    "still mangles brand names. They're easy to fix, so let FFmpeg handle the rest."
)
DURATION = 13.0


def build() -> str:
    words = mock_transcript()

    def recorded(script):
        result = repair(words, script=script, glossary=Glossary.load(), homophones=True)
        return {
            "words": [w.to_dict() for w in result.words],
            "fixes": [f.to_dict() for f in result.fixes],
            "skipped": result.skipped,
            "warnings": [],
        }

    clip = {"media_path": "demo-take.mp4", "start": 0, "end": DURATION}
    data = {
        "script": SCRIPT,
        "sequence": {
            "name": "Demo take",
            "duration": DURATION,
            "range": {"start": 0, "end": DURATION},
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "track": "A1",
            "clips": [{**clip, "in_point": 0, "out_point": DURATION}],
            "projectDir": "",
        },
        "words": [w.to_dict() for w in words],
        "guided": recorded(SCRIPT),
        "unguided": recorded(None),
    }
    body = json.dumps(data, indent=1, ensure_ascii=True)
    return (
        f"/* Recorded by scripts/build_demo_data.py. Do not edit. */\nconst VOXFIX_DEMO = {body};\n"
    )


if __name__ == "__main__":
    TARGET.write_bytes(build().encode())
    print(f"wrote {TARGET}")
