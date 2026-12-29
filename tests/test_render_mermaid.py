"""Tests for skills/render-mermaid/render_mermaid.py: how npx is found and how
the rendered file is opened (no Node, no viewer)."""

from __future__ import annotations

import importlib.util
import io
import subprocess
from pathlib import Path

import pytest
import typer

from plugin_layout import PLUGINS

SCRIPT = PLUGINS["workbench"] / "skills" / "render-mermaid" / "render_mermaid.py"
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


@pytest.mark.parametrize("char", ["&", "|", "<", ">", "^", "%", '"'])
def test_windows_refuses_an_input_path_cmd_would_interpret(
    monkeypatch: pytest.MonkeyPatch, calls: list[list[str]], capsys: pytest.CaptureFixture[str], char: str
) -> None:
    monkeypatch.setattr(rm.sys, "platform", "win32")
    monkeypatch.setattr(rm.shutil, "which", lambda name: "C:/node/npx.cmd")

    with pytest.raises(typer.Exit) as exc:
        rm._render(Path(f"a{char}b.mmd"), "pdf")

    assert exc.value.exit_code != 0
    assert "cmd.exe" in capsys.readouterr().err
    assert calls == []


def test_windows_refuses_an_output_path_cmd_would_interpret(
    monkeypatch: pytest.MonkeyPatch, calls: list[list[str]], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(rm.sys, "platform", "win32")
    monkeypatch.setattr(rm.shutil, "which", lambda name: "C:/node/npx.cmd")
    monkeypatch.setattr(rm, "_output_dir", lambda: tmp_path / "R&D")

    with pytest.raises(typer.Exit):
        rm._render(Path("d.mmd"), "pdf")

    assert "R&D" in capsys.readouterr().err
    assert calls == []


def test_other_platforms_accept_those_characters(monkeypatch: pytest.MonkeyPatch, calls: list[list[str]]) -> None:
    monkeypatch.setattr(rm.sys, "platform", "linux")
    monkeypatch.setattr(rm.shutil, "which", lambda name: "/usr/bin/npx")

    rm._render(Path("R&D.mmd"), "pdf")

    assert len(calls) == 1


def test_windows_refuses_a_stdin_name_before_writing_it(
    monkeypatch: pytest.MonkeyPatch, calls: list[list[str]], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # "|" cannot be in a Windows file name, so the write would fail first.
    monkeypatch.setattr(rm.sys, "platform", "win32")
    monkeypatch.setattr(rm.sys, "stdin", io.StringIO("graph TD; A-->B"))
    monkeypatch.setattr(rm.tempfile, "gettempdir", lambda: str(tmp_path))

    with pytest.raises(typer.Exit):
        rm.from_stdin(name="a|b", fmt="pdf", open_after=False)

    assert "cmd.exe" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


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
