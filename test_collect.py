#!/usr/bin/env python3
"""Tests for collect.py: fake log trees with known answers and planted private strings.

    python3 -m unittest test_collect.py -v
"""
import contextlib
import datetime as dt
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import collect  # noqa: E402

SECRETS = ["SECRET_PROJECT_X", "SECRET_PROMPT_TEXT", "secret.person@example.com", "secretcorp",
           "secret_internal", "TOPSECRET_TOKEN", "Secret Person"]
UTC = dt.timezone.utc
T0 = dt.datetime(2025, 6, 2, 10, 0, 0, tzinfo=UTC)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def ms(t):
    return int(t.timestamp() * 1000)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write_jsonl(path, rows):
    write(path, "".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in rows))


def sec(n):
    return T0 + dt.timedelta(seconds=n)


def asst(uuid, t, rid, content, sid="s1", agent=None, model="claude-opus-4-5-20251101", usage=None):
    d = {"type": "assistant", "uuid": uuid, "timestamp": iso(t), "sessionId": sid, "requestId": rid,
         "cwd": "/Users/someone/SECRET_PROJECT_X",
         "message": {"role": "assistant", "model": model, "content": content, "usage": usage or {}}}
    if agent:
        d["isSidechain"] = True
        d["agentId"] = agent
    return d


def tool(tid, name, inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


def build_logs(home):
    """Fake Claude Code, Codex, Gemini and Claude desktop data for 2025 (window 2025-01-01..2025-12-14 19:00 UTC)."""
    proj = os.path.join(home, ".claude", "projects", "-Users-someone-SECRET_PROJECT_X")
    a1 = asst("a1", sec(10), "r1", [
        {"type": "text", "text": "I'll look. Sorry about that, the code is clean. SECRET_PROMPT_TEXT"},
        tool("t1", "Bash", {"command": "cd /x/SECRET_PROJECT_X && ntn pages list"}),
        tool("t2", "mcp__claude_ai_Notion__notion-fetch", {"id": "SECRET_PROJECT_X"}),
        tool("t3", "mcp__secretcorp_internal__do_thing", {}),
        tool("t4", "Read", {"file_path": "/SECRET_PROJECT_X/a.py"}),
    ], usage={"input_tokens": 10, "output_tokens": 100, "cache_read_input_tokens": 1000,
              "cache_creation_input_tokens": 5})
    write_jsonl(os.path.join(proj, "s1.jsonl"), [
        {"type": "user", "uuid": "u1", "timestamp": iso(T0), "sessionId": "s1", "origin": {"kind": "human"},
         "message": {"role": "user", "content": "can you fix SECRET_PROMPT_TEXT"}},
        a1,
        a1,  # duplicate record (resumed session): counted once
        "{not json",
        asst("a2", sec(20), "r2", [
            tool("t5", "Read", {"file_path": "/SECRET_PROJECT_X/a.py"}),
            tool("t6", "Artifact", {"file_path": "/SECRET_PROJECT_X/page.html"}),
            tool("t7", "Bash", {"command": "git status; gh pr list"}),
        ], usage={"input_tokens": 1, "output_tokens": 50}),
        {"type": "user", "uuid": "u2", "timestamp": iso(sec(21)), "sessionId": "s1",
         "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t6",
                                                  "content": "Published https://claude.ai/artifact/abcdef123456"}]}},
        {"type": "user", "uuid": "u3", "timestamp": iso(sec(30)), "sessionId": "s1", "isCompactSummary": True,
         "message": {"role": "user", "content": "summary of SECRET_PROJECT_X"}},
        asst("old", dt.datetime(2024, 5, 1, tzinfo=UTC), "r0", [tool("t0", "Bash", {"command": "cd /"})]),
    ])
    write_jsonl(os.path.join(proj, "s1", "subagents", "agent-1.jsonl"), [
        asst("h1", sec(40), "r3", [tool("t8", "Bash", {"command": "ls"})], agent="ag1"),
        asst("h2", sec(70), "r4", [tool("t9", "Bash", {"command": "ls"})], agent="ag1"),
        asst("h3", sec(50), "r5", [tool("t10", "Grep", {"pattern": "x"})], agent="ag2"),
        asst("h4", sec(250), "r6", [tool("t11", "Grep", {"pattern": "y"})], agent="ag2"),
        asst("h5", sec(3600), "r7", [tool("t12", "WebFetch", {"url": "https://example.com"})], agent="ag3"),
    ])
    write_jsonl(os.path.join(home, ".claude", "history.jsonl"), [
        {"display": "can you do SECRET_PROMPT_TEXT", "timestamp": ms(T0), "project": "/SECRET_PROJECT_X"},
        {"display": "alright, awesome, thanks!", "timestamp": ms(sec(5))},
        {"display": "Can you again", "timestamp": ms(dt.datetime(2024, 3, 1, tzinfo=UTC))},
    ])

    # Codex
    cx = os.path.join(home, ".codex")
    os.makedirs(cx)
    write(os.path.join(cx, "auth.json"), '{"token": "TOPSECRET_TOKEN"}')
    T1 = T0 + dt.timedelta(days=1)
    con = sqlite3.connect(os.path.join(cx, "state_5.sqlite"))
    con.execute("create table threads (id text primary key, created_at integer, source text, thread_source text,"
                " model text, tokens_used integer, agent_nickname text, cwd text, title text)")
    rows = [("th1", T1, "vscode", "user", "gpt-5.5", 5000, None),
            ("th2", T1, '{"subagent":{"x":1}}', None, "gpt-6.3-astra", 1000, "Gauss"),
            ("th3", T1, '{"subagent":{"x":1}}', "subagent", "gpt-6.3-astra", 0, "Gauss"),
            ("th4", T1, "exec", "subagent", "codex-auto-review", 0, "Noether"),
            ("old", dt.datetime(2024, 1, 1, tzinfo=UTC), "vscode", "user", "gpt-4o", 99, None)]
    for tid, t, src, tsrc, model, tok, nick in rows:
        con.execute("insert into threads values (?,?,?,?,?,?,?,?,?)",
                    (tid, int(t.timestamp()), src, tsrc, model, tok, nick, "/SECRET_PROJECT_X", "SECRET_PROJECT_X"))
    con.commit()
    con.close()
    con = sqlite3.connect(os.path.join(cx, "thread_history_1.sqlite"))
    con.execute("create table thread_items (thread_id text, turn_id text, item_id text, rollout_ordinal integer,"
                " created_at_ms integer, item_json text, item_type text)")
    con.execute("create table thread_turns (thread_id text, turn_id text, status text, started_at integer,"
                " duration_ms integer)")
    items = [
        ("i1", "commandExecution", {"command": "ls SECRET_PROJECT_X", "exitCode": 127, "status": "failed"}),
        ("i2", "commandExecution", {"command": "ls SECRET_PROJECT_X", "exitCode": 127, "status": "failed"}),
        ("i3", "commandExecution", {"command": "echo ok", "exitCode": 0, "status": "completed"}),
        ("i4", "mcpToolCall", {"server": "codex_apps", "tool": "gmail.search", "arguments": "SECRET_PROJECT_X"}),
        ("i5", "mcpToolCall", {"server": "cua_repl", "tool": "click"}),
        ("i6", "mcpToolCall", {"server": "secret_internal", "tool": "y"}),
        ("i7", "sleep", {"durationMs": 1800000}),
        ("i8", "contextCompaction", {}),
        ("i9", "contextCompaction", {}),
        ("i10", "userMessage", {"content": [{"type": "text", "text": "Can you check?\nstill broken, SECRET_PROMPT_TEXT"}]}),
        ("i11", "agentMessage", {"text": "I'll clean this. I'll be quick."}),
        ("i12", "fileChange", {"changes": [{"path": "/SECRET_PROJECT_X/a.py"}]}),
        ("i13", "reasoning", {"text": "thinking"}),
    ]
    for n, (iid, typ, js) in enumerate(items):
        con.execute("insert into thread_items values (?,?,?,?,?,?,?)",
                    ("th1", "turn1", iid, n, ms(T1) + n * 1000, json.dumps(js), typ))
    con.execute("insert into thread_items values (?,?,?,?,?,?,?)",  # duplicate copy of i1
                ("th1", "turn1", "i1", 0, ms(T1), json.dumps(items[0][2]), "commandExecution"))
    con.execute("insert into thread_turns values ('th1','turn1','completed',?,7200000)", (int(T1.timestamp()),))
    con.execute("insert into thread_turns values ('th1','turn2','failed',?,36000000)", (int(T1.timestamp()),))
    con.commit()
    con.close()

    # Gemini / Antigravity: first used in December
    ag = os.path.join(home, ".gemini", "antigravity-cli")
    write(os.path.join(ag, "antigravity-oauth-token"), "TOPSECRET_TOKEN")
    write_jsonl(os.path.join(ag, "brain", "conv1", ".system_generated", "steps.jsonl"), [
        {"created_at": "2025-12-10T10:00:00Z", "model": "gemini-4-neon-high", "tool_calls": [{}, {}, {}],
         "input_tokens": 100, "output_tokens": 10, "cache_read_tokens": 1000, "text": "SECRET_PROMPT_TEXT"},
        {"created_at": "2025-12-10T15:00:00Z", "model": "gemini-4-neon-high", "tool_calls": [{}]},
    ])
    write(os.path.join(home, ".env"), "API_KEY=TOPSECRET_TOKEN\n")

    # Claude desktop code session used once in March, never again
    write(os.path.join(home, "Library", "Application Support", "Claude", "claude-code-sessions", "x", "s.json"),
          json.dumps({"sessionId": "d1", "createdAt": ms(dt.datetime(2025, 3, 3, 9, tzinfo=UTC)),
                      "lastActivityAt": ms(dt.datetime(2025, 3, 3, 10, tzinfo=UTC)), "model": "claude-opus-4-7[1m]",
                      "title": "SECRET_PROJECT_X"}))


def snapshot(root):
    out = {}
    for dp, dn, fn in os.walk(root):
        for f in fn:
            p = os.path.join(dp, f)
            st = os.stat(p)
            out[p] = (st.st_size, st.st_mtime)
    return out


def run_main(argv):
    opened = []
    real_open, real_connect = open, sqlite3.connect

    def spy_open(path, *a, **k):
        opened.append(str(path))
        return real_open(path, *a, **k)

    def spy_connect(path, *a, **k):
        opened.append(str(path))
        return real_connect(path, *a, **k)

    out, err = io.StringIO(), io.StringIO()
    collect.open = spy_open
    collect.sqlite3.connect = spy_connect
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = collect.main(argv)
    finally:
        del collect.open
        collect.sqlite3.connect = real_connect
    return code, out.getvalue(), err.getvalue(), opened


class LogsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.home = os.path.join(cls.tmp, "home")
        build_logs(cls.home)
        before = snapshot(cls.home)
        cls.out_path = os.path.join(cls.tmp, "out.json")
        cls.code, cls.stdout, cls.stderr, cls.opened = run_main(
            ["--home", cls.home, "--year", "2025", "--until", "2025-12-14T19:00", "--tz", "UTC",
             "--out", cls.out_path, "--no-git"])
        cls.after = snapshot(cls.home)
        cls.before = before
        with open(cls.out_path, encoding="utf-8") as fh:
            cls.raw = fh.read()
        cls.d = json.loads(cls.raw)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_exit_and_meta(self):
        self.assertEqual(self.code, 0)
        self.assertEqual(self.d["year"], 2025)
        self.assertEqual(self.d["frozenAt"], "2025-12-14T19:00")
        self.assertEqual(self.d["tz"], "UTC")

    def test_helper_day(self):
        d = self.d
        self.assertEqual(d["helperDay"], "2025-06-02")
        self.assertEqual(d["helpers"], 3)
        self.assertEqual(d["medianSeconds"], 30)
        self.assertEqual(d["longestSeconds"], 200)
        self.assertEqual(d["tenure"], [2, 1, 0, 0])
        hours = [0] * 24
        hours[10], hours[11] = 2, 1
        self.assertEqual(d["hiresByHour"], hours)
        self.assertEqual(d["peak"], {"workers": 3, "time": "10:00"})

    def test_claude_code_counts(self):
        d = self.d
        self.assertEqual(d["bigGo"], 12)
        self.assertEqual(d["cd"], 1)
        self.assertEqual(d["rereads"], 1)
        self.assertEqual(d["artifacts"], 1)
        self.assertEqual(d["replies"], 1)
        self.assertEqual(d["apologies"], 1)
        self.assertEqual(d["cacheRead"], 1000)
        self.assertEqual(d["outTokens"], 150)
        self.assertEqual(d["outDays"], 1)

    def test_codex_counts(self):
        d = self.d
        self.assertEqual(d["codexHelpers"], 3)
        self.assertEqual(d["names"], [["Gauss", 2], ["Noether", 1]])
        self.assertEqual(d["nameCount"], 2)
        self.assertEqual(d["naps"], 1)
        self.assertEqual(d["napHours"], 0.5)
        self.assertEqual(d["retries"], 1)
        self.assertEqual(d["notFound"], 2)
        self.assertEqual(d["longestShiftH"], 2.0)

    def test_combined(self):
        d = self.d
        self.assertEqual(d["buttons"], 12 + 8 + 4)
        self.assertEqual(d["perCube"], 1)
        self.assertEqual(d["wipes"], 3)
        self.assertEqual(d["wipesOne"], 2)
        self.assertEqual(d["svc"], [["Notion", 2], ["Computer use", 1], ["GitHub", 1], ["Gmail", 1]])
        self.assertEqual(dict(d["tokens"]), {"Claude Code": 1166, "Codex": 6000, "Gemini": 1110})
        self.assertEqual((d["canYou"], d["alright"], d["awesome"], d["thanks"]), (2, 1, 1, 1))
        self.assertEqual((d["still"], d["actually"], d["again"]), (1, 0, 0))
        self.assertEqual((d["ill"], d["clean"]), (3, 2))
        self.assertEqual(d["models"], [["Opus 4.7", "a"], ["Opus 4.5", "a"], ["GPT-6.3 Astra", "o"],
                                       ["GPT-5.5", "o"], ["Gemini 4 Neon", "g"]])
        self.assertEqual(d["leaver"], {"name": "Claude Code desktop", "opens": 1, "last": "2025-03-03"})
        self.assertEqual(d["joiner"], {"name": "Antigravity", "actions": 4, "hours": 5, "since": "2025-12-10"})

    def test_privacy(self):
        for blob in (self.raw, self.stdout, self.stderr):
            for s in SECRETS:
                self.assertNotIn(s.lower(), blob.lower())
            self.assertNotIn(self.home, blob)
            self.assertNotIn("Traceback", blob)
        self.assertEqual(self.stdout, "")
        self.assertTrue(any(p.endswith("history.jsonl") for p in self.opened))
        for p in self.opened:
            self.assertNotIn(os.path.basename(p), ("auth.json", ".env", "antigravity-oauth-token"))

    def test_writes_nothing_else(self):
        self.assertEqual(self.before, self.after)
        self.assertEqual(sorted(os.listdir(self.tmp)), ["home", "out.json"])

    def test_schema_types(self):
        d = self.d
        for k in ("helpers", "buttons", "cd", "bigGo", "naps", "wipes", "canYou", "ill"):
            self.assertIsInstance(d[k], int)
        self.assertTrue(all(isinstance(n, str) and co in "aog" for n, co in d["models"]))
        self.assertEqual(len(d["hiresByHour"]), 24)
        self.assertLessEqual(len(d["svc"]), 9)


@unittest.skipIf(shutil.which("git") is None, "git not installed")
class GitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        now = dt.datetime.now(UTC)
        if now < dt.datetime(now.year, 1, 6, tzinfo=UTC):
            raise unittest.SkipTest("needs a few days of the current year")
        cls.year = now.year
        cls.tmp = tempfile.mkdtemp()
        cls.home = os.path.join(cls.tmp, "home")
        mine = os.path.join(cls.home, "code", "SECRET_PROJECT_X")
        other = os.path.join(cls.home, "code", "thirdparty")
        heavy = os.path.join(cls.home, "code", "node_modules", "dep")
        for r in (mine, other, heavy):
            cls.git_init(r)
        me = ("Secret Person", "secret.person@example.com")
        bot = ("Claude", "noreply@anthropic.com")
        stranger = ("Stranger", "stranger@example.org")
        d = lambda day: "%d-01-%02dT12:00:00+00:00" % (cls.year, day)
        cls.commit(mine, me, d(2), "fix: SECRET_PROJECT_X bug", {"a.py": 10},
                   "\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
        cls.commit(mine, me, d(3), "final touches", {"README.md": 5})
        cls.commit(mine, bot, d(4), "add tool", {"b.js": 3, "package-lock.json": 100})
        cls.commit(mine, stranger, d(4), "their work", {"c.py": 2})
        cls.commit(mine, me, "%d-12-31T12:00:00+00:00" % (cls.year - 1), "last year", {"z.py": 1})
        for i in range(3):
            cls.commit(other, stranger, d(2), "upstream %d" % i, {"u%d.py" % i: 4})
        cls.commit(other, me, d(5), "small patch", {"p.py": 1})
        cls.commit(heavy, me, d(5), "skipped dir", {"h.py": 1})
        cls.out_path = os.path.join(cls.tmp, "out.json")
        until = (now + dt.timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M")
        cls.code, cls.stdout, cls.stderr, _ = run_main(
            ["--home", cls.home, "--year", str(cls.year), "--until", until, "--tz", "UTC", "--out", cls.out_path,
             "--git-root", cls.home, "--git-email", "secret.person@example.com"])
        with open(cls.out_path, encoding="utf-8") as fh:
            cls.raw = fh.read()
        cls.d = json.loads(cls.raw)
        cls.until_date = (now + dt.timedelta(minutes=2)).date()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @staticmethod
    def env(extra=None):
        e = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        e.update(extra or {})
        return e

    @classmethod
    def git_init(cls, path):
        os.makedirs(path)
        subprocess.run(["git", "init", "-q", path], check=True, env=cls.env())

    @classmethod
    def commit(cls, repo, who, date, msg, files, trailer=""):
        for name, n in files.items():
            write(os.path.join(repo, name), "".join("line %d\n" % i for i in range(n)))
        subprocess.run(["git", "-C", repo, "add", "-A"], check=True, env=cls.env())
        subprocess.run(["git", "-C", repo, "commit", "-q", "--no-gpg-sign", "-m", msg + trailer], check=True,
                       env=cls.env({"GIT_AUTHOR_NAME": who[0], "GIT_AUTHOR_EMAIL": who[1], "GIT_AUTHOR_DATE": date,
                                    "GIT_COMMITTER_NAME": who[0], "GIT_COMMITTER_EMAIL": who[1],
                                    "GIT_COMMITTER_DATE": date}))

    def test_git_counts(self):
        d = self.d
        self.assertEqual(self.code, 0)
        self.assertEqual(d["commits"], 3)
        self.assertEqual(d["streak"], 3)
        self.assertEqual(d["busiest"], ["%d-01-02" % self.year, 1])
        self.assertEqual(d["coShare"], 33)
        self.assertEqual(d["fixCommits"], 1)
        self.assertEqual(d["final"], 1)
        self.assertEqual(d["linesAdded"], 18)
        self.assertEqual(d["codeLines"], 13)
        self.assertEqual(d["days"][:5], [0, 1, 1, 1, 0])
        self.assertEqual(len(d["days"]), (self.until_date - dt.date(self.year, 1, 1)).days + 1)

    def test_git_privacy(self):
        for blob in (self.raw, self.stdout, self.stderr):
            for s in SECRETS + ["stranger", "thirdparty"]:
                self.assertNotIn(s.lower(), blob.lower())
            self.assertNotIn("Traceback", blob)


class RobustnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_empty_home(self):
        home = os.path.join(self.tmp, "home")
        os.makedirs(home)
        out = os.path.join(self.tmp, "o.json")
        code, so, se, _ = run_main(["--home", home, "--year", "2025", "--tz", "UTC", "--out", out, "--no-git"])
        self.assertEqual(code, 0)
        self.assertEqual(set(json.loads(read(out))), {"year", "frozenAt", "tz"})
        self.assertNotIn("Traceback", se)

    def test_corrupt_files(self):
        home = os.path.join(self.tmp, "home")
        write(os.path.join(home, ".codex", "state_5.sqlite"), "not a database SECRET_PROJECT_X")
        write(os.path.join(home, ".codex", "thread_history_1.sqlite"), "garbage")
        write(os.path.join(home, ".claude", "projects", "p", "x.jsonl"), '{"type":"assistant", broken\n[1,2]\n')
        write(os.path.join(home, ".claude", "history.jsonl"), "\x00\x01 SECRET_PROMPT_TEXT\n")
        write(os.path.join(home, ".gemini", "antigravity-cli", "brain", "c", "x.jsonl"), "{{{\n")
        out = os.path.join(self.tmp, "o.json")
        code, so, se, _ = run_main(["--home", home, "--year", "2025", "--tz", "UTC", "--out", out, "--no-git"])
        self.assertEqual(code, 0)
        self.assertNotIn("Traceback", se)
        for s in SECRETS:
            self.assertNotIn(s, se + so + read(out))

    def test_cli_subprocess(self):
        home = os.path.join(self.tmp, "home")
        build_logs(home)
        out = os.path.join(self.tmp, "o.json")
        r = subprocess.run([sys.executable, os.path.join(HERE, "collect.py"), "--home", home, "--year", "2025",
                            "--until", "2025-12-14T19:00", "--tz", "Europe/Berlin", "--out", out, "--no-git"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "")
        self.assertIn("Claude Code", r.stderr)
        d = json.loads(read(out))
        self.assertEqual(d["tz"], "Europe/Berlin")
        self.assertEqual(d["helpers"], 3)
        self.assertEqual(d["peak"]["time"], "12:00")   # 10:00 UTC is 12:00 in Berlin in June
        for s in SECRETS:
            self.assertNotIn(s, r.stderr + read(out))


class ModelNameTest(unittest.TestCase):
    def test_pretty(self):
        P = collect.pretty_model
        self.assertEqual(P("claude-opus-4-5-20251101"), ("Opus 4.5", "a"))
        self.assertEqual(P("claude-opus-4-8[1m]"), ("Opus 4.8", "a"))
        self.assertEqual(P("claude-opus-5"), ("Opus 5", "a"))
        self.assertEqual(P("claude-haiku-4-5-20251001"), ("Haiku 4.5", "a"))
        self.assertEqual(P("claude-3-5-sonnet-20241022"), ("Sonnet 3.5", "a"))
        self.assertEqual(P("gpt-5.5"), ("GPT-5.5", "o"))
        self.assertEqual(P("gpt-6.3-astra"), ("GPT-6.3 Astra", "o"))
        self.assertEqual(P("gemini-4-neon-high"), ("Gemini 4 Neon", "g"))
        self.assertEqual(P("gemini-2.5-pro"), ("Gemini 2.5 Pro", "g"))
        for bad in ("<synthetic>", "codex-auto-review", "default", "unknown", None, "my-private-model"):
            self.assertIsNone(P(bad))

    def test_brands(self):
        self.assertEqual(collect.brand_of("claude_ai_Notion"), "Notion")
        self.assertEqual(collect.brand_of("plugin_foo_github"), "GitHub")
        self.assertEqual(collect.brand_of("claude-in-chrome"), "Claude in Chrome")
        self.assertIsNone(collect.brand_of("secretcorp_internal"))
        self.assertIsNone(collect.brand_of("makeshift"))


if __name__ == "__main__":
    unittest.main()
