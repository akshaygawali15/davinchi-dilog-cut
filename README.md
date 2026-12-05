# DaVinci Dialog Cut (`davinchi-dilog-cut`)

![DaVinci Dialog Cut — Mistake-Free Audio & Video Cutting in DaVinci Resolve](assets/banner.png)

A cross-AI skill and Python automation toolkit for **mistake-free, tightly paced voiceover and video dialogue cutting in DaVinci Resolve Studio**.

Designed for creators who record continuous voiceovers or talking-head videos (in any language, including Marathi, Hindi, English, and multilingual scripts) where mistakes are corrected immediately on the fly — and who want AI to remove every retake, false start, stumble, and dead-air gap directly inside DaVinci Resolve.

Works with **any AI coding/editing agent** that supports the open `SKILL.md` standard or CLI scripts:
- **Google Antigravity**
- **Claude Code**
- **OpenAI Codex CLI**
- **Cursor / Windsurf**
- **Gemini CLI / OpenCode**
- Universal Skills CLI (`npx skills`)

---

## What It Does

1. **Works on Both Audio-Only AND Video+Audio Clips**
   - **`audio_only`**: Voiceover `.wav` / `.m4a` / `.mp3` on `A1` → cuts `A1`.
   - **`linked_av`**: Video `.mp4` / `.mov` / `.mkv` with embedded audio on `V1` + `A1` → analyzes the video's audio waveform and cuts **both Video (`V1`) and Audio (`A1`) linked together** at exact matching frames.
   - **`synced_av`**: Separate camera video on `V1` synced with external mic audio on `A1` → detects cuts on `A1`, computes the timeline sync offset, and cuts **both `V1` and `A1`** in lockstep.
   - Optional `--jump-zoom 1.075` alternates 100% / 107.5% framing on video jump cuts for natural talking-head pacing.
2. **Reads Directly from Your Open Resolve Timeline**
   - Always grabs the exact `MediaPoolItem` from your currently active DaVinci Resolve timeline (never searches by clip name, avoiding collisions between `Audio 1_001` / `Audio 1_002` across timelines).
3. **Script-Guided + Audio-Verified Mistake Removal**
   - Uses your optional reference script alongside direct audio listening / transcription to separate false starts, wrong words, coughs, and abandoned takes from your clean, complete takes — while honoring words you intentionally changed while speaking.
4. **Micro-Pause Splitting for Attached Mistakes**
   - When a clean sentence is immediately followed (`0.05s–0.25s`) by a spoken mistake with no long pause, waveform micro-dip analysis cuts cleanly in the silence trough without clipping consonants.
5. **Tight Explainer Pacing (Calibrated on Real Creator Edits)**
   - Lead-in before speech: `~0.052 s` (1–2 frames)
   - Tail after speech: `~0.125 s` (3 frames)
   - Compresses pauses `>= 0.40 s` at sentence boundaries while keeping natural mid-sentence breaths `< 0.65 s`
6. **Zero-Gap Frame-Exact Timeline Assembly + Render Verification**
   - Duplicates your active timeline (never overwrites your original), appends clips with explicit `recordFrame` so there are **0 one-frame timeline gaps**, verifies every frame back from Resolve, and optionally renders audio out of Resolve for playback verification.

---

## Installation

### Option 1: Universal Skills CLI (Recommended for Any AI)
```bash
npx skills add akshaygawali15/davinchi-dilog-cut
```

### Option 2: Automated Installer (Windows / macOS / Linux)
Clone the repository and run the installer for your OS to install the skill into Antigravity, Claude Code, Codex, Cursor, Windsurf, and `~/.agents/skills`:

**Windows (PowerShell):**
```powershell
git clone https://github.com/akshaygawali15/davinchi-dilog-cut.git
cd davinchi-dilog-cut
.\install.ps1
```

**macOS / Linux:**
```bash
git clone https://github.com/akshaygawali15/davinchi-dilog-cut.git
cd davinchi-dilog-cut
chmod +x install.sh
./install.sh
```

### Option 3: Manual Install
Copy this folder (`SKILL.md` + `scripts/`) into your AI tool's skills directory:
- **Universal (`~/.agents/skills/`)**: `~/.agents/skills/davinchi-dilog-cut/`
- **Claude Code**: `~/.claude/skills/davinchi-dilog-cut/`
- **Google Antigravity**: `~/.gemini/config/skills/davinchi-dilog-cut/` (or workspace `.agent/skills/davinchi-dilog-cut/`)
- **Codex**: `~/.codex/skills/davinchi-dilog-cut/`

---

## Prerequisites

- **DaVinci Resolve Studio** (18 / 19 / 20 / 21+) open with External Scripting enabled (`Preferences -> System -> General -> External scripting using: Local`)
- **Python 3.10+**
- **FFmpeg** on `PATH` (for extracting audio from `.mp4`, `.mov`, `.mkv`, `.m4a`, `.mp3` and render verification)
- Python packages:
  ```bash
  pip install -r requirements.txt
  ```

---

## Quick Usage (With Any AI Assistant)

1. Open your project and timeline in **DaVinci Resolve Studio** with your raw voiceover (`A1`) or video+audio clip (`V1` + `A1`).
2. Ask your AI assistant (optionally paste your script for maximum accuracy):
   > *"Use `davinchi-dilog-cut` on my open DaVinci Resolve timeline. Cut all mistakes, retakes, and extra pauses based on the audio. Here is my reference script: ..."*
3. Once the AI generates the `<timeline> - AI Cut` timeline, select all clips on **A1** in Resolve and press **`Ctrl+T`** (Windows) / **`Cmd+T`** (macOS) to apply your default 2-frame audio crossfade (`Cross Fade +3 dB`).

### Standalone CLI Usage (`scripts/davinchi_cut.py`)

```bash
# 1. Inspect the active Resolve timeline (audio or video+audio) and detect speech chunks
python scripts/davinchi_cut.py inspect

# 2. Apply refined cuts from a keeps.json file into a duplicated timeline
python scripts/davinchi_cut.py apply --keeps keeps.json --verify-render

# 3. For talking-head videos, optionally alternate jump-cut zoom (100% / 107.5%)
python scripts/davinchi_cut.py apply --keeps keeps.json --jump-zoom 1.075 --verify-render
```

#### Example `keeps.json`
```json
{
  "keeps": [
    {"start": 2.1, "end": 7.5, "label": "Opening sentence (clean take)"},
    {"start": 7.9, "end": 12.1, "label": "Second sentence part 1"},
    {"start": 12.4, "end": 14.3, "label": "Second sentence part 2"}
  ]
}
```

---

## Repository Structure

```text
davinchi-dilog-cut/
├── assets/
│   └── banner.png           # Visual workflow diagram & README hero banner
├── SKILL.md                 # Cross-AI agent skill instructions (agentskills.io standard)
├── README.md                # Documentation & installation guide
├── requirements.txt         # numpy, soundfile
├── install.ps1              # Windows multi-AI installer
├── install.sh               # macOS / Linux multi-AI installer
├── LICENSE                  # MIT License
└── scripts/
    └── davinchi_cut.py      # Resolve + waveform inspection, cut refinement, and audio/video timeline builder
```

---

## License

MIT License — see [LICENSE](LICENSE).
