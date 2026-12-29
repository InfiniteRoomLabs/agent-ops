"""Tests for scripts/irl_beads.py: pure helpers, the hook contract, and the
init sequence driven through a fake runner (no network, no real bd)."""

from __future__ import annotations

import argparse
import io
import json
from pathlib import Path

import pytest

import irl_beads as ib

BD_CONFIG = """# Beads Configuration File
# - linear.api_key  → use LINEAR_API_KEY env var instead
# export:
#   auto: false
sync:
    remote: "git+ssh://git@github.com/example-org/example-repo.git"
"""



BASE = Path(__file__).resolve().parent


def _g(command: str, irl: bool, cwd: Path | None = None, root: Path | None = None) -> tuple[bool, str]:
    """evaluate_guard with a stand-in for "is this directory an IRL project"."""
    return ib.evaluate_guard(command, cwd or BASE, (lambda d: root or BASE) if irl else (lambda d: None))


class TestNames:
    @pytest.mark.parametrize("url,expected", [
        ("git@github.com:Org/my-repo.git", "my-repo"),
        ("https://github.com/Org/my-repo", "my-repo"),
        ("ssh://git@host:30022/org/x.git/", "x"),
    ])
    def test_repo_name_from_remote(self, url: str, expected: str) -> None:
        assert ib.repo_name_from_remote(url) == expected

    @pytest.mark.parametrize("name,db,prefix", [
        ("infinite-room-labs-infra", "infinite_room_labs_infra", "infra"),
        ("xchange-ports", "xchange_ports", "xp"),
        ("agent-ops", "agent_ops", "agentops"),
        ("claudesync", "claudesync", "claudesync"),
        ("9lives.app", "p_9lives_app", "9a"),
    ])
    def test_database_and_prefix(self, name: str, db: str, prefix: str) -> None:
        assert ib.database_name(name) == db
        assert ib.DB_NAME_RE.match(db)
        assert ib.issue_prefix(name) == prefix

    def test_unusable_name_raises(self) -> None:
        with pytest.raises(ValueError):
            ib.database_name("---")


class TestConfig:
    def test_privatize_drops_sync_and_pins_the_service(self) -> None:
        out = ib.privatize_config(BD_CONFIG, "h.example", 30307, "db1")
        blocks = ib.top_level_blocks(out)
        assert "sync" not in blocks
        assert blocks["export"]["auto"] == "false"
        assert blocks["dolt"] == {"auto-start": "false", "host": "h.example", "port": "30307"}
        assert "# Beads Configuration File" in out
        assert out.isascii()

    def test_privatize_is_idempotent(self) -> None:
        once = ib.privatize_config(BD_CONFIG, "h.example", 30307, "db1")
        assert ib.privatize_config(once, "h.example", 30307, "db1") == once

    def test_privatize_replaces_a_block_written_by_1x(self) -> None:
        """1.x named another plugin in the marker; a second block would follow it."""
        once = ib.privatize_config(BD_CONFIG, "h.example", 30307, "db1")
        old = once.replace("managed by irl:", "managed by agency:")
        assert old != once
        assert ib.privatize_config(old, "h.example", 30307, "db1") == once

    def test_privatize_keeps_unrelated_blocks(self) -> None:
        out = ib.privatize_config("audit:\n    enabled: true\ndolt:\n    host: old\n", "h", 1, "d")
        blocks = ib.top_level_blocks(out)
        assert blocks["audit"] == {"enabled": "true"}
        assert blocks["dolt"]["host"] == "h"

    def test_strip_metadata_port(self) -> None:
        out = json.loads(ib.strip_metadata_port('{"dolt_server_port": 30307, "dolt_database": "d"}'))
        assert out == {"dolt_database": "d"}


class TestCredentials:
    def test_upsert_replaces_only_its_section(self) -> None:
        text = "[other:1]\npassword = keep\n\n[h:2]\npassword = old\n"
        out = ib.credentials_upsert(text, "[h:2]", "new")
        assert ib.credentials_get(out, "[h:2]") == "new"
        assert ib.credentials_get(out, "[other:1]") == "keep"
        assert out.count("[h:2]") == 1

    def test_upsert_into_empty(self) -> None:
        assert ib.credentials_upsert("", "[h:2]", "pw") == "[h:2]\npassword = pw\n"

    def test_get_missing(self) -> None:
        assert ib.credentials_get("[a:1]\npassword = x\n", "[b:2]") == ""


class TestDocs:
    def test_upsert_marked_appends_then_replaces(self) -> None:
        first = ib.upsert_marked("# Title\n", "one")
        assert first.startswith("# Title\n\n") and "one" in first
        second = ib.upsert_marked(first + "\ntail\n", "two")
        assert "one" not in second and "two" in second and second.endswith("tail\n")
        assert second.count(ib.DOC_BEGIN) == 1

    def test_doc_block_is_ascii_and_short(self) -> None:
        block = ib.doc_block("xp", "xchange_ports")
        assert block.isascii()
        assert len(block.splitlines()) <= 10

    def test_merge_gitignore_idempotent(self) -> None:
        once = ib.merge_gitignore("node_modules/\n")
        assert ".beads/issues.jsonl" in once
        assert ib.merge_gitignore(once) == once


class TestGuard:
    @pytest.mark.parametrize("command", [
        "bd dolt push",
        "cd repo && bd dolt push origin main",
        "bd dolt remote add origin git+ssh://git@github.com/o/r.git",
        "bd config set sync.remote git+ssh://x",
        "bd config set export.auto true",
        "bd export",
        "bd export -o .beads/issues.jsonl",
    ])
    def test_blocks_publishing_commands_in_irl_projects(self, command: str) -> None:
        allow, reason = _g(command, True)
        assert not allow and reason

    @pytest.mark.parametrize("command", [
        "bd ready",
        "bd config set export.auto false",
        "bd export -o ../issues.jsonl",
        "bd dolt remote list",
        "git push origin main",
        "IRL_BEADS_OVERRIDE=1 bd dolt push",
    ])
    def test_allows_everything_else(self, command: str) -> None:
        assert _g(command, True) == (True, "")

    def test_publishing_rules_only_apply_to_irl_projects(self) -> None:
        assert _g("bd dolt push", False) == (True, "")

    def test_bd_edit_is_blocked_everywhere(self) -> None:
        assert not _g("bd edit abc-1", False)[0]
        assert _g("bd update abc-1 --notes edit", False)[0]

    def test_hook_exit_codes(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                             capsys: pytest.CaptureFixture[str]) -> None:
        (tmp_path / ".beads").mkdir()
        (tmp_path / ".beads" / "config.yaml").write_text(
            ib.config_block(ib.HOST, ib.PORT, "d"), encoding="utf-8")

        def fire(command: str) -> int:
            payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(tmp_path)}
            monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
            return ib.main(["guard"])

        assert fire("bd dolt push") == 2
        assert "blocked" in capsys.readouterr().err
        assert fire("bd ready") == 0
        assert fire("ls") == 0


class TestSessionStart:
    def test_silent_outside_irl_projects(self) -> None:
        assert ib.session_start_text(None, True) == ""

    def test_short_and_flags_missing_password(self, tmp_path: Path) -> None:
        text = ib.session_start_text(tmp_path, False)
        assert len(text.splitlines()) == 3 and "no password" in text

    def test_defers_to_a_project_bd_prime_hook(self, tmp_path: Path) -> None:
        (tmp_path / ".claude").mkdir()
        (tmp_path / ".claude" / "settings.json").write_text('{"x": "bd prime --hook-json"}', encoding="utf-8")
        assert len(ib.session_start_text(tmp_path, True).splitlines()) == 1

    def test_find_project_requires_the_irl_host(self, tmp_path: Path) -> None:
        beads = tmp_path / ".beads"
        beads.mkdir()
        (beads / "config.yaml").write_text("dolt:\n    host: 127.0.0.1\n", encoding="utf-8")
        assert ib.find_project(tmp_path) is None
        (beads / "config.yaml").write_text(ib.config_block(ib.HOST, ib.PORT, "d"), encoding="utf-8")
        sub = tmp_path / "a" / "b"
        sub.mkdir(parents=True)
        assert ib.find_project(sub) == tmp_path


class FakeBd:
    """Stands in for git and bd; records calls and mimics bd init's side effects."""

    def __init__(self, root: Path, existing_issues: int = 0, stored_prefix: str = "") -> None:
        self.root, self.calls = root, []
        self.existing_issues, self.stored_prefix = existing_issues, stored_prefix
        self.head, self.remotes = "aaa", ["origin"]
        self.settings_ignored = False
        self.ignored: set[str] = set()
        self.add_fails = False
        self.dirty = ""

    def __call__(self, cmd, cwd=None, env=None, timeout=120) -> ib.Result:  # noqa: ANN001
        self.calls.append(list(cmd))
        c = " ".join(cmd)
        if c == "git rev-parse --show-toplevel":
            return ib.Result(0, str(self.root))
        if c == "git remote get-url origin":
            return ib.Result(0, "git@github.com:Org/xchange-ports.git\n")
        if c.startswith("git rev-parse --verify"):
            return ib.Result(0, self.head)
        if c.startswith("bd init"):
            assert env and env.get(ib.FNOX_KEY) == "s3cret"
            assert "s3cret" not in c
            beads = self.root / ".beads"
            beads.mkdir()
            (beads / "config.yaml").write_text(BD_CONFIG, encoding="utf-8")
            (beads / "metadata.json").write_text(json.dumps({
                "dolt_server_host": ib.HOST, "dolt_server_port": ib.PORT,
                "dolt_database": cmd[cmd.index("--database") + 1]}), encoding="utf-8")
            self.head = "bbb"
            return ib.Result(0)
        if c.startswith("git log --format=%s"):
            made = "bd init: initialize beads issue tracking\nbd: clear sync.remote\n"
            return ib.Result(0, made if self.head != "aaa" else "")
        if c.startswith("git reset --soft"):
            self.head = cmd[-1]
            return ib.Result(0)
        if c == "bd dolt remote list":
            return ib.Result(0, "".join(f"{r}   git+ssh://git@github.com/Org/x.git\n" for r in self.remotes))
        if c.startswith("bd dolt remote remove"):
            self.remotes.remove(cmd[-1])
            return ib.Result(0)
        if c == "bd config get issue_prefix":
            return ib.Result(0, (self.stored_prefix or "xp") + "\n")
        if c.startswith("bd sql"):
            return ib.Result(0, f"COUNT(*)\n{self.existing_issues}\n")
        if c.startswith("git ls-remote"):
            return ib.Result(0, "")
        if c.startswith("git check-ignore"):
            hit = [p for p in cmd[4:] if p in self.ignored
                   or (self.settings_ignored and p == ".claude/settings.json")]
            return ib.Result(0 if hit else 1, "".join(f".gitignore:8:*.json\t{p}\n" for p in hit))
        if c.startswith("git add"):
            return ib.Result(1 if self.add_fails else 0, "", "fatal: Unable to create index.lock" if self.add_fails else "")
        if c == "git branch --show-current":
            return ib.Result(0, "feat/x\n")
        if c == "git status --porcelain":
            return ib.Result(0, self.dirty)
        return ib.Result(0)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(ib.FNOX_KEY, "s3cret")
    monkeypatch.setattr(ib, "reachable", lambda *a, **k: True)
    monkeypatch.setattr(ib, "find_exe", lambda name, cwd=None: name)
    (tmp_path / "CLAUDE.md").write_text("# Demo\n", encoding="utf-8")
    return tmp_path


def _args(**kw: object) -> argparse.Namespace:
    return argparse.Namespace(**{"prefix": None, "database": None, "dry_run": False, **kw})


class TestInit:
    def test_fresh_init_ends_private_and_uncommitted(self, project: Path) -> None:
        fake = FakeBd(project)
        rep = ib.cmd_init(_args(), fake)
        assert rep.rc == 0, rep.render()
        init = next(c for c in fake.calls if c[:2] == ["bd", "init"])
        assert init[init.index("--database") + 1] == "xchange_ports"
        assert init[init.index("-p") + 1] == "xp"
        assert {"--skip-agents", "--skip-hooks", "--external", "--non-interactive"} <= set(init)
        assert fake.head == "aaa", "bd's own commit must be taken back"
        assert fake.remotes == [], "the Dolt remote bd init adds must be removed"
        blocks = ib.top_level_blocks((project / ".beads/config.yaml").read_text(encoding="utf-8"))
        assert "sync" not in blocks and blocks["dolt"]["host"] == ib.HOST
        assert "dolt_server_port" not in (project / ".beads/metadata.json").read_text(encoding="utf-8")
        assert (project / ".beads/dolt-server.port").read_text(encoding="utf-8") == str(ib.PORT)
        assert ib.DOC_BEGIN in (project / "CLAUDE.md").read_text(encoding="utf-8")
        assert not any(c[:2] == ["git", "commit"] for c in fake.calls)
        out = rep.render()
        assert "s3cret" not in out and "private: ok" in out and "irl_dolt_instances" in out

    def test_existing_database_is_reported_not_hidden(self, project: Path) -> None:
        rep = ib.cmd_init(_args(), FakeBd(project, existing_issues=7, stored_prefix="zzt"))
        assert "ATTACHED" in rep.render() and "7 issues" in rep.render()

    def test_rerun_repairs_without_reinitializing(self, project: Path) -> None:
        ib.cmd_init(_args(), FakeBd(project))
        again = FakeBd(project)
        again.remotes = []
        rep = ib.cmd_init(_args(), again)
        assert rep.rc == 0
        assert not any(c[:2] == ["bd", "init"] for c in again.calls)
        assert (project / "CLAUDE.md").read_text(encoding="utf-8").count(ib.DOC_BEGIN) == 1

    def test_refuses_a_project_tracked_elsewhere(self, project: Path) -> None:
        (project / ".beads").mkdir()
        (project / ".beads/metadata.json").write_text('{"dolt_mode": "embedded"}', encoding="utf-8")
        fake = FakeBd(project)
        rep = ib.cmd_init(_args(), fake)
        assert rep.rc == 3 and not any(c[0] == "bd" for c in fake.calls)

    def test_unreachable_service_asks_for_the_tailnet(self, project: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(ib, "reachable", lambda *a, **k: False)
        rep = ib.cmd_init(_args(), FakeBd(project))
        assert rep.rc == 3 and "tailnet" in rep.render()

    def test_dry_run_changes_nothing(self, project: Path) -> None:
        fake = FakeBd(project)
        rep = ib.cmd_init(_args(dry_run=True), fake)
        assert rep.rc == 0 and not (project / ".beads").exists()

    def test_verify_flags_a_leftover_remote_and_export(self, project: Path) -> None:
        ib.cmd_init(_args(), FakeBd(project))
        (project / ".beads/issues.jsonl").write_text("{}", encoding="utf-8")
        fake = FakeBd(project)
        rep = ib.Report()
        ib.verify(project, rep, fake)
        assert rep.rc == 1 and "issues.jsonl" in rep.render() and "Dolt remote" in rep.render()


class TestFindExe:
    def test_refuses_a_program_planted_in_the_working_directory(
            self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        planted = tmp_path / "repo"
        safe = tmp_path / "bin"
        for d in (planted, safe):
            d.mkdir()
        for d in (planted, safe):
            for name in ("fakebd", "fakebd.exe"):
                f = d / name
                f.write_text("", encoding="utf-8")
                f.chmod(0o755)
        monkeypatch.chdir(planted)
        monkeypatch.setenv("PATHEXT", ".EXE")
        monkeypatch.setenv("PATH", ib.os.pathsep.join([".", str(planted), str(safe)]))
        found = ib.find_exe("fakebd")
        assert found and Path(found).resolve().parent == safe.resolve()
        monkeypatch.setenv("PATH", ib.os.pathsep.join([".", str(planted)]))
        assert ib.find_exe("fakebd") is None

    def test_refuses_a_program_inside_the_target_directory(
            self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        for name in ("fakebd", "fakebd.exe"):
            (repo / name).write_text("", encoding="utf-8")
            (repo / name).chmod(0o755)
        monkeypatch.setenv("PATHEXT", ".EXE")
        monkeypatch.setenv("PATH", str(repo))
        assert ib.find_exe("fakebd", repo) is None


class TestReviewFixes:
    @pytest.mark.parametrize("command", [
        "  bd edit abc-1",
        "cd x\nbd edit abc-1",
        "(bd edit abc-1)",
        "bd --db x edit abc-1",
    ])
    def test_bd_edit_spellings_are_blocked(self, command: str) -> None:
        assert not _g(command, False)[0]

    @pytest.mark.parametrize("command", [
        'bd config set export.auto "true"',
        'bd config set "sync.remote" git+ssh://x',
        "bd --db x export",
        "bd export -o $PWD/issues.jsonl",
        "BEADS_ACTOR=me bd dolt push",
    ])
    def test_publishing_spellings_are_blocked(self, command: str) -> None:
        assert not _g(command, True)[0]

    @pytest.mark.parametrize("command", [
        'bd create --title "ban bd dolt push" --description "never bd edit"',
        'git commit -m "bd: block dolt push"',
        "bd config set export.auto false",
    ])
    def test_quoted_text_is_not_a_command(self, command: str) -> None:
        assert _g(command, True) == (True, "")

    def test_export_target_must_be_outside_the_project(self, tmp_path: Path) -> None:
        root = tmp_path / "repo"
        root.mkdir()
        inside = _g(f"bd export -o {root.as_posix()}/x.jsonl", True, root, root)
        outside = _g(f"bd export -o {tmp_path.as_posix()}/x.jsonl", True, root, root)
        assert not inside[0] and outside[0]
        assert not _g("bd export -o sub/x.jsonl", True, root, root)[0]

    def test_guard_follows_cd_into_a_project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                             capsys: pytest.CaptureFixture[str]) -> None:
        project = tmp_path / "work" / "proj"
        (project / ".beads").mkdir(parents=True)
        (project / ".beads" / "config.yaml").write_text(ib.config_block(ib.HOST, ib.PORT, "d"), encoding="utf-8")

        def fire(command: str) -> int:
            payload = {"tool_input": {"command": command}, "cwd": str(tmp_path)}
            monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
            return ib.main(["guard"])

        assert fire("cd work/proj && bd dolt push") == 2
        assert fire(f"bd -C {project.as_posix()} dolt push") == 2
        assert fire("cd work && bd dolt push") == 0
        capsys.readouterr()

    def test_password_under_a_json_key_is_found(self, project: Path) -> None:
        ib.cmd_init(_args(), FakeBd(project))
        meta = project / ".beads/metadata.json"
        meta.write_text('{"dolt_server_password": "hunter2"}', encoding="utf-8")
        fake = FakeBd(project)
        fake.remotes = []
        rep = ib.Report()
        ib.verify(project, rep, fake)
        assert "metadata.json carries a password" in rep.render()

    def test_remote_list_fails_closed(self) -> None:
        assert ib.dolt_remotes(ib.Result(1, "")) == ([], False)
        assert ib.dolt_remotes(ib.Result(0, "No remotes configured.\n")) == ([], True)
        assert ib.dolt_remotes(ib.Result(0, "origin: git+ssh://x\n| weird | table |\n"))[0] == ["origin", "|"]

    def test_unborn_branch_gets_bds_commits_removed(self, project: Path) -> None:
        fake = FakeBd(project)
        fake.head = ""
        rep = ib.cmd_init(_args(), fake)
        assert ["git", "update-ref", "-d", "HEAD"] in fake.calls, rep.render()

    def test_dry_run_never_touches_credentials(self, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv(ib.FNOX_KEY)
        monkeypatch.setattr(ib, "stored_password", lambda: "")
        monkeypatch.setattr(ib, "write_credentials", lambda pw: pytest.fail("dry-run wrote credentials"))
        fake = FakeBd(project)
        rep = ib.cmd_init(_args(dry_run=True), fake)
        assert rep.rc == 0 and not any(c[0] in ("fnox", "bw") for c in fake.calls)

    def test_stale_password_is_replaced_once(self, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        ib.cmd_init(_args(), FakeBd(project))
        monkeypatch.delenv(ib.FNOX_KEY)
        monkeypatch.setattr(ib, "stored_password", lambda: "old")
        written: list[str] = []
        monkeypatch.setattr(ib, "write_credentials", lambda pw: written.append(pw) or [])

        class Rotated(FakeBd):
            def __call__(self, cmd, cwd=None, env=None, timeout=120):  # noqa: ANN001
                if list(cmd) == ["bd", "dolt", "test"]:
                    return ib.Result(1, "", "Access denied")
                if cmd[0] == "fnox":
                    return ib.Result(0, "new\n")
                return super().__call__(cmd, cwd, env, timeout)

        fake = Rotated(project)
        fake.remotes = []
        rep = ib.cmd_init(_args(), fake)
        assert written == ["new"] and "rerun this command" in rep.render()

    def test_home_directory_does_not_hide_tools(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        home = tmp_path / "home"
        tools = home / "scoop" / "shims"
        tools.mkdir(parents=True)
        for name in ("fakebd", "fakebd.exe"):
            (tools / name).write_text("", encoding="utf-8")
            (tools / name).chmod(0o755)
        monkeypatch.setattr(ib.Path, "home", classmethod(lambda cls: home))
        monkeypatch.chdir(home)
        monkeypatch.setenv("PATHEXT", ".EXE")
        monkeypatch.setenv("PATH", str(tools))
        assert ib.find_exe("fakebd")


class TestGuardSeesWhatTheShellRuns:
    @pytest.mark.parametrize("command", [
        'bd "dolt" push',
        "bd dolt 'push'",
        "/usr/local/bin/bd dolt push",
        "bd.exe dolt push",
        "env BEADS_ACTOR=x bd dolt push",
        "timeout 30 bd dolt push",
        "echo $(bd dolt push)",
        "echo `bd dolt push`",
        "bd export -o a.jsonl -o ../b.jsonl",
        "bd config set export.auto=true",
    ])
    def test_blocked(self, command: str) -> None:
        assert not _g(command, True)[0]

    def test_unknown_directory_counts_as_a_project(self) -> None:
        assert not ib.evaluate_guard("cd $PROJ && bd dolt push", BASE, lambda d: None)[0]
        assert not ib.evaluate_guard("pushd ~other/x; bd dolt push", BASE, lambda d: None)[0]
        assert ib.evaluate_guard("cd $PROJ && bd ready", BASE, lambda d: None)[0]

    def test_export_is_judged_where_it_runs(self, tmp_path: Path) -> None:
        project = tmp_path / "proj"
        project.mkdir()

        def in_project(d: Path) -> Path | None:
            d = d.resolve()
            return project if d == project.resolve() or project.resolve() in d.parents else None

        inside = f"cd {project.as_posix()} && bd export -o out.jsonl"
        outside = f"cd {project.as_posix()} && bd export -o ../out.jsonl"
        assert not ib.evaluate_guard(inside, tmp_path, in_project)[0]
        assert ib.evaluate_guard(outside, tmp_path, in_project)[0]

    def test_unparseable_command_is_judged_on_its_text(self) -> None:
        assert not _g("bd dolt push 'unterminated", True)[0]
        assert _g("echo 'unterminated abduct", True)[0]


class TestGuardFailsClosed:
    @pytest.mark.parametrize("command", [
        "bd dolt \\\npush",
        "bd --some-new-flag value dolt push",
        "bd --some-new-flag value edit abc-1",
        "bd --some-new-flag value export",
        "if true; then bd dolt push; fi",
        "! bd dolt push",
        "{ bd dolt push; }",
        "2>/dev/null bd dolt push",
        "somewrapper bd dolt push",
    ])
    def test_blocked(self, command: str) -> None:
        assert not _g(command, True)[0]

    @pytest.mark.parametrize("command", [
        "bd create --title edit --description x",
        "bd update abc-1 --notes export",
        "grep bd notes.txt",
        "if true; then bd ready; fi",
    ])
    def test_still_allowed(self, command: str) -> None:
        assert _g(command, True) == (True, "")

    def test_a_cd_that_may_not_take_effect_does_not_clear_the_project(self, tmp_path: Path) -> None:
        project = tmp_path / "proj"
        project.mkdir()

        def in_project(d: Path) -> Path | None:
            return project if d.resolve() == project.resolve() else None

        for command in ("(cd /tmp) && bd dolt push", "cd /nonexistent || true; bd dolt push",
                        "cd /tmp & bd dolt push", "pushd /tmp; popd; bd dolt push"):
            assert not ib.evaluate_guard(command, project, in_project)[0], command
        assert ib.evaluate_guard("cd /tmp && bd dolt push", tmp_path, in_project)[0]


class TestGuardFourthRound:
    @pytest.mark.parametrize("command", [
        "bd --new-flag value --other thing export",
        "bd --new-flag a b edit abc-1",
        "somewrapper bd --new-flag value dolt 'push'",
    ])
    def test_blocked(self, command: str) -> None:
        assert not _g(command, True)[0], command

    def test_relative_dash_c_is_tried_from_every_candidate_directory(self, tmp_path: Path) -> None:
        project = tmp_path / "work" / "proj"
        project.mkdir(parents=True)

        def in_project(d: Path) -> Path | None:
            return project if d.resolve() == project.resolve() else None

        command = "(cd /tmp); bd -C proj dolt push"
        assert not ib.evaluate_guard(command, tmp_path / "work", in_project)[0]
        assert ib.evaluate_guard("bd -C elsewhere dolt push", tmp_path / "work", in_project)[0]

    def test_quoted_mentions_stay_allowed(self) -> None:
        assert _g('git commit -m "bd: block dolt push"', True) == (True, "")
        assert _g("bd --new-flag value create --title edit", True) == (True, "")


PS_REPO = r"C:\path\repo"


def _ps(command: str, cwd: Path = BASE) -> bool:
    """Allowed? For a PowerShell command, with one IRL project, at PS_REPO."""
    return ib.evaluate_guard(
        command, cwd, lambda d: d if str(d).endswith(PS_REPO) else None, powershell=True)[0]


class TestPowerShell:
    """In PowerShell the backslash is an ordinary character and the backtick
    escapes, so `C:\\path\\repo` must survive tokenizing."""

    def test_backslashes_are_literal(self) -> None:
        assert ib.simple_commands(rf"Set-Location {PS_REPO}; bd ready", powershell=True) == [
            ["Set-Location", PS_REPO], ["bd", "ready"]]

    def test_bash_backslashes_still_escape(self) -> None:
        assert ib.simple_commands(rf"cd {PS_REPO}; bd ready") == [["cd", "C:pathrepo"], ["bd", "ready"]]
        assert ib.simple_commands(r"cd my\ dir && bd ready") == [["cd", "my dir"], ["bd", "ready"]]

    @pytest.mark.parametrize("hop", [
        f"Set-Location {PS_REPO};",
        f"set-location {PS_REPO};",
        f"Push-Location {PS_REPO};",
        f"sl {PS_REPO};",
        f"cd {PS_REPO};",
        f"chdir {PS_REPO};",
        f"pushd {PS_REPO};",
        f"Set-Location '{PS_REPO}';",
        f'Set-Location "{PS_REPO}";',
        f"Set-Location -Path {PS_REPO};",
        f"Set-Location -LiteralPath:'{PS_REPO}';",
        f"Set-Location -ErrorAction Stop -Path {PS_REPO};",
        f"Set-Location {PS_REPO} -ErrorAction Stop;",
        f"Set-Location {PS_REPO}\n",
        f"Set-Location {PS_REPO} &&",
        f"if ($true) {{ Set-Location {PS_REPO} }};",
        f"try {{ Push-Location {PS_REPO} }} finally {{ }};",
    ])
    def test_hop_into_a_project(self, hop: str) -> None:
        assert not _ps(f"{hop} bd dolt push")
        assert _ps(f"{hop} bd ready")

    @pytest.mark.parametrize("hop", [
        f"Set-Location -ErrorAction Stop {PS_REPO};",
        f"Push-Location -EA Stop {PS_REPO};",
        f"Push-Location -StackName x {PS_REPO};",
        f"Set-Location -PassThru {PS_REPO} -ErrorAction Stop;",
        f"if ($true) {{Set-Location {PS_REPO}}};",
        f". {{ Set-Location {PS_REPO} }};",
        f"$null = Set-Location {PS_REPO};",
        rf"Microsoft.PowerShell.Management\Set-Location {PS_REPO};",
        # The guard cannot read these targets, so each may be the project.
        "Set-Location (Join-Path $x 'repo');",
        "Push-Location (Resolve-Path $x);",
        'Set-Location "$(Get-Content p.txt)";',
        "Set-Location ${repo};",
        "Set-Location;",
        "Set-Location $x 2>$null;",
    ])
    def test_hop_with_a_flag_a_block_or_an_unreadable_target(self, hop: str) -> None:
        assert not _ps(f"{hop} bd dolt push")
        assert _ps(f"{hop} bd ready")

    @pytest.mark.parametrize("command", [
        "bd ready; if ($LASTEXITCODE -eq 0) {bd dolt push}",
        "bd ready | % {bd dolt push}",
        "bd ready; &{bd dolt push}",
        "bd ready; $r=bd dolt push",
        "bd ready; $r = bd dolt push",
        "bd ready; <# x #> bd dolt push",
        "bd ready <# note #>; bd dolt push",
        "<#\n don't\n#>\nbd dolt push",
        "bd ready; $(bd dolt push)",
    ])
    def test_push_after_another_bd_command_in_the_project(self, command: str) -> None:
        """Judging `bd ready` must not end the search for a push."""
        assert not _ps(command, Path(PS_REPO))

    @pytest.mark.parametrize("command", [
        "bd ready; <# never bd dolt push #>",
        "bd create --title \"$(Get-Date) no bd dolt push\"",
        "bd create --title '{x}' --description 'a {bd dolt push} b'",
        "bd show a-1 --json | % { $_.title = 'x' }",
    ])
    def test_allowed_in_the_project(self, command: str) -> None:
        assert _ps(command, Path(PS_REPO))

    @pytest.mark.parametrize("command", [
        "bd dolt push",
        r"Set-Location C:\elsewhere; bd dolt push",
        r"Set-Location -ErrorAction Stop C:\elsewhere; bd dolt push",
        r"Set-Location C:\elsewhere 2>$null; bd dolt push",
        r"Set-Location C:\elsewhere *> $null; bd dolt push",
        "Push-Location (git rev-parse --show-toplevel); bd dolt push",
        "Set-Location (Get-Location); bd dolt push",
        r"Set-Location C:\path; bd dolt push",
    ])
    def test_outside_a_project_is_allowed(self, command: str) -> None:
        assert _ps(command)

    @pytest.mark.parametrize("command", [
        rf"bd -C {PS_REPO} dolt push",
        rf"& C:\tools\bd.exe -C {PS_REPO} dolt push",
        rf"BD -C {PS_REPO} dolt push",
        "bd -C ${repo} dolt push",
        "bd -C ${env:REPO} dolt push",
        f"Set-Location {PS_REPO}; bd --db ${{db}} dolt push",
        f"Set-Location {PS_REPO} 2>$null; bd dolt push",
        f"Set-Location {PS_REPO}; bd dolt `\npush",
        f"Set-Location {PS_REPO}; Start-Process bd -ArgumentList 'dolt push'",
        "Set-Location $env:REPO; bd dolt push",  # unknown directory: fail closed
    ])
    def test_other_spellings_are_blocked(self, command: str) -> None:
        assert not _ps(command)

    @pytest.mark.parametrize("command", [
        "bd create --title x --description @'\nDon't bd dolt push\n'@",
        "bd create --title 'never bd dolt push'",
        'git commit -m "bd: block dolt push"',
    ])
    def test_quoted_text_is_not_a_command(self, command: str) -> None:
        assert _ps(f"Set-Location {PS_REPO}; {command}")


class TestGuardEntryPoint:
    @pytest.fixture
    def fire(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
        """Fire the hook from outside a project named with a non-ASCII letter."""
        project = tmp_path / ("proj-" + chr(0xE9))
        (project / ".beads").mkdir(parents=True)
        (project / ".beads" / "config.yaml").write_text(ib.config_block(ib.HOST, ib.PORT, "d"), encoding="utf-8")

        def _fire(tool: str, command: str, cwd: Path = tmp_path) -> tuple[int, str]:
            payload = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(cwd)}
            raw = io.BytesIO(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            monkeypatch.setattr("sys.stdin", io.TextIOWrapper(raw, encoding="cp1252"))
            return ib.main(["guard"]), capsys.readouterr().err

        _fire.project = project  # type: ignore[attr-defined]
        return _fire

    @pytest.mark.parametrize("hop", ["Set-Location", "Push-Location"])
    def test_powershell_hop_is_blocked(self, fire, hop: str) -> None:
        code, err = fire("PowerShell", f"{hop} {fire.project}; bd dolt push")
        assert code == 2 and "publish the private issue database" in err
        assert f"$env:{ib.OVERRIDE};" in err, "the override hint must be valid PowerShell"
        assert fire("PowerShell", f"{hop} {fire.project}; bd ready")[0] == 0

    def test_bash_hint_keeps_the_bash_prefix(self, fire) -> None:
        err = fire("Bash", "bd dolt push", fire.project)[1]
        assert f"prefix the command with {ib.OVERRIDE}." in err

    def test_powershell_override_is_accepted(self, fire) -> None:
        assert fire("PowerShell", f"$env:{ib.OVERRIDE}; bd dolt push", fire.project)[0] == 0

    @pytest.mark.parametrize("data", ["{not json bd dolt push", "", "[1]", '{"tool_input": {"command": null}}'])
    def test_unreadable_payload_is_blocked(
            self, data: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
        """The guard cannot tell what the command is, so it must not say yes."""
        monkeypatch.setattr("sys.stdin", io.StringIO(data))
        assert ib.main(["guard"]) == 2
        assert "could not be read" in capsys.readouterr().err

    def test_unreadable_payload_does_not_stop_a_session(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
        assert ib.main(["session-start"]) == 0

    def test_payload_is_read_as_utf8(self, fire) -> None:
        """The cwd names the project; decoded with the ANSI code page it would
        name a directory that does not exist, and the push would go through."""
        assert fire("Bash", "bd dolt push", fire.project)[0] == 2


class TestComments:
    """A comment ends at its line; the commands after it still run."""

    @pytest.mark.parametrize("powershell", [False, True])
    @pytest.mark.parametrize("command", [
        "bd ready # list\nbd dolt push",
        "# don't stop here\nbd dolt push",
        "# a path ends in a backslash \\\nbd dolt push",
        "bd show x#1; bd dolt push",  # not a comment: '#' inside a word
        'bd create --title "#12" && bd dolt push',
        "bd create --title '# x' && bd dolt push",
    ])
    def test_push_after_a_comment_is_blocked(self, command: str, powershell: bool) -> None:
        assert not ib.evaluate_guard(command, BASE, lambda d: BASE, powershell=powershell)[0]

    @pytest.mark.parametrize("powershell", [False, True])
    @pytest.mark.parametrize("command", [
        "bd ready # then bd dolt push",
        "# don't bd dolt push\nbd ready",
        'bd create --title x --description "# Title\nnever bd dolt push"',
    ])
    def test_text_in_a_comment_is_not_a_command(self, command: str, powershell: bool) -> None:
        assert ib.evaluate_guard(command, BASE, lambda d: BASE, powershell=powershell)[0]


class TestUnreadableBashHop:
    @pytest.mark.parametrize("hop", [
        "cd $(cat p.txt);", 'cd "$(cat p.txt)" &&', "cd `cat p.txt`;", 'cd "`cat p.txt`";', "cd;", "cd -;"])
    def test_counts_as_a_project(self, hop: str) -> None:
        assert not ib.evaluate_guard(f"{hop} bd dolt push", BASE, lambda d: None)[0]
        assert ib.evaluate_guard(f"{hop} bd ready", BASE, lambda d: None)[0]


class TestCurrentDirectorySpellings:
    """`cd "$(git rev-parse --show-toplevel)"` is a common prefix, and the
    guard knows that directory: it looks for the project from there upwards."""

    HOPS = ['cd "$(git rev-parse --show-toplevel)"', "cd $(git rev-parse --show-toplevel)", "cd $(pwd)",
            'cd "$PWD"', "cd ${PWD}", "cd `pwd`"]

    @pytest.mark.parametrize("hop", HOPS)
    def test_outside_a_project(self, hop: str) -> None:
        assert ib.evaluate_guard(f"{hop} && bd dolt push", BASE, lambda d: None)[0]

    @pytest.mark.parametrize("hop", HOPS)
    def test_inside_a_project(self, hop: str, tmp_path: Path) -> None:
        def in_project(d: Path) -> Path | None:
            return tmp_path if tmp_path == d or tmp_path in d.parents else None

        def allowed(command: str) -> bool:
            return ib.evaluate_guard(f"{hop} && {command}", tmp_path, in_project)[0]

        assert not allowed("bd dolt push")
        assert not allowed("bd export -o x.jsonl")
        assert allowed("bd export -o ../x.jsonl")
        assert allowed("bd export -o /somewhere/x.jsonl")

    def test_export_to_an_absolute_path_after_an_unreadable_hop(self, tmp_path: Path) -> None:
        def in_project(d: Path) -> Path | None:
            return tmp_path if tmp_path == d or tmp_path in d.parents else None

        def allowed(target: str) -> bool:
            return ib.evaluate_guard(f"cd $X && bd export -o {target}", tmp_path, in_project)[0]

        assert allowed("/somewhere/x.jsonl")  # absolute in Bash, whatever Windows says
        assert not allowed("x.jsonl")
        assert not allowed(f"{tmp_path.as_posix()}/x.jsonl")


class TestHeredocs:
    @pytest.mark.parametrize("command", [
        "bd create --title 'fix zsh prompt' --body-file - <<'EOF'\n# x\nnever bd dolt push\nEOF",
        "cat > a.md <<'EOF'\nnever bd edit\nEOF\ncat > b.md <<'EOF'\nuse bash here\nEOF",
        "cat > ./docs/a.md <<'EOF'\nnever bd edit\nEOF",
        "bd create --title x --body-file - <<'EOF'\n# Heading\nblock bd dolt push\nEOF",
        "cat > d.md <<'EOF'\n# Beads\n- Never `bd edit` (hangs)\nEOF",
        "cat > d.md <<EOF\nNever run bd dolt push here.\nEOF",
        "git commit -F - <<'EOF'\nfix #12: block bd dolt push\nEOF",
        "cat > setup.sh <<'EOF'\n# bd edit\nEOF\nbd ready",
    ])
    def test_a_body_that_is_data_is_not_a_command(self, command: str) -> None:
        assert _g(command, True) == (True, "")

    @pytest.mark.parametrize("command", [
        "bash <<'EOF'\nbd dolt push\nEOF",
        "cat <<'EOF' | sh -s\nbd dolt push\nEOF",
        "ssh host <<EOF\nbd dolt push\nEOF",
        "cat > push.sh <<'EOF'\nbd dolt push\nEOF\nbash push.sh",
        "cat > push.sh <<'EOF'\n#!/bin/sh\nbd dolt push\nEOF\nchmod +x push.sh && ./push.sh",
        "cat > push.sh <<'EOF'\nbd dolt push\nEOF\n./push.sh",
        "cat > push.sh <<'EOF'\nbd dolt push\nEOF\nsource push.sh",
        "cat > push.sh <<'EOF'\nbd dolt push\nEOF\n. push.sh",
        "cat <<EOF\n$(bd dolt push)\nEOF",  # an unquoted tag: the shell runs this
        "cat <<EOF\n`bd dolt push`\nEOF",
        "cat <<'EOF' && bd dolt push\nx\nEOF",
        "cat <<'EOF'\nx\nEOF\nbd dolt push",
    ])
    def test_a_body_the_shell_runs_is_judged(self, command: str) -> None:
        assert not _g(command, True)[0]


class TestBashHopsBehindKeywords:
    @pytest.mark.parametrize("command", [
        "if true; then cd proj; bd dolt push; fi",
        "{ cd proj; bd dolt push; }",
    ])
    def test_blocked(self, command: str, tmp_path: Path) -> None:
        def in_project(d: Path) -> Path | None:
            return d if d.name == "proj" else None

        assert not ib.evaluate_guard(command, tmp_path, in_project)[0]


class TestPrimeHook:
    def test_merge_settings_adds_once_and_keeps_the_rest(self) -> None:
        first = ib.merge_settings('{"permissions": {"allow": ["Bash(ls:*)"]}, "hooks": {"PreToolUse": []}}')
        assert first is not None
        data = json.loads(first)
        assert data["permissions"] == {"allow": ["Bash(ls:*)"]} and data["hooks"]["PreToolUse"] == []
        assert data["hooks"]["SessionStart"][0]["hooks"][0]["command"] == ib.PRIME_HOOK
        assert ib.merge_settings(first) is None
        assert json.loads(ib.merge_settings("") or "")["hooks"]["SessionStart"]

    @pytest.mark.parametrize("text", ["[1, 2]", '{"hooks": []}', '{"hooks": {"SessionStart": {}}}'])
    def test_merge_settings_refuses_shapes_it_does_not_understand(self, text: str) -> None:
        with pytest.raises(ValueError):
            ib.merge_settings(text)

    def test_init_installs_the_hook_and_a_short_prime(self, project: Path) -> None:
        fake = FakeBd(project)
        rep = ib.cmd_init(_args(), fake)
        settings = json.loads((project / ".claude/settings.json").read_text(encoding="utf-8"))
        assert ib.PRIME_HOOK in json.dumps(settings)
        prime = (project / ".beads/PRIME.md").read_text(encoding="utf-8")
        assert prime.isascii() and len(prime) < 1500 and "bd dolt push" in prime
        add = next(c for c in fake.calls if c[:2] == ["git", "add"])
        assert ".claude/settings.json" in add and ".beads/PRIME.md" in add
        assert "session-hook: installed" in rep.render()

    def test_broken_settings_are_left_alone(self, project: Path) -> None:
        (project / ".claude").mkdir()
        (project / ".claude/settings.json").write_text("{not json", encoding="utf-8")
        rep = ib.cmd_init(_args(), FakeBd(project))
        assert (project / ".claude/settings.json").read_text(encoding="utf-8") == "{not json"
        assert "session-hook: NOT installed" in rep.render() and rep.rc == 0

    def test_ignored_settings_are_written_but_not_staged(self, project: Path) -> None:
        fake = FakeBd(project)
        fake.settings_ignored = True
        ib.cmd_init(_args(), fake)
        add = next(c for c in fake.calls if c[:2] == ["git", "add"])
        assert ".claude/settings.json" not in add and (project / ".claude/settings.json").is_file()

    def test_plugin_line_is_silent_when_the_project_primes_itself(self, project: Path) -> None:
        ib.cmd_init(_args(), FakeBd(project))
        assert ib.session_start_text(project, True) == ""
        assert "no password" in ib.session_start_text(project, False)


class TestIgnoredFiles:
    """A repository that ignores `*.json` must not make a good setup look failed."""

    def test_ignored_file_is_named_with_its_rule_and_the_rest_is_staged(self, project: Path) -> None:
        fake = FakeBd(project)
        fake.ignored = {".beads/metadata.json"}
        rep = ib.cmd_init(_args(), fake)
        out = rep.render()
        assert rep.rc == 0, out
        add = next(c for c in fake.calls if c[:2] == ["git", "add"])
        assert ".beads/metadata.json" not in add and ".beads/config.yaml" in add and "-f" not in add
        assert "ignored: .beads/metadata.json (.gitignore:8 *.json); not staged" in out
        files = next(ln for ln in rep.lines if ln.startswith("files:"))
        assert "metadata.json" not in files and "config.yaml" in files
        assert "!.beads/metadata.json" in out and "commit the staged files" in out and "irl_dolt_instances" in out

    def test_ignored_settings_are_a_local_hook_not_a_problem(self, project: Path) -> None:
        fake = FakeBd(project)
        fake.settings_ignored = True
        rep = ib.cmd_init(_args(), fake)
        assert "this clone only" in rep.render() and "ignored: .claude" not in rep.render() and rep.rc == 0

    def test_a_real_git_add_failure_keeps_gits_message_and_the_next_steps(self, project: Path) -> None:
        fake = FakeBd(project)
        fake.add_fails = True
        rep = ib.cmd_init(_args(), fake)
        out = rep.render()
        assert rep.rc == 1 and "index.lock" in out and "stage them yourself" in out and "irl_dolt_instances" in out

    def test_dry_run_names_ignored_files_and_the_branch(self, project: Path) -> None:
        fake = FakeBd(project)
        fake.ignored = {".beads/metadata.json"}
        fake.dirty = " M other.py\n?? scratch/\n"
        out = ib.cmd_init(_args(dry_run=True), fake).render()
        assert "would not be staged" in out and "branch: feat/x (2 other change(s)" in out
        assert not (project / ".beads").exists()

    def test_report_mode_always_exits_zero_and_prints_the_code(self, project: Path, monkeypatch: pytest.MonkeyPatch,
                                                               capsys: pytest.CaptureFixture[str]) -> None:
        monkeypatch.setattr(ib, "reachable", lambda *a, **k: False)
        monkeypatch.setattr(ib, "run", FakeBd(project))
        monkeypatch.setattr(ib, "git_root", lambda cwd, runner=None: project)
        monkeypatch.setattr(ib, "project_names", lambda root, runner=None: "xchange-ports")
        assert ib.main(["init", "--report"]) == 0
        assert "exit: 3" in capsys.readouterr().out
        assert ib.main(["init"]) == 3

    def test_ignored_paths_parses_git_output(self, project: Path) -> None:
        def runner(cmd, cwd=None, env=None, timeout=120):  # noqa: ANN001
            return ib.Result(0, '.gitignore:8:*.json\t.beads/metadata.json\nsub/.gitignore:2:a:b\t"x y.json"\n')
        assert ib.ignored_paths(project, ["a"], runner) == {
            ".beads/metadata.json": ".gitignore:8 *.json", "x y.json": "sub/.gitignore:2 a:b"}
        assert ib.ignored_paths(project, [], runner) == {}
