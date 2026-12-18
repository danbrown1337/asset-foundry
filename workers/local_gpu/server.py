"""Turnkey Local Home-GPU 2D-to-3D Worker Server for Asset Foundry.

Supports both 16 GB VRAM cards (Hunyuan3D 2.0 / TripoSG) and 24 GB+ VRAM cards (TRELLIS.2 / Hunyuan3D 2.1).
Run this on your home NVIDIA machine and set LOCAL_GPU_URL=http://<host>:8500 in Asset Foundry.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

app = FastAPI(title="Asset Foundry Local GPU Worker", version="0.1.0")

BACKEND = os.getenv("LOCAL_GPU_BACKEND", "trellis2")  # trellis2 | hunyuan3d_21 | hunyuan3d_20 | triposg


def _detect_gpu() -> dict[str, Any]:
    try:
        import torch  # type: ignore[import-not-found]

        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            return {
                "cuda": True,
                "device": props.name,
                "vram_gb": round(props.total_memory / (1024**3), 1),
            }
    except Exception:
        pass
    return {"cuda": False, "device": "cpu", "vram_gb": 0.0}


@app.get("/health")
def health() -> dict[str, Any]:
    gpu = _detect_gpu()
    recommended = "trellis2" if gpu["vram_gb"] >= 22 else ("hunyuan3d_20" if gpu["vram_gb"] >= 12 else "triposr")
    return {
        "status": "ok",
        "backend": BACKEND,
        "recommended_for_gpu": recommended,
        "gpu": gpu,
    }


def _run_trellis2(front_path: Path, out_glb: Path) -> None:
    """Runs Microsoft TRELLIS.2 (MIT, 24 GB+ VRAM) -> full PBR .glb."""
    from PIL import Image
    from trellis2.pipelines import Trellis2ImageTo3DPipeline  # type: ignore[import-not-found]

    pipe = Trellis2ImageTo3DPipeline.from_pretrained("microsoft/TRELLIS.2-4B")
    pipe.cuda()
    mesh = pipe.run(Image.open(front_path).convert("RGBA"))[0]
    mesh.export(str(out_glb))


def _run_hunyuan3d(front_path: Path, out_glb: Path, low_vram: bool = True) -> None:
    """Runs Tencent Hunyuan3D 2.0 / 2.1 (16 GB w/ offload or 24 GB+ full PBR) -> textured .glb."""
    from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline  # type: ignore[import-not-found]
    from hy3dgen.texgen import Hunyuan3DPaintPipeline  # type: ignore[import-not-found]
    from PIL import Image

    model_repo = "tencent/Hunyuan3D-2.1" if BACKEND == "hunyuan3d_21" else "tencent/Hunyuan3D-2"
    shape_pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(model_repo)
    if low_vram and hasattr(shape_pipe, "enable_model_cpu_offload"):
        shape_pipe.enable_model_cpu_offload()
    img = Image.open(front_path).convert("RGBA")
    mesh = shape_pipe(image=img, num_inference_steps=28)[0]

    paint_pipe = Hunyuan3DPaintPipeline.from_pretrained(model_repo)
    if low_vram and hasattr(paint_pipe, "enable_model_cpu_offload"):
        paint_pipe.enable_model_cpu_offload()
    textured = paint_pipe(mesh, image=img)
    textured.export(str(out_glb))


@app.post("/generate")
async def generate_3d(
    front: UploadFile = File(...),
    side: UploadFile | None = File(None),
    back: UploadFile | None = File(None),
    quad: bool = Form(True),
) -> FileResponse:
    """Accepts cropped orthographic plates and returns a textured PBR .glb for Asset Foundry post-processing."""
    tmp = Path(tempfile.mkdtemp(prefix="foundry_gpu_"))
    front_path = tmp / "front.png"
    front_path.write_bytes(await front.read())
    if side is not None:
        (tmp / "side.png").write_bytes(await side.read())
    if back is not None:
        (tmp / "back.png").write_bytes(await back.read())

    out_glb = tmp / "local_raw.glb"
    gpu = _detect_gpu()
    low_vram = gpu["vram_gb"] < 22.0

    try:
        if BACKEND == "trellis2":
            _run_trellis2(front_path, out_glb)
        elif BACKEND in ("hunyuan3d_20", "hunyuan3d_21"):
            _run_hunyuan3d(front_path, out_glb, low_vram=low_vram)
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported LOCAL_GPU_BACKEND: {BACKEND}")
    except ImportError as exc:
        raise HTTPException(
            status_code=501,
            detail=(
                f"Local GPU backend '{BACKEND}' python package not installed on this machine ({exc}). "
                f"See docs/TRIPO_REPLICATION_BLUEPRINT.md for install commands."
            ),
        ) from exc

    if not out_glb.exists():
        raise HTTPException(status_code=500, detail="Local GPU backend finished without writing output GLB.")
    return FileResponse(out_glb, media_type="model/gltf-binary", filename="local_raw.glb")
