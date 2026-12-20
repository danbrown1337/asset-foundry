"""Movie Assembly Engine CLI: scaffold 100+ shots, batch lip-sync, resumable GPU render farm, and ffmpeg rough-cut stitcher.

Commands:
  # 1. Scaffold all shot .blend files + lip_sync.json curves from a movie manifest YAML
  python -m studio.shots.pipeline scaffold --manifest specs/movies/echoes_of_1928_pilot.yaml

  # 2. Run crash-resumable overnight GPU (or CPU) render queue
  python -m studio.shots.pipeline render-queue --manifest specs/movies/echoes_of_1928_pilot.yaml --profile animatic --device OPTIX

  # 3. Stitch all rendered shots + dialogue/music audio into a watchable rough-cut MP4
  python -m studio.shots.pipeline stitch --manifest specs/movies/echoes_of_1928_pilot.yaml --out builds/echoes_of_1928/rough_cut.mp4

  # 4. Print live production progress table across every shot
  python -m studio.shots.pipeline status --manifest specs/movies/echoes_of_1928_pilot.yaml
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from packages.blender_workers.runner import run_blender_script
from studio.shots.lipsync import generate_lipsync_curves, read_wav_duration_s
from studio.shots.schema import MovieManifest, ShotSpec, load_movie_manifest


def _resolve_optional_path(base_root: Path, rel_or_abs: str | None) -> Path | None:
    if not rel_or_abs:
        return None
    p = Path(rel_or_abs)
    return p if p.is_absolute() else (base_root / p).resolve()


def _load_state(state_path: Path) -> dict:
    if state_path.exists():
        return json.loads(state_path.read_text(encoding="utf-8"))
    return {"shots": {}, "updated_at": None}


def _save_state(state_path: Path, state: dict) -> None:
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _shot_dirs(manifest: MovieManifest, shot_id: str, profile: str = "animatic") -> tuple[Path, Path]:
    root = Path(manifest.studio_root).resolve()
    shot_dir = root / "shots" / manifest.movie_id / shot_id
    render_dir = root / "renders" / manifest.movie_id / profile / shot_id
    return shot_dir, render_dir


def cmd_scaffold(manifest: MovieManifest, only: set[str] | None = None, link_assets: bool = False) -> dict:
    root = Path(manifest.studio_root).resolve()
    state_path = root / "shots" / manifest.movie_id / "render_state.json"
    state = _load_state(state_path)

    results = {}
    for shot in manifest.shots:
        if only and shot.shot_id not in only:
            continue
        shot_dir, _ = _shot_dirs(manifest, shot.shot_id)
        shot_dir.mkdir(parents=True, exist_ok=True)

        wav_path = _resolve_optional_path(root, shot.dialogue_wav)
        duration_s = read_wav_duration_s(wav_path) if (wav_path and wav_path.exists()) else shot.duration_s
        lipsync_path = shot_dir / "lip_sync.json"
        ls_data = generate_lipsync_curves(wav_path, fps=manifest.fps, fallback_duration_s=duration_s, out_json=lipsync_path)

        shot_payload = shot.model_dump()
        shot_payload["fps"] = manifest.fps
        shot_payload["duration_s"] = ls_data["duration_s"]
        if shot.backdrop_image:
            bp = _resolve_optional_path(root, shot.backdrop_image)
            shot_payload["backdrop_image"] = str(bp) if bp else None
        shot_json = shot_dir / "shot_spec.json"
        shot_json.write_text(json.dumps(shot_payload, indent=2), encoding="utf-8")

        blend_path = shot_dir / f"{shot.shot_id}.blend"
        cli_args = [
            "--mode", "scaffold",
            "--shot-json", str(shot_json),
            "--lipsync-json", str(lipsync_path),
            "--studio-root", str(root),
            "--blend", str(blend_path),
        ]
        if link_assets:
            cli_args.append("--link-assets")

        print(f"=== Scaffolding {shot.shot_id} ({ls_data['total_frames']}f @ {manifest.fps}fps, lipsync={ls_data['engine']}) ===")
        res = run_blender_script("shot_builder.py", cli_args, timeout_s=300)
        for line in res.stdout.splitlines():
            if "SHOT_SCAFFOLD_OK" in line:
                print(line)

        state["shots"].setdefault(shot.shot_id, {})
        state["shots"][shot.shot_id].update(
            {
                "blend": str(blend_path),
                "lipsync_json": str(lipsync_path),
                "lipsync_engine": ls_data["engine"],
                "total_frames": ls_data["total_frames"],
                "duration_s": ls_data["duration_s"],
                "scaffolded": True,
            }
        )
        _save_state(state_path, state)
        results[shot.shot_id] = state["shots"][shot.shot_id]
    return results


def cmd_render_queue(
    manifest: MovieManifest,
    profile_name: str,
    device: str = "OPTIX",
    only: set[str] | None = None,
    max_shots: int | None = None,
    force: bool = False,
) -> dict:
    if profile_name not in manifest.render_profiles:
        raise ValueError(f"Unknown render profile '{profile_name}'. Available: {list(manifest.render_profiles)}")
    prof = manifest.render_profiles[profile_name]
    root = Path(manifest.studio_root).resolve()
    state_path = root / "shots" / manifest.movie_id / "render_state.json"
    state = _load_state(state_path)

    # Compute frame step cleanly if profile renders at lower animatic fps than master 24fps
    frame_step = max(1, int(round(manifest.fps / max(prof.fps, 1))))
    processed = 0
    summary = {}

    for shot in manifest.shots:
        if only and shot.shot_id not in only:
            continue
        if max_shots is not None and processed >= max_shots:
            break

        shot_dir, render_dir = _shot_dirs(manifest, shot.shot_id, profile=profile_name)
        blend_path = shot_dir / f"{shot.shot_id}.blend"
        if not blend_path.exists():
            raise FileNotFoundError(f"Shot blend not scaffolded yet: {blend_path}. Run 'scaffold' first.")

        render_dir.mkdir(parents=True, exist_ok=True)
        cli_args = [
            "--mode", "render",
            "--blend", str(blend_path),
            "--out-dir", str(render_dir),
            "--width", str(prof.width),
            "--height", str(prof.height),
            "--samples", str(prof.samples),
            "--fps", str(prof.fps),
            "--file-format", prof.file_format,
            "--device", device,
            "--frame-step", str(frame_step),
        ]
        if prof.single_layer_beauty:
            cli_args.append("--single-layer-beauty")
        if prof.use_denoising:
            cli_args.append("--use-denoising")
        if force:
            cli_args.append("--force")

        print(f"=== Rendering {shot.shot_id} [profile={profile_name}, {prof.width}x{prof.height}, {prof.samples}spp, step={frame_step}, dev={device}] ===")
        t0 = time.time()
        res = run_blender_script("shot_builder.py", cli_args, timeout_s=3600)
        elapsed = round(time.time() - t0, 1)
        for line in res.stdout.splitlines():
            if "SHOT_RENDER_OK" in line:
                print(line)

        ext = ".png" if prof.file_format == "PNG" else ".exr"
        frame_count = len(list(render_dir.glob(f"frame_*{ext}")))
        state["shots"].setdefault(shot.shot_id, {})
        state["shots"][shot.shot_id].setdefault("renders", {})[profile_name] = {
            "render_dir": str(render_dir),
            "frames_on_disk": frame_count,
            "frame_step": frame_step,
            "render_fps": manifest.fps / frame_step,
            "elapsed_s": elapsed,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
        _save_state(state_path, state)
        summary[shot.shot_id] = state["shots"][shot.shot_id]["renders"][profile_name]
        processed += 1

    return summary


def _escape_drawtext(text: str) -> str:
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def cmd_stitch(
    manifest: MovieManifest,
    profile_name: str,
    out_mp4: str | Path,
    burn_slate: bool = True,
    target_width: int = 960,
    target_height: int = 540,
) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required for stitching rough-cut MP4s.")

    prof = manifest.render_profiles[profile_name]
    frame_step = max(1, int(round(manifest.fps / max(prof.fps, 1))))
    effective_fps = manifest.fps / float(frame_step)
    root = Path(manifest.studio_root).resolve()
    out_path = Path(out_mp4).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_path.parent / f".stitch_tmp_{manifest.movie_id}_{profile_name}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True)

    clip_paths: list[Path] = []
    for shot in manifest.shots:
        _, render_dir = _shot_dirs(manifest, shot.shot_id, profile=profile_name)
        pngs = sorted(render_dir.glob("frame_*.png"))
        if not pngs:
            print(f"[skip] {shot.shot_id}: no rendered PNG frames in {render_dir}")
            continue

        # Create sequential symlinks so frame_step > 1 sequences feed ffmpeg cleanly
        seq_dir = tmp_dir / f"seq_{shot.shot_id}"
        seq_dir.mkdir()
        for idx, p in enumerate(pngs, start=1):
            (seq_dir / f"seq_{idx:04d}.png").symlink_to(p)

        clip_mp4 = tmp_dir / f"{shot.shot_id}.mp4"
        vf_parts = [
            "hqdn3d=5:4:8:6",
            f"scale={target_width}:{target_height}:flags=lanczos",
            "unsharp=3:3:0.4:3:3:0.0",
            "vignette=PI/5.2",
        ]
        if effective_fps < manifest.fps:
            vf_parts.append(f"minterpolate=fps={manifest.fps}:mi_mode=blend")
        if burn_slate:
            slate = _escape_drawtext(f"{manifest.title} | {shot.shot_id} ({shot.scene_id})")
            vf_parts.append(
                f"drawtext=text='{slate}':x=18:y=16:fontsize=16:fontcolor=white@0.78:box=1:boxcolor=black@0.45:boxborderw=6"
            )
            if shot.dialogue_text:
                sub = _escape_drawtext(shot.dialogue_text)
                vf_parts.append(
                    f"drawtext=text='{sub}':x=(w-text_w)/2:y=h-42:fontsize=19:fontcolor=0xF5EBD6:box=1:boxcolor=black@0.55:boxborderw=8"
                )

        vf_chain = ",".join(vf_parts)
        wav_path = _resolve_optional_path(root, shot.dialogue_wav)
        cmd = [ffmpeg, "-y", "-framerate", f"{effective_fps:.4f}", "-i", str(seq_dir / "seq_%04d.png")]
        if wav_path and wav_path.exists():
            cmd += ["-i", str(wav_path), "-c:a", "aac", "-b:a", "192k", "-shortest"]
        else:
            # Generate silent stereo audio track so concat always keeps uniform audio stream
            dur_s = len(pngs) / effective_fps
            cmd += ["-f", "lavfi", "-t", f"{dur_s:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100", "-c:a", "aac", "-b:a", "192k", "-shortest"]

        cmd += [
            "-vf", vf_chain,
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-r", str(manifest.fps),
            str(clip_mp4),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        clip_paths.append(clip_mp4)

    if not clip_paths:
        raise RuntimeError(f"No rendered shots found for profile '{profile_name}'. Run 'render-queue' first.")

    concat_list = tmp_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{c}'" for c in clip_paths) + "\n", encoding="utf-8")

    stitched_no_music = tmp_dir / "stitched_raw.mp4"
    subprocess.run(
        [
            ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(stitched_no_music),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    music_path = _resolve_optional_path(root, manifest.music_bed_wav)
    if music_path and music_path.exists():
        # Mix dialogue with subtle -14dB music bed
        subprocess.run(
            [
                ffmpeg, "-y", "-i", str(stitched_no_music), "-stream_loop", "-1", "-i", str(music_path),
                "-filter_complex", "[1:a]volume=0.22[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=1.5[aout]",
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                str(out_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    else:
        shutil.copy2(stitched_no_music, out_path)

    shutil.rmtree(tmp_dir, ignore_errors=True)
    print(f"MOVIE_STITCH_OK shots={len(clip_paths)} out={out_path} size_kb={out_path.stat().st_size // 1024}")
    return out_path


def cmd_status(manifest: MovieManifest, profile_name: str = "animatic") -> None:
    root = Path(manifest.studio_root).resolve()
    state = _load_state(root / "shots" / manifest.movie_id / "render_state.json")
    total_dur = 0.0
    total_frames = 0
    print(f"=== {manifest.title} ({manifest.movie_id}) | {len(manifest.shots)} shots @ {manifest.fps}fps ===")
    print(f"{'Shot ID':<14} {'Scene':<20} {'Sec':>5} {'Frames':>7} {'Blend':>7} {'Rendered('+profile_name+')':>18}")
    print("-" * 78)
    for shot in manifest.shots:
        s_info = state.get("shots", {}).get(shot.shot_id, {})
        dur = float(s_info.get("duration_s", shot.duration_s))
        f_cnt = int(s_info.get("total_frames", round(dur * manifest.fps)))
        total_dur += dur
        total_frames += f_cnt
        shot_dir, render_dir = _shot_dirs(manifest, shot.shot_id, profile=profile_name)
        has_blend = "YES" if (shot_dir / f"{shot.shot_id}.blend").exists() else "no"
        on_disk = len(list(render_dir.glob("frame_*.*"))) if render_dir.exists() else 0
        print(f"{shot.shot_id:<14} {shot.scene_id:<20} {dur:>5.1f} {f_cnt:>7d} {has_blend:>7} {on_disk:>18d}")
    print("-" * 78)
    print(f"TOTAL: {total_dur:.1f}s ({total_dur/60.0:.2f} min) | {total_frames} frames @ {manifest.fps}fps")


def main() -> None:
    parser = argparse.ArgumentParser(description="Asset Foundry Movie Assembly Engine")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sc = sub.add_parser("scaffold", help="Generate lip-sync curves and scaffold all shot .blend files")
    p_sc.add_argument("--manifest", required=True)
    p_sc.add_argument("--only", nargs="*")
    p_sc.add_argument("--link-assets", action="store_true")

    p_rq = sub.add_parser("render-queue", help="Run crash-resumable GPU/CPU batch render queue")
    p_rq.add_argument("--manifest", required=True)
    p_rq.add_argument("--profile", default="animatic")
    p_rq.add_argument("--device", choices=["OPTIX", "CUDA", "CPU"], default="OPTIX")
    p_rq.add_argument("--only", nargs="*")
    p_rq.add_argument("--max-shots", type=int, default=None)
    p_rq.add_argument("--force", action="store_true")

    p_st = sub.add_parser("stitch", help="Stitch rendered shots + audio into a rough-cut MP4")
    p_st.add_argument("--manifest", required=True)
    p_st.add_argument("--profile", default="animatic")
    p_st.add_argument("--out", required=True)
    p_st.add_argument("--no-slate", action="store_true")
    p_st.add_argument("--width", type=int, default=960)
    p_st.add_argument("--height", type=int, default=540)

    p_stat = sub.add_parser("status", help="Show movie production progress across all shots")
    p_stat.add_argument("--manifest", required=True)
    p_stat.add_argument("--profile", default="animatic")

    args = parser.parse_args()
    manifest = load_movie_manifest(args.manifest)

    if args.command == "scaffold":
        cmd_scaffold(manifest, only=set(args.only) if args.only else None, link_assets=args.link_assets)
    elif args.command == "render-queue":
        cmd_render_queue(
            manifest,
            profile_name=args.profile,
            device=args.device,
            only=set(args.only) if args.only else None,
            max_shots=args.max_shots,
            force=args.force,
        )
    elif args.command == "stitch":
        cmd_stitch(
            manifest,
            profile_name=args.profile,
            out_mp4=args.out,
            burn_slate=not args.no_slate,
            target_width=args.width,
            target_height=args.height,
        )
    elif args.command == "status":
        cmd_status(manifest, profile_name=args.profile)


if __name__ == "__main__":
    main()
