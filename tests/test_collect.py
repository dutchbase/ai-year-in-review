import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/ai-year-in-review/scripts/year_in_review.py"


def codex(kind, at, **payload):
    return {"type": kind, "timestamp": at, "payload": payload}


def count(at, total, last=None):
    def usage(values):
        return dict(zip(("input_tokens", "cached_input_tokens", "output_tokens"), values))

    return codex("event_msg", at, type="token_count",
                 info={"total_token_usage": usage(total), "last_token_usage": usage(last or total)})


def claude(at, session, cwd, message, usage=None, **extra):
    return {"type": "assistant", "timestamp": at, "sessionId": session, "cwd": cwd,
            "message": {"id": message, "model": "claude-sonnet-4-5-20250929", "usage": usage,
                        "content": "private-answer"}, "requestId": "request-" + message, **extra}


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.env = dict(os.environ, CODEX_HOME=str(self.root / "codex"),
                        CLAUDE_CONFIG_DIR=str(self.root / "claude"), TZ="EST5")

    def log(self, name, *rows):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(row if isinstance(row, str) else json.dumps(row) for row in rows),
                        encoding="utf-8")

    def collect(self, *args):
        dest = self.root / "summary.json"
        result = subprocess.run([sys.executable, str(SCRIPT), "collect", "--year", "2026",
                                 "--output", str(dest), *args], env=self.env,
                                cwd=self.root, capture_output=True, text=True, check=True)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout, "")
        return json.loads(dest.read_text(encoding="utf-8"))

    def test_codex_merges_archive_and_tracks_requests_across_year_and_models(self):
        # Generate UTC timestamps in the same process environment as the scanner.
        before, after, later = subprocess.check_output([
            sys.executable, "-c", "from datetime import datetime, timezone\n"
            "for stamp in ((2025, 12, 31, 23, 30), (2026, 1, 1, 0, 30), (2026, 1, 2, 12)):\n"
            "    print(datetime(*stamp).astimezone(timezone.utc).isoformat())"
        ], env=self.env, text=True).splitlines()
        meta = codex("session_meta", before, id="private-id", cwd=r"C:\Users\Private\project",
                     model="gpt-5.2-codex")
        first = count(before, (100, 25, 50))
        second = count(after, (200, 65, 75), (100, 40, 25))
        update = codex("turn_context", later, model="private-unlisted-model")
        third = count(later, (240, 85, 100), (40, 20, 25))
        self.log("codex/archived_sessions/rollout-old.jsonl", meta, first, second)
        self.log("codex/sessions/2026/rollout-live.jsonl", meta, first, second, "{broken", update, third)
        child = codex("session_meta", later, id="private-child", cwd=r"c:\users\private\project",
                      source={"subagent": {"thread_spawn": {"parent_thread_id": "private-id", "depth": 1}}})
        self.log("codex/sessions/2026/rollout-child.jsonl", child)

        report = self.collect()
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["period"], {"start": "2026-01-01", "end": "2026-01-02"})
        self.assertEqual(report["totals"], {"sessions": 1, "subagent_sessions": 1, "projects": 1,
                                            "active_days": 2, "longest_streak": 2,
                                            "tokens": {"input": 80, "cache_read": 60,
                                                       "cache_write": None, "output": 50}})
        self.assertAlmostEqual(report["cost"]["coverage"], 125 / 190)
        self.assertEqual(report["cost"]["priced_tokens"], 125)
        self.assertEqual(report["cost"]["total_tokens"], 190)
        self.assertEqual({source["name"]: source["status"] for source in report["sources"]},
                         {"Codex sessions": "partial", "Codex archives": "found",
                          "Claude Code projects": "missing", "Claude Code archives": "missing"})
        self.assertEqual(report["projects"][0]["name"], "Project 1")
        for value in ("private-", "Private", "Users", "rollout-live"):
            self.assertNotIn(value, json.dumps(report))

    def test_claude_snapshots_forks_subagents_and_prices_by_cache_duration(self):
        day = "2026-03-20T13:02:00+00:00"
        cwd = "/Users/Private/Example/work"
        full = {"input_tokens": 15, "output_tokens": 4, "cache_read_input_tokens": 3,
                "cache_creation_input_tokens": 7,
                "cache_creation": {"ephemeral_5m_input_tokens": 2, "ephemeral_1h_input_tokens": 5}}
        message = claude(day, "private-parent", cwd, "secret-message", full)
        self.log("claude/projects/example/private-parent.jsonl", {
            "type": "user", "timestamp": day, "cwd": cwd, "sessionId": "private-parent",
            "message": "private-prompt",
        }, claude(day, "private-parent", cwd, "secret-message", dict(full, output_tokens=1)),
                 message, message)
        self.log("claude/projects/example/private-parent/subagents/agent-private-child.jsonl",
                 claude(day, "private-parent", None, "secret-child",
                        {"input_tokens": 8, "output_tokens": 2, "cache_read_input_tokens": 0,
                         "cache_creation_input_tokens": 0}, isSidechain=True))
        self.log("claude/projects/example/private-fork.jsonl", dict(message, sessionId="private-fork"))
        self.log("claude/projects/loose/private-loose.jsonl",
                 {"type": "user", "timestamp": day, "sessionId": "private-loose"})
        self.log("billing.json", json.dumps({"amount": 14.71, "currency": "EUR", "path": cwd}))

        all_projects = self.collect("--billing", str(self.root / "billing.json"))
        self.assertEqual(all_projects["totals"]["sessions"], 3)
        self.assertEqual(all_projects["totals"]["subagent_sessions"], 1)
        self.assertEqual(all_projects["totals"]["projects"], 1)
        self.assertEqual(all_projects["totals"]["tokens"],
                         {"input": 23, "output": 6, "cache_read": 3, "cache_write": 7})
        self.assertEqual(all_projects["cost"]["actual_spend"], {"amount": 14.71, "currency": "EUR"})
        self.assertAlmostEqual(all_projects["cost"]["estimated_api_value"],
                               (23 * 3 + 6 * 15 + 3 * .3 + 2 * 3.75 + 5 * 6) / 1e6)
        self.assertNotIn("private", json.dumps(all_projects))
        scoped = self.collect("--only-project", "/Users/Private/Example", "--include-project-names")
        self.assertEqual(scoped["totals"]["sessions"], 2)
        self.assertEqual(scoped["totals"]["subagent_sessions"], 1)
        self.assertEqual(scoped["projects"], [{"name": "Example", "sessions": 2, "subagent_sessions": 1}])

    def test_extra_roots_and_unknown_counters(self):
        day = "2026-04-04T11:00:00Z"
        self.log("projects/example/.logs/rollout.jsonl",
                 codex("session_meta", day, id="root", cwd="/home/private/work"),
                 count(day, (100, 20, 3)))
        self.log("loose/fake.jsonl", "{broken", {"type": "unexpected", "path": "/private"})
        report = self.collect("--project-root", str(self.root / "projects/example"),
                              "--log-root", str(self.root / "loose"))
        self.assertEqual(report["totals"]["sessions"], 1)
        self.assertEqual(report["cost"]["priced_tokens"], 0)
        self.assertEqual(report["cost"]["coverage"], 0)
        self.assertIsNone(report["cost"]["estimated_api_value"])
        self.assertEqual(report["totals"]["tokens"]["cache_write"], None)

    def test_relative_project_scope(self):
        day = "2026-04-04T11:00:00Z"
        project = str(self.root / "project" / "subdirectory")
        self.log("codex/sessions/log.jsonl",
                 codex("session_meta", day, id="root", cwd=project))
        report = self.collect("--only-project", "project", "--include-project-names")
        self.assertEqual(report["projects"], [{"name": "project", "sessions": 1, "subagent_sessions": 0}])

    @unittest.skipIf(os.name == "nt", "Windows symlinks may require administrator privileges")
    def test_relative_scope_matches_recorded_path_through_symlink(self):
        target = self.root / "target"
        target.mkdir()
        alias = self.root / "project"
        alias.symlink_to(target, target_is_directory=True)
        day = "2026-04-04T11:00:00Z"
        self.log("codex/sessions/log.jsonl", codex("session_meta", day, id="root", cwd=str(alias)))
        self.assertEqual(self.collect("--only-project", "project")["totals"]["sessions"], 1)

    def test_codex_first_total_only_snapshot_requires_in_year_baseline(self):
        before = "2025-12-30T12:00:00Z"
        day = "2026-03-05T12:00:00Z"
        snapshot = codex("event_msg", day, type="token_count",
                         info={"total_token_usage": {"input_tokens": 17,
                                                     "cached_input_tokens": 2, "output_tokens": 4}})
        self.log("codex/sessions/local.jsonl",
                 codex("session_meta", day, id="local", model="gpt-5.3-codex"), snapshot)
        self.log("codex/sessions/continued.jsonl",
                 codex("session_meta", before, id="continued", model="gpt-5.3-codex"), snapshot)
        report = self.collect()
        self.assertEqual(report["totals"]["tokens"]["input"], 15)
        self.assertEqual(report["cost"]["priced_tokens"], 0)
        self.assertEqual(report["cost"]["unallocated_snapshots"], 1)

    def test_empty_scan(self):
        report = self.collect()
        self.assertEqual(report["period"], {"start": None, "end": None})
        self.assertEqual(report["totals"]["sessions"], 0)
        self.assertTrue(all(value is None for value in report["totals"]["tokens"].values()))
        self.assertIsNone(report["cost"]["total_tokens"])
        self.assertIsNone(report["cost"]["coverage"])

    def test_codex_fork_keeps_its_own_usage_and_parent_scope(self):
        day = "2026-06-03T12:00:00Z"
        later = "2026-06-04T12:00:00Z"
        original = codex("session_meta", day, id="original", cwd="/work/project", model="gpt-5.3-codex")
        base = count(day, (100, 25, 50))
        fork = codex("session_meta", later, id="fork", forked_from_id="original",
                     forked_from_ordinal_exclusive=7, model="gpt-5.3-codex")
        copied = dict(base, timestamp=later, ordinal=6)
        own = dict(count(later, (150, 25, 53), (50, 0, 3)), ordinal=7)
        self.log("codex/sessions/rollout-original.jsonl", original, base)
        self.log("codex/sessions/rollout-fork.jsonl", fork, original, copied, own)
        report = self.collect("--only-project", "/work/project")
        self.assertEqual(report["totals"]["sessions"], 2)
        self.assertEqual(report["totals"]["tokens"]["input"], 125)
        self.assertEqual(report["totals"]["tokens"]["output"], 53)

    def test_prices_follow_usage_day(self):
        july = "2026-07-29T12:00:00Z"
        august = "2026-08-03T12:00:00Z"
        self.log("codex/sessions/rollout.jsonl",
                 codex("session_meta", july, id="thread", model="gpt-5.6-terra"),
                 count(july, (100_000, 0, 0)),
                 count(august, (200_000, 0, 0), (100_000, 0, 0)))
        self.assertEqual(self.collect()["cost"]["estimated_api_value"], 0.45)


if __name__ == "__main__":
    unittest.main()
