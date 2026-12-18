"""Asset Foundry CLI (`foundry list`, `build`, `qa`, `publish`, `pull`, `dev`)."""

from __future__ import annotations

from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from packages.core.dag import PipelineRunner
from packages.core.schema import StageName
from packages.core.storage import (
    ensure_workspace_dirs,
    list_manifests,
    load_manifest,
    publish_build,
    sync_lockfile,
)

app = typer.Typer(name="foundry", help="Asset Foundry — Hybrid 2D-to-3D Asset Compiler for Games & Film")
console = Console()


@app.command("list")
def cmd_list() -> None:
    """List all declared asset manifests in specs/assets/."""
    ensure_workspace_dirs()
    runner = PipelineRunner()
    table = Table(title="Asset Foundry Catalog")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Name", style="bold")
    table.add_column("Category")
    table.add_column("Mode")
    table.add_column("Height")
    table.add_column("Latest QA")

    for m in list_manifests():
        latest = runner.get_latest_build(m.id)
        qa = latest.qa_report.overall_status.value.upper() if latest and latest.qa_report else "UNBUILT"
        table.add_row(m.id, m.name, m.category.value, m.mesh_3d.mode.value, f"{m.mesh_3d.target_height_m:.2f}m", qa)
    console.print(table)


@app.command("build")
def cmd_build(
    asset_id: str = typer.Argument(..., help="Asset ID (or 'all' to build every asset)"),
    from_stage: StageName | None = typer.Option(None, "--from-stage", help="Re-run from a specific DAG stage"),
    force: bool = typer.Option(False, "--force", help="Bypass stage artifact cache"),
) -> None:
    """Compile an asset through the 2D-to-3D + Film USD + Game GLB pipeline."""
    ensure_workspace_dirs()
    runner = PipelineRunner()
    targets = [m.id for m in list_manifests()] if asset_id == "all" else [asset_id]

    for aid in targets:
        manifest = load_manifest(aid)
        console.print(f"\n[bold cyan]Building {manifest.name}[/] ({manifest.id} v{manifest.version})...")
        record = runner.run(manifest, from_stage=from_stage, force_rebuild=force)
        for st in record.stages:
            tag = "[yellow]CACHED[/]" if st.cache_hit else "[green]DONE[/]"
            console.print(f"  {tag} {st.stage.value:<18} {st.duration_ms:>4}ms  {st.message}")
        if record.qa_report:
            console.print(
                f"  [bold]QA:[/] {record.qa_report.overall_status.value.upper()} "
                f"({record.qa_report.passed} pass, {record.qa_report.warned} warn, {record.qa_report.failed} fail)"
            )


@app.command("publish")
def cmd_publish(asset_id: str = typer.Argument(..., help="Asset ID to publish to local registry")) -> None:
    """Publish a validated build into .foundry_registry/<id>/<version>/."""
    runner = PipelineRunner()
    manifest = load_manifest(asset_id)
    latest = runner.get_latest_build(asset_id)
    if latest is None:
        latest = runner.run(manifest)
    meta = publish_build(manifest, latest.outputs)
    console.print(f"[green]Published[/] {meta['asset_id']}@{meta['version']} ({len(meta['files'])} files)")


@app.command("pull")
def cmd_pull(lockfile: Path = typer.Argument(..., help="Path to downstream foundry.lock.json")) -> None:
    """Sync pinned Game or Film asset bundles into a downstream repo via foundry.lock.json."""
    synced = sync_lockfile(lockfile)
    for item in synced:
        console.print(
            f"[green]Synced[/] {item['asset_id']}@{item['version']} [{item['profile']}] -> {item['dest']}"
        )


@app.command("dev")
def cmd_dev(
    host: str = typer.Option("0.0.0.0", "--host"),
    port: int = typer.Option(8420, "--port"),
) -> None:
    """Start the Asset Foundry Interactive Studio server."""
    console.print(f"[bold cyan]Asset Foundry Studio[/] running at http://localhost:{port}")
    uvicorn.run("apps.api.main:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    app()
