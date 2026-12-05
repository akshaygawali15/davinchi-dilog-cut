#!/usr/bin/env python3
"""
DaVinci Dialog Cut (davinchi-dilog-cut)
Cross-platform waveform inspection, micro-pause refinement, and frame-exact
DaVinci Resolve timeline assembly for scripted voiceover & dialogue cutting.
"""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import soundfile as sf


def load_resolve_module():
    """Locate and import DaVinciResolveScript across Windows, macOS, and Linux."""
    candidates: List[str] = []
    env_api = os.environ.get("RESOLVE_SCRIPT_API")
    if env_api:
        candidates.append(os.path.join(env_api, "Modules"))

    system = platform.system()
    if system == "Windows":
        candidates.append(
            r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting\Modules"
        )
    elif system == "Darwin":
        candidates.append(
            "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/Modules"
        )
    else:
        candidates.extend([
            "/opt/resolve/Developer/Scripting/Modules",
            "/home/resolve/Developer/Scripting/Modules",
        ])

    for mod_dir in candidates:
        if os.path.isdir(mod_dir) and mod_dir not in sys.path:
            sys.path.append(mod_dir)

    try:
        import DaVinciResolveScript as dvr  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Could not import DaVinciResolveScript. Ensure DaVinci Resolve Studio is "
            "installed and RESOLVE_SCRIPT_API or standard scripting paths exist."
        ) from exc
    return dvr


def connect_resolve(timeline_name: Optional[str] = None):
    """Connect to the open DaVinci Resolve project and target timeline."""
    dvr = load_resolve_module()
    resolve = dvr.scriptapp("Resolve")
    if not resolve:
        raise RuntimeError(
            "Could not connect to DaVinci Resolve. Is Resolve Studio running with "
            "External scripting set to 'Local'?"
        )
    pm = resolve.GetProjectManager()
    proj = pm.GetCurrentProject()
    if not proj:
        raise RuntimeError("No DaVinci Resolve project is currently open.")

    tl = None
    if timeline_name:
        for i in range(proj.GetTimelineCount()):
            cand = proj.GetTimelineByIndex(i + 1)
            if cand and cand.GetName() == timeline_name:
                tl = cand
                proj.SetCurrentTimeline(tl)
                break
        if tl is None:
            raise RuntimeError(f"Timeline '{timeline_name}' not found in project '{proj.GetName()}'.")
    else:
        tl = proj.GetCurrentTimeline()
        if not tl:
            raise RuntimeError("No timeline is currently active in DaVinci Resolve.")

    return resolve, pm, proj, tl


def get_timeline_audio_clip(tl, track_idx: int = 1) -> Tuple[Any, Any, str, float]:
    """
    Read the MediaPoolItem directly from the open timeline's audio track.
    Never searches Media Pool by clip name (prevents name collisions across timelines).
    """
    items = tl.GetItemListInTrack("audio", track_idx)
    if not items:
        raise RuntimeError(f"No clips found on audio track A{track_idx} of timeline '{tl.GetName()}'.")

    item = items[0]
    mpi = item.GetMediaPoolItem()
    if not mpi:
        raise RuntimeError(f"Timeline item '{item.GetName()}' has no linked MediaPoolItem.")

    props = mpi.GetClipProperty() or {}
    file_path = props.get("File Path") or ""
    if not file_path or not os.path.isfile(file_path):
        raise RuntimeError(f"Source media file not found on disk: '{file_path}'")

    tl_fps = float(tl.GetSetting("timelineFrameRate") or 24.0)
    raw_clip_fps = props.get("FPS")
    clip_fps = float(raw_clip_fps) if raw_clip_fps not in (None, "", 0) else tl_fps
    return item, mpi, file_path, clip_fps


def load_mono_audio(file_path: str) -> Tuple[np.ndarray, int, Optional[str]]:
    """
    Load audio as mono float array. Converts compressed/container formats (.m4a, .mp4, .mp3)
    via ffmpeg into a temporary 48 kHz WAV if soundfile cannot decode directly.
    """
    ext = Path(file_path).suffix.lower()
    temp_wav: Optional[str] = None

    if ext in (".wav", ".flac", ".ogg"):
        audio, sr = sf.read(file_path, dtype="float32")
    else:
        if not shutil.which("ffmpeg"):
            raise RuntimeError(
                f"ffmpeg is required on PATH to decode '{ext}' files ({file_path})."
            )
        fd, temp_wav = tempfile.mkstemp(prefix="davinchi_cut_", suffix=".wav")
        os.close(fd)
        cmd = [
            "ffmpeg", "-y", "-i", file_path,
            "-ac", "1", "-ar", "48000", temp_wav,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg failed decoding '{file_path}': {res.stderr[-500:]}")
        audio, sr = sf.read(temp_wav, dtype="float32")

    if audio.ndim > 1:
        audio = np.mean(audio, axis=1)
    return audio, int(sr), temp_wav


def compute_db_envelope(audio: np.ndarray, sr: int) -> Tuple[np.ndarray, float, float]:
    """Compute 10ms-hop / 20ms-window RMS dB envelope and adaptive speech threshold."""
    hop = int(0.010 * sr)
    win = int(0.020 * sr)
    n_frames = max(1, (len(audio) - win) // hop + 1)
    rms = np.array([
        np.sqrt(np.mean(audio[i * hop : i * hop + win] ** 2))
        for i in range(n_frames)
    ])
    db = 20.0 * np.log10(np.maximum(rms, 1e-9))
    p15 = float(np.percentile(db, 15))
    adaptive_thresh = max(-42.0, min(-36.0, p15 + 11.0))
    return db, p15, adaptive_thresh


def detect_speech_chunks(
    db: np.ndarray,
    thresh_db: float,
    bridge_gap_sec: float = 0.38,
    min_dur_sec: float = 0.15,
) -> List[Dict[str, float]]:
    """Segment audio into speech islands separated by silences >= bridge_gap_sec."""
    gap_frames = int(round(bridge_gap_sec / 0.010))
    active = db > thresh_db

    chunks: List[Tuple[float, float]] = []
    in_seg = False
    seg_s = 0
    for i, is_active in enumerate(active):
        if is_active and not in_seg:
            in_seg = True
            seg_s = i
        elif not is_active and in_seg:
            if np.any(active[i : min(len(active), i + gap_frames)]):
                continue
            chunks.append((seg_s * 0.010, i * 0.010))
            in_seg = False
    if in_seg:
        end_i = len(active) - 1
        while end_i > seg_s and not active[end_i]:
            end_i -= 1
        chunks.append((seg_s * 0.010, (end_i + 1) * 0.010))

    result: List[Dict[str, float]] = []
    prev_end = 0.0
    for idx, (s, e) in enumerate(chunks):
        if (e - s) < min_dur_sec:
            continue
        result.append({
            "id": len(result),
            "start": round(s, 3),
            "end": round(e, 3),
            "dur": round(e - s, 3),
            "gap_before": round(s - prev_end, 3),
        })
        prev_end = e
    return result


def refine_keep_ranges(
    db: np.ndarray,
    keeps: List[Dict[str, Any]],
    clip_fps: float,
    thresh_db: float,
    lead_in_sec: float = 0.052,
    tail_sec: float = 0.125,
    max_internal_gap: float = 0.65,
) -> List[Dict[str, Any]]:
    """Refine rough semantic keep ranges against the waveform and snap to frames."""
    gap_frames = int(round(max_internal_gap / 0.010))
    guard_db = max(thresh_db + 2.0, -38.0)
    refined_all: List[Dict[str, Any]] = []

    for entry in keeps:
        s_rough = float(entry["start"])
        e_rough = float(entry["end"])
        label = str(entry.get("label", ""))

        i0 = max(0, int(round(s_rough / 0.010)))
        i1 = min(len(db) - 1, int(round(e_rough / 0.010)))
        if i1 <= i0:
            continue

        active = db[i0 : i1 + 1] > thresh_db
        sub_segs: List[Tuple[int, int]] = []
        in_seg = False
        seg_s = 0
        for k, is_active in enumerate(active):
            if is_active and not in_seg:
                in_seg = True
                seg_s = k
            elif not is_active and in_seg:
                if np.any(active[k : min(len(active), k + gap_frames)]):
                    continue
                sub_segs.append((i0 + seg_s, i0 + k - 1))
                in_seg = False
        if in_seg:
            end_k = len(active) - 1
            while end_k > seg_s and not active[end_k]:
                end_k -= 1
            sub_segs.append((i0 + seg_s, i0 + end_k))

        sub_segs = [(a, b) for (a, b) in sub_segs if (b - a) * 0.010 >= 0.15]

        for a, b in sub_segs:
            speech_s = a * 0.010
            speech_e = (b + 1) * 0.010

            target_s = max(0.0, speech_s - lead_in_sec)
            for back in range(1, int(round(lead_in_sec / 0.010)) + 1):
                if a - back >= 0 and db[a - back] > guard_db:
                    target_s = (a - back + 1) * 0.010
                    break
            target_s = max(target_s, s_rough) if s_rough > speech_s - lead_in_sec else target_s

            target_e = min(len(db) * 0.010, speech_e + tail_sec)
            for fwd in range(1, int(round(tail_sec / 0.010)) + 1):
                if b + fwd < len(db) and db[b + fwd] > guard_db:
                    target_e = ((b + 1) * 0.010 + (b + fwd) * 0.010) / 2.0
                    break
            target_e = min(target_e, e_rough)

            sf_idx = int(round(target_s * clip_fps))
            ef_idx = int(round(target_e * clip_fps))
            if ef_idx <= sf_idx:
                continue

            refined_all.append({
                "start_frame": sf_idx,
                "end_frame": ef_idx,
                "start_sec": round(sf_idx / clip_fps, 3),
                "end_sec": round(ef_idx / clip_fps, 3),
                "dur_sec": round((ef_idx - sf_idx) / clip_fps, 3),
                "label": label,
            })

    return refined_all


def unique_timeline_name(proj, base_name: str) -> str:
    """Return a non-overwriting timeline name ('base', 'base v2', 'base v3', ...)."""
    existing = set()
    for i in range(proj.GetTimelineCount()):
        t = proj.GetTimelineByIndex(i + 1)
        if t:
            existing.add(t.GetName())
    if base_name not in existing:
        return base_name
    v = 2
    while f"{base_name} v{v}" in existing:
        v += 1
    return f"{base_name} v{v}"


def render_verify_audio(resolve, pm, proj, tl, out_name: str) -> str:
    """Render timeline audio to a space-free temp folder and restore Deliver settings."""
    prev_fmt = proj.GetCurrentRenderFormatAndCodec()
    out_dir = os.path.join(tempfile.gettempdir(), "davinchi_cut_verify")
    os.makedirs(out_dir, exist_ok=True)

    proj.SetCurrentRenderFormatAndCodec("mov", "ProRes422LT")
    proj.SetRenderSettings({
        "SelectAllFrames": True,
        "TargetDir": out_dir,
        "CustomName": out_name,
        "ExportVideo": False,
        "ExportAudio": True,
        "AudioCodec": "lpcm",
    })
    job_id = proj.AddRenderJob()
    if not job_id:
        raise RuntimeError("Failed to add Resolve verification render job.")

    started = proj.StartRendering([job_id], False)
    if not started:
        raise RuntimeError("Resolve StartRendering([job_id], False) returned False.")

    while True:
        st = proj.GetRenderJobStatus(job_id) or {}
        status = st.get("JobStatus")
        if status == "Complete":
            break
        if status in ("Failed", "Cancelled"):
            raise RuntimeError(f"Verification render {status}: {st}")
        time.sleep(0.4)

    try:
        proj.DeleteRenderJob(job_id)
    except Exception:
        pass

    if prev_fmt:
        proj.SetCurrentRenderFormatAndCodec(
            prev_fmt.get("format", "mp4"),
            prev_fmt.get("codec", "H264"),
        )
    proj.SetRenderSettings({
        "SelectAllFrames": True,
        "ExportVideo": True,
        "ExportAudio": True,
    })
    resolve.OpenPage("edit")
    pm.SaveProject()

    rendered = None
    for fn in os.listdir(out_dir):
        if fn.startswith(out_name):
            rendered = os.path.join(out_dir, fn)
            break
    if not rendered:
        raise RuntimeError(f"Rendered verification file not found in {out_dir}")

    wav_out = os.path.join(out_dir, f"{out_name}.wav")
    if shutil.which("ffmpeg"):
        subprocess.run(
            ["ffmpeg", "-y", "-i", rendered, "-ac", "1", "-ar", "48000", wav_out],
            capture_output=True,
            check=True,
        )
        return wav_out
    return rendered


def cmd_inspect(args):
    _, _, proj, tl = connect_resolve(args.timeline)
    item, mpi, file_path, clip_fps = get_timeline_audio_clip(tl, args.track)
    tl_fps = float(tl.GetSetting("timelineFrameRate") or 24.0)

    audio, sr, temp_wav = load_mono_audio(file_path)
    try:
        db, p15, adaptive = compute_db_envelope(audio, sr)
        thresh = adaptive if args.thresh_db == "auto" else float(args.thresh_db)
        chunks = detect_speech_chunks(db, thresh, args.bridge_gap, args.min_dur)

        info = {
            "project": proj.GetName(),
            "timeline": tl.GetName(),
            "timeline_fps": tl_fps,
            "clip_name": mpi.GetName(),
            "file_path": file_path,
            "clip_fps": clip_fps,
            "sample_rate": sr,
            "raw_duration_sec": round(len(audio) / sr, 3),
            "timeline_item_offset_frames": item.GetLeftOffset(),
            "noise_floor_p15_db": round(p15, 1),
            "threshold_db": round(thresh, 1),
            "chunk_count": len(chunks),
            "chunks": chunks,
        }
        print(f"Project: {info['project']} | Timeline: {info['timeline']} ({tl_fps} fps)")
        print(f"Clip: {info['clip_name']} ({clip_fps} fps) | Path: {file_path}")
        print(
            f"Raw Duration: {info['raw_duration_sec']:.3f}s | "
            f"Noise Floor p15: {info['noise_floor_p15_db']} dB | "
            f"Speech Thresh: {info['threshold_db']} dB"
        )
        print(f"\nDetected {len(chunks)} speech chunks:")
        for c in chunks:
            print(
                f"  Chunk {c['id']:02d}: [{c['start']:7.3f}s - {c['end']:7.3f}s] "
                f"dur={c['dur']:5.3f}s (gap_before={c['gap_before']:5.3f}s)"
            )
        if args.out_chunks:
            with open(args.out_chunks, "w", encoding="utf-8") as f:
                json.dump(info, f, indent=2, ensure_ascii=False)
            print(f"\nWrote chunk metadata to {args.out_chunks}")
    finally:
        if temp_wav and os.path.isfile(temp_wav):
            os.remove(temp_wav)


def cmd_dips(args):
    _, _, _, tl = connect_resolve(args.timeline)
    _, _, file_path, _ = get_timeline_audio_clip(tl, args.track)
    audio, sr, temp_wav = load_mono_audio(file_path)
    try:
        db, _, adaptive = compute_db_envelope(audio, sr)
        thresh = adaptive if args.thresh_db == "auto" else float(args.thresh_db)
        i0 = max(0, int(round(args.start / 0.010)))
        i1 = min(len(db), int(round(args.end / 0.010)))
        print(f"Micro-dips (< {thresh:.1f} dB) in [{args.start:.2f}s - {args.end:.2f}s]:")
        in_dip = False
        ds = 0
        for i in range(i0, i1):
            if db[i] < thresh and not in_dip:
                in_dip, ds = True, i
            elif db[i] >= thresh and in_dip:
                dur = (i - ds) * 0.010
                if dur >= args.min_dip:
                    mid = ((ds + i) / 2.0) * 0.010
                    print(
                        f"  dip [{ds * 0.010:7.2f}s - {i * 0.010:7.2f}s] "
                        f"dur={dur:.2f}s (midpoint={mid:.3f}s)"
                    )
                in_dip = False
    finally:
        if temp_wav and os.path.isfile(temp_wav):
            os.remove(temp_wav)


def cmd_apply(args):
    with open(args.keeps, "r", encoding="utf-8") as f:
        data = json.load(f)
    keeps = data["keeps"] if isinstance(data, dict) and "keeps" in data else data
    if not isinstance(keeps, list) or not keeps:
        raise ValueError("keeps.json must contain a non-empty list of {start, end, label?} objects.")

    resolve, pm, proj, cur_tl = connect_resolve(args.timeline)
    mp = proj.GetMediaPool()
    _, mpi, file_path, clip_fps = get_timeline_audio_clip(cur_tl, args.track)
    tl_fps = float(cur_tl.GetSetting("timelineFrameRate") or 24.0)

    audio, sr, temp_wav = load_mono_audio(file_path)
    try:
        db, p15, adaptive = compute_db_envelope(audio, sr)
        thresh = adaptive if args.thresh_db == "auto" else float(args.thresh_db)
        cuts = refine_keep_ranges(
            db,
            keeps,
            clip_fps=clip_fps,
            thresh_db=thresh,
            lead_in_sec=args.lead_in,
            tail_sec=args.tail,
            max_internal_gap=args.max_internal_gap,
        )
    finally:
        if temp_wav and os.path.isfile(temp_wav):
            os.remove(temp_wav)

    if not cuts:
        raise RuntimeError("No valid cuts produced after waveform refinement.")

    total_cut_sec = sum(c["dur_sec"] for c in cuts)
    print(
        f"Refined {len(cuts)} clips (raw {len(audio)/sr:.2f}s -> cut {total_cut_sec:.2f}s, "
        f"thresh {thresh:.1f} dB, p15 {p15:.1f} dB):"
    )
    for idx, c in enumerate(cuts):
        print(
            f"  [{idx:02d}] src=[{c['start_sec']:7.3f}s - {c['end_sec']:7.3f}s] "
            f"({c['end_frame'] - c['start_frame']:3d}f, {c['dur_sec']:5.3f}s) | {c['label']}"
        )

    if args.dry_run:
        print("\nDry run complete; Resolve timeline was not modified.")
        return

    base = args.out_name or f"{cur_tl.GetName().removesuffix(' - AI Cut')} - AI Cut"
    new_name = unique_timeline_name(proj, base)
    new_tl = cur_tl.DuplicateTimeline(new_name)
    if not new_tl:
        raise RuntimeError(f"Failed to duplicate timeline '{cur_tl.GetName()}' to '{new_name}'.")

    proj.SetCurrentTimeline(new_tl)
    old_items = new_tl.GetItemListInTrack("audio", args.track)
    if old_items:
        new_tl.DeleteClips(old_items)

    # Append with explicit recordFrame to prevent 1-frame gaps.
    # If clip_fps == tl_fps, batch append with exact frame cursor.
    # Otherwise append sequentially, reading the exact placed end frame each step.
    if abs(clip_fps - tl_fps) < 0.05:
        rec = 0
        clip_infos = []
        for c in cuts:
            sf, ef = int(c["start_frame"]), int(c["end_frame"])
            clip_infos.append({
                "mediaPoolItem": mpi,
                "startFrame": sf,
                "endFrame": ef,
                "recordFrame": rec,
                "mediaType": 2,
                "trackIndex": args.track,
            })
            rec += ef - sf
        mp.AppendToTimeline(clip_infos)
    else:
        rec = 0
        for c in cuts:
            mp.AppendToTimeline([{
                "mediaPoolItem": mpi,
                "startFrame": int(c["start_frame"]),
                "endFrame": int(c["end_frame"]),
                "recordFrame": rec,
                "mediaType": 2,
                "trackIndex": args.track,
            }])
            placed = new_tl.GetItemListInTrack("audio", args.track)
            if placed:
                rec = placed[-1].GetEnd()

    a_items = new_tl.GetItemListInTrack("audio", args.track)
    gaps = 0
    mismatches = 0
    for idx, it in enumerate(a_items):
        if idx > 0 and (it.GetStart() - a_items[idx - 1].GetEnd()) != 0:
            gaps += 1
        if idx < len(cuts):
            if (
                it.GetSourceStartFrame() != cuts[idx]["start_frame"]
                or it.GetSourceEndFrame() != cuts[idx]["end_frame"]
            ):
                mismatches += 1

    pm.SaveProject()
    print(
        f"\nBuilt '{new_name}': {len(a_items)} items on A{args.track}, "
        f"EndFrame={new_tl.GetEndFrame()} ({new_tl.GetEndFrame()/tl_fps:.3f}s), "
        f"gaps={gaps}, src_mismatches={mismatches}"
    )

    if gaps or mismatches or len(a_items) != len(cuts):
        raise RuntimeError(
            f"Timeline verification failed: items={len(a_items)}/{len(cuts)}, "
            f"gaps={gaps}, src_mismatches={mismatches}"
        )

    if args.verify_render:
        safe_tag = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in new_name)
        verify_wav = render_verify_audio(resolve, pm, proj, new_tl, f"verify_{safe_tag}")
        print(f"Rendered verification audio: {verify_wav}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="DaVinci Dialog Cut — inspect, refine, and assemble tight voiceover cuts in DaVinci Resolve."
    )
    sub = p.add_subparsers(dest="command", required=True)

    p_ins = sub.add_parser("inspect", help="Inspect the active Resolve timeline audio and segment speech chunks.")
    p_ins.add_argument("--timeline", default=None, help="Target timeline name (defaults to currently active timeline).")
    p_ins.add_argument("--track", type=int, default=1, help="Audio track index (default: 1).")
    p_ins.add_argument("--thresh-db", default="auto", help="Speech threshold dB or 'auto' (default: auto).")
    p_ins.add_argument("--bridge-gap", type=float, default=0.38, help="Bridge silences shorter than N seconds (default: 0.38).")
    p_ins.add_argument("--min-dur", type=float, default=0.15, help="Ignore speech blips shorter than N seconds (default: 0.15).")
    p_ins.add_argument("--out-chunks", default=None, help="Optional JSON output path for chunk metadata.")
    p_ins.set_defaults(func=cmd_inspect)

    p_dips = sub.add_parser("dips", help="List micro-pause dB dips within a source time window.")
    p_dips.add_argument("--start", type=float, required=True, help="Window start in seconds.")
    p_dips.add_argument("--end", type=float, required=True, help="Window end in seconds.")
    p_dips.add_argument("--min-dip", type=float, default=0.06, help="Minimum dip duration in seconds (default: 0.06).")
    p_dips.add_argument("--timeline", default=None, help="Target timeline name (defaults to currently active).")
    p_dips.add_argument("--track", type=int, default=1, help="Audio track index (default: 1).")
    p_dips.add_argument("--thresh-db", default="auto", help="Speech threshold dB or 'auto'.")
    p_dips.set_defaults(func=cmd_dips)

    p_app = sub.add_parser("apply", help="Refine keeps.json on waveform and build a duplicated Resolve timeline.")
    p_app.add_argument("--keeps", required=True, help="Path to keeps.json.")
    p_app.add_argument("--timeline", default=None, help="Source timeline name (defaults to currently active).")
    p_app.add_argument("--out-name", default=None, help="Base name for new duplicated timeline.")
    p_app.add_argument("--track", type=int, default=1, help="Audio track index (default: 1).")
    p_app.add_argument("--thresh-db", default="auto", help="Speech threshold dB or 'auto'.")
    p_app.add_argument("--lead-in", type=float, default=0.052, help="Pre-speech lead-in pad in seconds (default: 0.052).")
    p_app.add_argument("--tail", type=float, default=0.125, help="Post-speech tail pad in seconds (default: 0.125).")
    p_app.add_argument("--max-internal-gap", type=float, default=0.65, help="Split internal pauses >= N seconds (default: 0.65).")
    p_app.add_argument("--dry-run", action="store_true", help="Compute and print cuts without modifying Resolve.")
    p_app.add_argument("--verify-render", action="store_true", help="Render audio from Resolve after building for verification.")
    p_app.set_defaults(func=cmd_apply)

    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
