"""Tests for skills/render-mermaid/render_mermaid.py: how npx is found and how
the rendered file is opened (no Node, no viewer)."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest
import typer

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "render-mermaid" / "render_mermaid.py"
_spec = importlib.util.spec_from_file_location("render_mermaid", SCRIPT)
assert _spec and _spec.loader
rm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rm)


@pytest.fixture()
def calls(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[list[str]]:
    """Record subprocess.run calls; keep all output inside tmp_path."""
    seen: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(rm.subprocess, "run", fake_run)
    monkeypatch.setattr(rm, "_output_dir", lambda: tmp_path)
    monkeypatch.setattr(rm, "_puppeteer_config", lambda: tmp_path / "puppeteer.json")
    return seen


def test_render_runs_the_npx_that_which_found(monkeypatch: pytest.MonkeyPatch, calls: list[list[str]]) -> None:
    # On Windows npx is npx.cmd, which subprocess cannot start by the bare name.
    monkeypatch.setattr(rm.shutil, "which", lambda name: "C:/node/npx.cmd" if name == "npx" else None)

    rm._render(Path("d.mmd"), "pdf")

    assert calls[0][0] == "C:/node/npx.cmd"


def test_render_without_npx_says_so(
    monkeypatch: pytest.MonkeyPatch, calls: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rm.shutil, "which", lambda name: None)

    with pytest.raises(typer.Exit) as exc:
        rm._render(Path("d.mmd"), "pdf")

    assert exc.value.exit_code != 0
    assert "npx not found" in capsys.readouterr().err
    assert calls == []


def test_windows_opens_with_startfile(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    opened: list[str] = []
    monkeypatch.setattr(rm.sys, "platform", "win32")
    monkeypatch.setattr(rm.os, "startfile", opened.append, raising=False)
    monkeypatch.setattr(rm.subprocess, "Popen", lambda *a, **k: pytest.fail("Popen used on Windows"))

    rm._open_detached(tmp_path / "d.pdf")

    assert opened == [str(tmp_path / "d.pdf")]


def test_windows_open_failure_still_reports_the_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_viewer(path: str) -> None:
        raise OSError("no application is associated")

    monkeypatch.setattr(rm.sys, "platform", "win32")
    monkeypatch.setattr(rm.os, "startfile", no_viewer, raising=False)

    rm._open_detached(tmp_path / "d.pdf")

    assert str(tmp_path / "d.pdf") in capsys.readouterr().err
