"""Headless Blender worker dispatcher + production bpy scripts.

Automatically uses headless Blender (`blender --background --python ...`) when installed on
the workstation, and reports availability to the Studio UI.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def find_blender_binary() -> str | None:
    env_bin = os.getenv("BLENDER_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    return shutil.which("blender")


def run_blender_script(script_name: str, args: list[str], timeout_s: int = 300) -> subprocess.CompletedProcess[str]:
    blender = find_blender_binary()
    if not blender:
        raise RuntimeError("Blender binary not found. Install Blender 4.x or set BLENDER_BIN.")
    script_path = Path(__file__).parent / script_name
    cmd = [blender, "--background", "--factory-startup", "--python", str(script_path), "--", *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=True)
