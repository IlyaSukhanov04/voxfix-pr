<p align="center">
  <img src="docs/banner.svg" alt="voxfix-pr: the misheard word own becomes alone, with the same start and end time" width="100%">
</p>

<h1 align="center">voxfix-pr</h1>

<p align="center">
  A Premiere Pro panel that repairs misheard words without moving their timing,<br>
  then puts free one-word captions on your timeline.
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-5fd08a" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Premiere_Pro-22.0_to_25.x-9999ff?logo=adobepremierepro&logoColor=white" alt="Premiere Pro 22.0 to 25.x">
  <img src="https://img.shields.io/badge/Adobe-CEP_11%2B-fa0f00" alt="Adobe CEP 11 or later">
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776ab?logo=python&logoColor=white" alt="Python 3.9 or later">
  <img src="https://img.shields.io/badge/FFmpeg-ProRes_4444-007808?logo=ffmpeg&logoColor=white" alt="FFmpeg ProRes 4444">
</p>

![voxfix-pr demo](docs/demo.gif)

Speech recognition is good at *when* you said something and worse at *what* you said. It hears "own" for "alone", "whisper ex" for "WhisperX" and "their" for "they're". Retyping those by hand is slow, and most word-by-word caption styles sit behind a paid plugin.

VoxFix keeps the recogniser's timing and corrects only the text. It runs on your machine.

## Features

- **Script-guided repair.** Paste your script and VoxFix lines it up with the transcript. Misheard words take the script's spelling, ad-libs stay as spoken, and lines you skipped are listed.
- **Works without a script.** An editable glossary fixes brand names and jargon. Context rules fix common sound-alikes.
- **Timing stays put.** One word replacing one word keeps its exact start and end. Merged words span the group they came from, and split words stay inside the original.
- **Every fix is reviewable.** Undo any change, edit any word, or drop timeline markers: green for confident fixes, yellow for ones to check by ear.
- **One-word captions.** Add an SRT caption track, or render a transparent ProRes 4444 overlay that lands on V2. If V2 is occupied, it uses the next free track.
- **Understands your edit.** Words follow your cuts, reordered clips, speed changes and in/out points.
- **Browser preview.** Open `cep-panel/panel/index.html` to try the panel with no install and no Premiere.

## Quick start

You need Premiere Pro 22.0 to 25.x, Python 3.9 or later, and [FFmpeg](https://ffmpeg.org/download.html) on your `PATH`.

```bash
git clone https://github.com/IlyaSukhanov04/voxfix-pr.git
cd voxfix-pr
```

### 1. Install the panel

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_cep.ps1
```

macOS:

```bash
bash scripts/install_cep.sh
```

The installer links the panel into your Adobe extensions folder and turns on `PlayerDebugMode`, the setting Adobe requires for unsigned extensions. Add `-Copy` or `--copy` to copy the files instead, and `-Uninstall` or `--uninstall` to remove the panel.

### 2. Start the companion

```bash
pip install -e ".[whisper]"
python -m companion
```

This installs [faster-whisper](https://github.com/SYSTRAN/faster-whisper), which runs on a CPU or an NVIDIA GPU. Use `".[whisperx]"` for [WhisperX](https://github.com/m-bain/whisperX) alignment. Plain `pip install -e .` is enough if you only import SRT files.

### 3. Open it in Premiere

Restart Premiere Pro and choose **Window > Extensions > VoxFix**. To try the full service in a browser instead, run `python -m companion --preview`.

## Workflow

1. **Transcribe.** VoxFix reads the first unmuted audio track that has media, between your in and out points. You can also import an SRT you already have.
2. **Repair.** Paste your script if you have one, then select **Repair words**.
3. **Review.** Select a time to jump the playhead there. Undo or edit anything that looks wrong.
4. **Caption.** Select **Render to V2** for the animated overlay, or **Add caption track** for captions you can restyle in Premiere. **Mark fixes** adds the timeline markers.

Files are saved in a `VoxFix` folder beside your project.

An SRT with several words per caption has no word timings, so VoxFix estimates them from word length. Transcribe the audio when you want accurate one-word captions.

## Architecture

```mermaid
flowchart LR
  subgraph Premiere["Premiere Pro"]
    Timeline["Sequence, V2, markers"]
    Host["jsx/premiere.jsx"]
    Panel["Panel UI"]
  end
  subgraph Companion["Companion, localhost:47890"]
    Speech["Transcribe"]
    Repair["Repair"]
    Captions["Captions"]
  end
  Timeline <--> Host
  Host <--> Panel
  Panel -->|clips| Speech
  Speech -->|timed words| Repair
  Repair -->|same times, fixed text| Captions
  Captions -->|SRT or MOV| Panel
```

| Path | What it does |
| --- | --- |
| `cep-panel/jsx/premiere.jsx` | Reads the sequence, imports captions, places the overlay, adds markers |
| `cep-panel/panel/` | Panel UI and browser preview |
| `companion/align.py` | Word similarity, alignment and timing transfer |
| `companion/repair.py` | Runs the repair stages in order |
| `companion/timeline.py` | Maps source media time onto the edited sequence |
| `companion/captions.py`, `render.py` | Builds cues, SRT files and the transparent overlay |
| `companion/server.py` | Local HTTP API |

The companion accepts connections from your own computer only. Other websites can't use it, because every request needs a token that it saves in `~/.voxfix/token` and the panel reads through Premiere.

## Repair modes and glossary

Stages run from most to least certain. Once a stage settles a word, later stages leave it alone.

| Stage | Example | Runs when |
| --- | --- | --- |
| Script | "own" to "alone" | You paste a script |
| Glossary | "type script" to "TypeScript" | On by default |
| Homophones | "your going" to "you're going" | On by default |
| Language model | Anything the others missed | You turn it on |

**Script.** Exact runs of words are pinned first. The gaps between them are solved by dynamic programming, using spelling and rough sound, with up to four words matching one. A weak match such as "own" and "alone" is accepted only when the words on both sides agree, and it is flagged for review. Notes in `[square brackets]` are ignored.

**Glossary.** Edit it in the panel, or save your own as `~/.voxfix/glossary.json`:

```json
{
  "terms": [
    { "term": "Premiere Pro", "aliases": ["premier pro"] },
    { "term": "SCADA", "aliases": ["skater"], "context": ["plc", "hmi", "sensor"] }
  ]
}
```

An entry with `context` applies only when one of those words is nearby, so a video about skaters stays about skaters. Your file replaces the built-in glossary, so start from the version the panel shows you.

**Homophones.** The rules in `companion/data/homophones.json` cover English only. The other stages don't depend on language, though sound matching is tuned for English spelling.

**Language model.** This works with any OpenAI-compatible endpoint, including a local one such as Ollama. It receives the words without their times. Suggestions that don't resemble the original word are dropped. If you use a cloud endpoint, your transcript is sent to that provider. The API key isn't saved.

## Testing

```bash
pip install -e ".[dev]"
python -m pytest
```

The suite covers alignment, repair, timing under random corruption, SRT and ProRes export, the HTTP API and both installers. The Premiere host script is tested in Node.js against a simulated Premiere, so check a real sequence too if you change `premiere.jsx`. Tests that need FFmpeg or Node.js are skipped when those aren't installed.

After changing the repair engine, run `python -m scripts.build_demo_data` to refresh the offline preview. `python -m scripts.make_demo_gif` redraws the demo above.

## License

[MIT](LICENSE) © 2026 Ilya Sukhanov
