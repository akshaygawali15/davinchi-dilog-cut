---
name: davinchi-dilog-cut
description: Tight, mistake-free dialogue and voiceover rough cutting directly inside DaVinci Resolve Studio. Reads the exact audio clip from the user's open Resolve timeline, aligns clean takes against an optional reference script (supporting Marathi, Hindi, English, and multilingual speech), cuts false starts/retakes/micro-pauses using waveform dB refinement, and builds a zero-gap duplicated timeline with optional render verification. Works across any AI assistant (Antigravity, Claude Code, Codex, Cursor, Gemini CLI).
---

# DaVinci Dialog Cut

Use this skill whenever the user wants to cut mistakes, retakes, stumbles, and excess dead air out of a voiceover or dialogue recording inside **DaVinci Resolve Studio**, especially when they provide a raw recording on an open Resolve timeline (with or without a reference script).

> **Important:** Do NOT use slow vlog pacing (`1.0 s` pauses) for scripted voiceovers or tight dialogue explainers. Follow the calibrated tight-cut parameters below.

---

## Core Safety & Accuracy Rules

1. **Always inspect the open DaVinci Resolve timeline first.**
   - **NEVER search the Media Pool by clip name** (e.g. `Audio 1_002`). Resolve Fairlight voiceover recordings reuse default clip names across timelines, so searching by name can silently pull the wrong clip from another timeline.
   - Always grab the `MediaPoolItem` directly from the user's currently active timeline (`tl.GetItemListInTrack("audio", 1)[0].GetMediaPoolItem()`), and verify its `File Path` and `Duration`.
2. **Never overwrite the user's original timeline.**
   - Duplicate the open timeline (`cur_tl.DuplicateTimeline(new_name)`, e.g. `<name> - AI Cut`, `v2`, `v3`…) so track FX, mixer routing, and FPS are preserved.
3. **Always pass explicit `recordFrame` when appending.**
   - Without `recordFrame`, Resolve's `AppendToTimeline` can insert 1-frame blank gaps between clips at 24 fps, causing audible clicks and blocking crossfades.
4. **Always verify by reading back AND rendering audio from Resolve.**
   - Read back every appended timeline item's `GetStart()`, `GetEnd()`, `GetSourceStartFrame()`, and `GetSourceEndFrame()`, confirming `gaps == 0` and `src_mismatches == 0`.
   - Render the finished timeline's audio out of Resolve and listen/check it before reporting completion.

---

## Step 1: Inspect Timeline & Segment Speech

Run the helper script located at `scripts/davinchi_cut.py` relative to this skill folder:

```bash
python scripts/davinchi_cut.py inspect --track 1 --out-chunks chunks.json
```

This will:
- Connect to the running DaVinci Resolve Studio instance (Windows, macOS, or Linux).
- Read the active timeline name, FPS, and the exact `File Path` of the audio clip on track `A1`.
- Convert non-WAV media (`.m4a`, `.mp3`, `.mp4`, `.mov`) to temporary 48 kHz mono WAV via `ffmpeg` if needed.
- Measure the noise floor (`15th` percentile dB) and compute an adaptive speech threshold:
  `thresh_db = max(-42.0, min(-36.0, p15 + 11.0))`
- Print every speech island (`Chunk 00`, `Chunk 01`, …) with `[start_sec - end_sec]`, duration, and preceding silence gap.

---

## Step 2: Listen, Align With Reference Script, and Choose Keeps

1. **Listen to the audio file** (or transcribe it verbatim with timestamps if your environment does not support direct audio input).
2. **Compare with the user's reference script** (if provided):
   - Speech-to-text often misrecognizes regional or domain terms (e.g., Marathi proper nouns or inflectional endings). Use the script as ground truth for what the creator intended.
   - **Respect intentional edits:** If the creator deliberately changed a few words or phrasing in a clean, complete take, keep what they actually spoke.
3. **Editorial rules for what to keep vs cut:**
   - **False starts & slips:** Incomplete sentences, wrong particles/words, coughs, throat clears, or stumbles followed by a restart → **CUT**.
   - **Multiple takes:** Keep the **cleanest complete take** (usually the last take).
   - **Attached mistakes (critical!):** Creators often finish a good sentence and immediately start the next sentence or a mistake within `0.05s–0.25s` without pausing long enough to create a separate chunk. Check the waveform micro-dips (`< -38 dB`) around the transition word (e.g. `python scripts/davinchi_cut.py dips --from 84.5 --to 89.5`) and set `end` right in the silence trough between the good word and the mistake!
   - **Sentence boundaries:** Split `keeps` entries at sentence boundaries where you want pauses `>= 0.40s` tightened. Keep mid-sentence clauses together in one entry so natural breaths `< 0.65s` stay intact.
4. Write a `keeps.json` file:

```json
{
  "keeps": [
    {"start": 2.1, "end": 7.5, "label": "Sentence 1"},
    {"start": 7.9, "end": 12.1, "label": "Sentence 2 part 1"},
    {"start": 12.4, "end": 14.3, "label": "Sentence 2 part 2"}
  ]
}
```

Rough `start`/`end` bounds (accurate within ~0.2–0.4s, or exact micro-dip cutoff when splitting attached mistakes) are refined automatically by `davinchi_cut.py`.

---

## Step 3: Refine Boundaries & Build Duplicated Timeline

Run:

```bash
python scripts/davinchi_cut.py apply --keeps keeps.json --verify-render
```

### Calibrated Pacing Parameters (Defaults in `davinchi_cut.py`)

| Parameter | Default | Purpose |
|---|---|---|
| `--thresh-db` | `auto` (`max(-42.0, min(-36.0, p15 + 11.0))`) | Speech vs silence dB threshold (10ms hop, 20ms RMS) |
| `--lead-in` | `0.052` s | Breathing room before speech onset (~1–2 frames), clamped before any prior speech `> -38 dB` |
| `--tail` | `0.125` s | Breathing room after speech offset (~3 frames), clamped at micro-pause midpoint if speech follows |
| `--max-internal-gap` | `0.65` s | Mid-sentence breaths `< 0.65s` stay natural; pauses `>= 0.65s` inside a range are split and tightened |
| Frame snapping | `round(t * clip_fps)` | Nearest frame in clip's native FPS; `recordFrame` tracks cumulative timeline frames with `gap == 0` |

### What `apply` Does
1. Refines every `(start, end)` range against the 10ms RMS dB envelope, clamping strictly to `end` so micro-pause overrides are never crossed.
2. Duplicates the open timeline to `<timeline_name> - AI Cut` (or `v2`, `v3`… if that name already exists) and makes it active.
3. Clears track `A1` on the duplicate and appends all refined segments using the exact `MediaPoolItem` from the active timeline and explicit `recordFrame`.
4. Reads back every appended item from Resolve and verifies `gaps == 0` and `src_mismatches == 0`.
5. Saves the Resolve project (`pm.SaveProject()`).
6. With `--verify-render`, renders the duplicated timeline's audio to a space-free temporary directory, restores Deliver settings, switches back to `OpenPage("edit")`, and outputs a verification `.wav` path so you can listen and confirm zero clicks or cut-off words.

---

## Step 4: Final Report & Creator Shortcuts

When reporting back to the user:
- State the new timeline name, raw → cut duration, clip count, and every retake/mistake removed (with timestamps and gloss).
- Remind the user about **2-frame audio crossfades**: DaVinci Resolve's Python API cannot insert audio transitions programmatically, so the user can select all clips on **A1** and press **`Ctrl+T`** (Windows) / **`Cmd+T`** (macOS) to apply their default 2-frame `Cross Fade +3 dB` across all cuts in one step.
- Offer next steps if relevant: **Voice Isolation**, **-14 LUFS Loudness Normalization**, captions, or B-roll/motion overlays.
