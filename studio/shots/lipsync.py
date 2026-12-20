"""Audio duration reader and dual-mode Lip-Sync curve generator (Rhubarb CLI or built-in RMS fallback).

Outputs frame-indexed Shape Key curves (`Jaw_Open`, `Viseme_AA`, `Viseme_EE`, `Viseme_OH`,
`Viseme_OO`, `Viseme_MBP`, `Viseme_FV`, `Blink_L`, `Blink_R`) matching the 12 pre-wired
Shape Keys in every `<id>_film_lookdev.blend` character file.
"""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path

RHUBARB_TO_SHAPEKEYS: dict[str, dict[str, float]] = {
    "X": {"Jaw_Open": 0.0, "Viseme_MBP": 0.15},
    "A": {"Jaw_Open": 0.05, "Viseme_MBP": 0.90},
    "B": {"Jaw_Open": 0.25, "Viseme_EE": 0.65},
    "C": {"Jaw_Open": 0.55, "Viseme_EE": 0.50},
    "D": {"Jaw_Open": 0.85, "Viseme_AA": 0.90},
    "E": {"Jaw_Open": 0.50, "Viseme_OH": 0.80},
    "F": {"Jaw_Open": 0.35, "Viseme_OO": 0.85},
    "G": {"Jaw_Open": 0.20, "Viseme_FV": 0.85},
    "H": {"Jaw_Open": 0.45, "Viseme_AA": 0.40},
}


def read_wav_duration_s(wav_path: str | Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return frames / float(max(rate, 1))


def _generate_natural_blinks(total_frames: int, fps: int, seed_offset: int = 0) -> dict[int, float]:
    """Generate realistic 5-frame natural blinks roughly every 3.2 seconds."""
    blinks: dict[int, float] = {}
    period = max(int(fps * 3.2), 24)
    start = int(fps * 0.9) + (seed_offset % max(fps, 12))
    f = start
    while f < total_frames:
        for df, val in ((-2, 0.0), (-1, 0.45), (0, 1.0), (1, 0.65), (2, 0.15), (3, 0.0)):
            idx = f + df
            if 1 <= idx <= total_frames:
                blinks[idx] = max(blinks.get(idx, 0.0), val)
        f += period
    return blinks


def _rms_lipsync_from_wav(wav_path: Path, fps: int) -> dict:
    """Zero-dependency PCM WAV speech envelope -> Jaw_Open + Viseme frame curves."""
    with wave.open(str(wav_path), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        rate = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if sampwidth != 2:
        raise ValueError(f"Expected 16-bit PCM WAV, got {sampwidth * 8}-bit: {wav_path}")

    total_samples = len(raw) // 2
    samples = struct.unpack(f"<{total_samples}h", raw)
    # Downmix to mono normalized [-1, 1]
    if n_channels > 1:
        mono = [
            sum(samples[i + c] for c in range(n_channels)) / (n_channels * 32768.0)
            for i in range(0, total_samples, n_channels)
        ]
    else:
        mono = [s / 32768.0 for s in samples]

    duration_s = len(mono) / float(max(rate, 1))
    total_video_frames = max(int(round(duration_s * fps)), 1)
    win = max(int(rate / max(fps, 1)), 1)

    # First pass: compute per-frame RMS & zero-crossing rate
    rms_vals: list[float] = []
    zcr_vals: list[float] = []
    for f in range(total_video_frames):
        chunk = mono[f * win : (f + 1) * win]
        if not chunk:
            rms_vals.append(0.0)
            zcr_vals.append(0.0)
            continue
        rms = math.sqrt(sum(x * x for x in chunk) / len(chunk))
        zc = sum(1 for a, b in zip(chunk, chunk[1:]) if (a >= 0) != (b >= 0)) / max(len(chunk), 1)
        rms_vals.append(rms)
        zcr_vals.append(zc)

    peak_rms = max(max(rms_vals), 1e-4)
    blinks = _generate_natural_blinks(total_video_frames, fps)
    frames_out: dict[str, dict[str, float]] = {}

    for idx in range(total_video_frames):
        f_num = idx + 1
        norm_amp = min(1.0, rms_vals[idx] / (peak_rms * 0.85))
        zcr = zcr_vals[idx]
        if norm_amp < 0.08:
            keys = {"Jaw_Open": 0.0, "Viseme_AA": 0.0, "Viseme_EE": 0.0, "Viseme_OH": 0.0, "Viseme_MBP": 0.2}
        elif zcr > 0.14:
            # Sibilant / fricative / high vowel
            keys = {
                "Jaw_Open": round(0.32 * norm_amp, 3),
                "Viseme_EE": round(0.75 * norm_amp, 3),
                "Viseme_FV": round(0.45 * norm_amp, 3),
                "Viseme_AA": 0.0,
                "Viseme_OH": 0.0,
                "Viseme_MBP": 0.0,
            }
        elif zcr < 0.06:
            # Rounded low vowel ("O"/"U")
            keys = {
                "Jaw_Open": round(0.62 * norm_amp, 3),
                "Viseme_OH": round(0.80 * norm_amp, 3),
                "Viseme_OO": round(0.35 * norm_amp, 3),
                "Viseme_AA": round(0.25 * norm_amp, 3),
                "Viseme_EE": 0.0,
                "Viseme_MBP": 0.0,
            }
        else:
            # Open vowel ("A")
            keys = {
                "Jaw_Open": round(0.82 * norm_amp, 3),
                "Viseme_AA": round(0.85 * norm_amp, 3),
                "Viseme_OH": round(0.18 * norm_amp, 3),
                "Viseme_EE": 0.0,
                "Viseme_MBP": 0.0,
            }
        b = blinks.get(f_num, 0.0)
        keys["Blink_L"] = b
        keys["Blink_R"] = b
        frames_out[str(f_num)] = keys

    return {
        "engine": "rms_envelope_fallback",
        "fps": fps,
        "duration_s": round(duration_s, 3),
        "total_frames": total_video_frames,
        "frames": frames_out,
    }


def generate_lipsync_curves(
    wav_path: str | Path | None,
    fps: int,
    fallback_duration_s: float,
    out_json: str | Path | None = None,
) -> dict:
    """Generate frame-by-frame Shape Key curves via Rhubarb CLI (if installed) or RMS WAV envelope."""
    if wav_path and Path(wav_path).exists():
        wp = Path(wav_path).resolve()
        rhubarb_bin = shutil.which("rhubarb")
        if rhubarb_bin:
            proc = subprocess.run(
                [rhubarb_bin, "-f", "json", str(wp)],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                rh = json.loads(proc.stdout)
                duration_s = float(rh.get("metadata", {}).get("duration", read_wav_duration_s(wp)))
                total_frames = max(int(round(duration_s * fps)), 1)
                blinks = _generate_natural_blinks(total_frames, fps)
                cues = rh.get("mouthCues", [])
                frames_out: dict[str, dict[str, float]] = {}
                for f_num in range(1, total_frames + 1):
                    t_sec = (f_num - 1) / float(fps)
                    shape = "X"
                    for cue in cues:
                        if cue["start"] <= t_sec < cue["end"]:
                            shape = cue["value"]
                            break
                    keys = dict(RHUBARB_TO_SHAPEKEYS.get(shape, RHUBARB_TO_SHAPEKEYS["X"]))
                    b = blinks.get(f_num, 0.0)
                    keys["Blink_L"] = b
                    keys["Blink_R"] = b
                    frames_out[str(f_num)] = keys
                result = {
                    "engine": "rhubarb_cli",
                    "fps": fps,
                    "duration_s": round(duration_s, 3),
                    "total_frames": total_frames,
                    "frames": frames_out,
                }
            else:
                result = _rms_lipsync_from_wav(wp, fps)
        else:
            result = _rms_lipsync_from_wav(wp, fps)
    else:
        # Silent / listening shot: blinks only
        total_frames = max(int(round(fallback_duration_s * fps)), 1)
        blinks = _generate_natural_blinks(total_frames, fps)
        frames_out = {
            str(f_num): {"Jaw_Open": 0.0, "Blink_L": blinks.get(f_num, 0.0), "Blink_R": blinks.get(f_num, 0.0)}
            for f_num in range(1, total_frames + 1)
        }
        result = {
            "engine": "silent_blink_only",
            "fps": fps,
            "duration_s": round(fallback_duration_s, 3),
            "total_frames": total_frames,
            "frames": frames_out,
        }

    if out_json:
        out_p = Path(out_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
