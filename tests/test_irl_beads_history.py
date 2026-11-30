"""Tests for scripts/irl_beads_history.py: the pure digest and import core."""

from __future__ import annotations

import json

import irl_beads_history as h

LOG = (
    "\x1e" + "\x1f".join(["a" * 40, "2026-03-02T10:00:00+00:00", "feat(dns): add lab zone (#12)", ""])
    + "\n\nansible/dns.yml\nansible/vars.yml\nREADME.md\n"
    + "\x1e" + "\x1f".join(["b" * 40, "2026-03-09T10:00:00+00:00", "fix(dns): serial", ""])
    + "\n\nansible/dns.yml\n"
    + "\x1e" + "\x1f".join(["c" * 40, "2026-04-01T10:00:00+00:00", "Merge pull request #13 from x/y", ""])
    + "\n"
)


class TestDigest:
    def test_parse_commits(self) -> None:
        commits = h.parse_commits(LOG)
        assert [c["hash"] for c in commits] == ["a" * 10, "b" * 10, "c" * 10]
        assert commits[0] == {"hash": "a" * 10, "date": "2026-03-02", "subject": "feat(dns): add lab zone (#12)",
                              "files": 3, "area": "ansible", "prs": ["12"]}
        assert commits[2]["prs"] == ["13"] and commits[2]["area"] == "(none)"

    def test_units_group_by_month_and_scope(self) -> None:
        blocks = h.render_units(h.parse_commits(LOG))
        assert len(blocks) == 2
        assert blocks[0].startswith("## unit 2026-03 dns | 2026-03-02..2026-03-09 | 2 commits | PRs #12")
        assert blocks[0].count("\n- ") == 2

    def test_redact(self) -> None:
        text = h.redact("token: abc123 and ghp_abcdefghijklmnop and fine")
        assert "abc123" not in text and "ghp_" not in text and "fine" in text

    def test_condense_session_keeps_prompts_and_reports_only(self) -> None:
        lines = [
            json.dumps({"timestamp": "2026-05-01T01:00:00Z", "message": {"role": "user", "content": "add dns"}}),
            json.dumps({"message": {"role": "assistant", "content": [
                {"type": "text", "text": "looking"}, {"type": "tool_use", "name": "Bash"}]}}),
            json.dumps({"message": {"role": "user", "content": [{"type": "tool_result", "content": "big"}]}}),
            json.dumps({"message": {"role": "user", "content": "<system-reminder>x</system-reminder>"}}),
            json.dumps({"timestamp": "2026-05-01T02:00:00Z", "message": {"role": "assistant", "content": [
                {"type": "text", "text": "done, password=hunter2"}]}}),
            "not json",
        ]
        out = h.condense_session(lines)
        assert out.splitlines() == ["[2026-05-01 user] add dns", "[2026-05-01 assistant] done, [REDACTED]"]

    def test_pack_chunks_never_drops(self) -> None:
        chunks = h.pack_chunks(["a" * 40, "b" * 40, "c" * 200], limit=100)
        assert len(chunks) == 2 and chunks[0].startswith("a") and len(chunks[1]) == 100
        assert h.pack_chunks([]) == []


class TestImport:
    CANDIDATES = [
        {"key": "dns", "title": "Internal DNS", "type": "epic", "created": "2026-03-02"},
        {"key": "dns/zone", "title": "Add lab zone", "parent": "dns", "status": "closed",
         "created": "2026-03-02", "closed": "2026-03-09", "evidence": ["PR #12"], "labels": ["area:dns"]},
        {"key": "dns/zone", "title": "Add lab zone", "evidence": ["commit aaaaaaaaaa"], "status": "closed",
         "closed": "2026-03-09"},
    ]

    def test_ids_are_stable_and_children_nest(self) -> None:
        rows, errors, _ = h.build_issues(self.CANDIDATES, "xp")
        assert errors == []
        again, _, _ = h.build_issues(list(reversed(self.CANDIDATES)), "xp")
        assert rows == again, "the result must not depend on candidate order"
        epic, child = rows
        assert epic["id"] == h.stable_id("xp", "dns") and child["id"] == epic["id"] + ".1"
        assert child["dependencies"] == [{"issue_id": child["id"], "depends_on_id": epic["id"], "type": "parent-child"}]

    def test_duplicates_merge_evidence_and_dates_are_original(self) -> None:
        rows, _, _ = h.build_issues(self.CANDIDATES, "xp")
        child = rows[1]
        assert "PR #12" in child["description"] and "commit aaaaaaaaaa" in child["description"]
        assert child["created_at"] == "2026-03-02T12:00:00Z" and child["closed_at"] == "2026-03-09T12:00:00Z"
        assert child["labels"] == ["area:dns", "backfill"] and child["created_by"] == "backfill"

    def test_invalid_candidates_are_reported(self) -> None:
        rows, errors, _ = h.build_issues([
            {"title": "no key"}, {"key": "a", "title": "t", "type": "saga"},
            {"key": "b", "title": "t", "status": "closed"}, {"key": "c", "title": "t", "parent": "zzz"},
            "not an object", {"key": "d", "title": "t", "priority": "high"},
            {"key": "e", "title": "t", "labels": "area:x"},
        ], "xp")
        assert len(errors) == 7 and rows == []

    def test_closed_beats_open_whatever_the_order(self) -> None:
        seen_open = {"key": "dns/zone", "title": "Add lab zone", "status": "open", "created": "2026-03-05"}
        seen_closed = {"key": "dns/zone", "title": "Add lab zone", "status": "closed",
                       "created": "2026-03-02", "closed": "2026-03-09"}
        for order in ([seen_open, seen_closed], [seen_closed, seen_open]):
            (row,), errors, _ = h.build_issues(order, "xp")
            assert errors == [] and row["status"] == "closed"
            assert row["created_at"].startswith("2026-03-02") and row["closed_at"].startswith("2026-03-09")

    def test_child_ids_survive_a_new_sibling(self) -> None:
        first = [{"key": "dns", "title": "DNS", "type": "epic"},
                 {"key": "dns/zone", "title": "Zone", "parent": "dns"}]
        _, _, ids = h.build_issues(first, "xp")
        rows, errors, again = h.build_issues(first + [{"key": "dns/alpha", "title": "Alpha", "parent": "dns"}], "xp", ids)
        assert errors == [] and again["dns/zone"] == ids["dns/zone"]
        assert again["dns/alpha"] == ids["dns"] + ".2" and len({r["id"] for r in rows}) == 3

    def test_two_keys_never_share_an_id(self, monkeypatch) -> None:  # noqa: ANN001
        monkeypatch.setattr(h, "stable_id", lambda prefix, key: f"{prefix}-same")
        rows, errors, _ = h.build_issues([{"key": "a", "title": "A"}, {"key": "b", "title": "B"}], "xp")
        assert len(rows) == 1 and len(errors) == 1 and "already used" in errors[0]

    def test_titles_are_redacted(self) -> None:
        (row,), _, _ = h.build_issues([{"key": "a", "title": "rotate token: abc123def"}], "xp")
        assert "abc123def" not in row["title"]
