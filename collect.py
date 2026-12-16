#!/usr/bin/env python3
"""AI year wrapped: collect yearly totals from the AI-tool logs on this computer.

    python3 collect.py [--year 2026] [--until 2026-12-14T19:00] [--tz Europe/Berlin]
                       [--out wrapped-data.json] [--git-root ~ ...] [--git-email a@b ...]

Python 3.9+, standard library only, no network. Writes one JSON object (see SCHEMA.md) to --out
and a short per-source summary to stderr. Nothing else is written.

Privacy: logs are parsed in memory and only aggregate counts are kept. The output never contains
prompt or reply text, file paths, repo/project names, emails or secrets. The only names that can
appear are model names, well-known public app names (fixed whitelist), Codex helper nicknames and
AI tool product names. Credential files (~/.codex/auth.json, .env, OAuth tokens, keychains) are
never opened. SQLite databases are opened read-only.

Every source is optional. If a tool is missing or a number cannot be computed, the field is left
out. Read-only: the only git commands used are rev-parse, log, rev-list, ls-files and config --get.
"""
import argparse
import bisect
import collections
import datetime as dt
import glob
import hashlib
import json
import math
import os
import re
import sqlite3
import statistics
import subprocess
import sys

C = collections.Counter
DD = collections.defaultdict

# --------------------------------------------------------------------------- time helpers


class Win:
    """Counting window: [start of year, until) in a time zone."""

    def __init__(self, year, until, tzname):
        self.tz = None
        self.tzname = tzname
        if tzname:
            try:
                from zoneinfo import ZoneInfo
                self.tz = ZoneInfo(tzname)
            except Exception:
                raise SystemExit("Unknown time zone: %s" % tzname)
        if until:
            try:
                u = dt.datetime.fromisoformat(until)
            except ValueError:
                raise SystemExit("--until must look like 2026-12-14T19:00")
            if u.tzinfo is None:
                u = u.replace(tzinfo=self.tz) if self.tz else u.astimezone()
        else:
            u = dt.datetime.now(self.tz) if self.tz else dt.datetime.now().astimezone()
        self.year = year or u.year
        s = dt.datetime(self.year, 1, 1)
        s = s.replace(tzinfo=self.tz) if self.tz else s.astimezone()
        y_end = dt.datetime(self.year + 1, 1, 1)
        y_end = y_end.replace(tzinfo=self.tz) if self.tz else y_end.astimezone()
        if u > y_end:
            u = y_end
        self.start = s.timestamp()
        self.end = u.timestamp()
        self.until = u
        if not self.tzname:
            try:
                self.tzname = str(u.tzinfo)
            except Exception:
                self.tzname = None

    def ok(self, t):
        return t is not None and self.start <= t < self.end

    def local(self, t):
        return dt.datetime.fromtimestamp(t, self.tz) if self.tz else dt.datetime.fromtimestamp(t).astimezone()

    def day(self, t):
        return self.local(t).strftime("%Y-%m-%d")


def parse_iso(s):
    if not isinstance(s, str) or not s:
        return None
    s = s.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        try:  # Python 3.9 only takes 3 or 6 fraction digits
            d = dt.datetime.fromisoformat(re.sub(r"\.\d+", "", s))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.timestamp()


def any_ts(v):
    """Epoch seconds from ms/s numbers or ISO strings."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        x = float(v)
        return x / 1000.0 if x > 1e12 else x
    s = str(v).strip()
    if s.isdigit():
        return any_ts(int(s))
    return parse_iso(s)


def jsonl(path):
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return
    with fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                yield d


def ro_sqlite(path, immutable=False):
    p = os.path.abspath(path).replace("%", "%25").replace("?", "%3f").replace("#", "%23")
    return sqlite3.connect("file:" + p + "?mode=ro" + ("&immutable=1" if immutable else ""), uri=True)


def cols_of(con, table):
    try:
        return [r[1] for r in con.execute('pragma table_info("%s")' % table)]
    except sqlite3.Error:
        return []


def versioned(directory, stem):
    """Newest <stem>_<n>.sqlite in a directory (the version suffix changes between releases)."""
    best = None
    for p in glob.glob(os.path.join(glob.escape(directory), stem + "_*.sqlite")):
        m = re.search(r"_(\d+)\.sqlite$", p)
        if m and (best is None or int(m.group(1)) > best[0]):
            best = (int(m.group(1)), p)
    return best[1] if best else None


# --------------------------------------------------------------------------- vocabularies

# Well-known public services only. Anything else (custom / private MCP servers) is dropped.
BRANDS = [
    ("claude-in-chrome", "Claude in Chrome"), ("claude_in_chrome", "Claude in Chrome"),
    ("computer-use", "Computer use"), ("computer_use", "Computer use"), ("cua_repl", "Computer use"),
    ("notion", "Notion"), ("gmail", "Gmail"), ("google_calendar", "Google Calendar"),
    ("google-calendar", "Google Calendar"), ("google_drive", "Google Drive"), ("google-drive", "Google Drive"),
    ("google_contacts", "Google Contacts"), ("slack", "Slack"), ("github", "GitHub"), ("gitlab", "GitLab"),
    ("linear", "Linear"), ("circleback", "Circleback"), ("fireflies", "Fireflies"), ("granola", "Granola"),
    ("pandadoc", "PandaDoc"), ("playwright", "Playwright"), ("chrome-devtools", "Chrome DevTools"),
    ("ahrefs", "Ahrefs"), ("whimsical", "Whimsical"), ("make", "Make"), ("higgsfield", "Higgsfield"),
    ("attio", "Attio"), ("context7", "Context7"), ("figma", "Figma"), ("sentry", "Sentry"),
    ("vercel", "Vercel"), ("supabase", "Supabase"), ("stripe", "Stripe"), ("canva", "Canva"),
    ("airtable", "Airtable"), ("hubspot", "HubSpot"), ("zapier", "Zapier"), ("n8n", "n8n"),
    ("firecrawl", "Firecrawl"), ("exa", "Exa"), ("perplexity", "Perplexity"), ("asana", "Asana"),
    ("atlassian", "Atlassian"), ("jira", "Jira"), ("confluence", "Confluence"), ("clickup", "ClickUp"),
    ("monday", "monday.com"), ("cloudflare", "Cloudflare"), ("dropbox", "Dropbox"), ("box", "Box"),
    ("intercom", "Intercom"), ("zoom", "Zoom"), ("salesforce", "Salesforce"), ("shopify", "Shopify"),
    ("todoist", "Todoist"), ("trello", "Trello"), ("miro", "Miro"), ("outlook", "Outlook"),
    ("microsoft_teams", "Microsoft Teams"), ("sharepoint", "SharePoint"), ("onedrive", "OneDrive"),
    ("brave", "Brave Search"), ("tavily", "Tavily"), ("puppeteer", "Puppeteer"), ("docker", "Docker"),
]
CLI_BRANDS = {"ntn": "Notion", "gh": "GitHub", "glab": "GitLab", "vercel": "Vercel", "stripe": "Stripe",
              "supabase": "Supabase", "wrangler": "Cloudflare", "linear": "Linear"}


def brand_of(server):
    s = (server or "").lower()
    s = re.sub(r"^(claude_ai_|plugin_[^_]+_)", "", s)
    for k, v in BRANDS:
        if s == k or s.startswith(k + "_") or s.startswith(k + "-") or s.startswith(k + "."):
            return v
    return None


PROMPT_WORDS = {
    "canYou": r"\bcan you\b", "alright": r"\balright\b", "awesome": r"\bawesome",
    "thanks": r"\bthank(s| you)\b|\bthx\b|\bdanke\b", "still": r"\bstill\b",
    "actually": r"\bactually\b", "again": r"\bagain\b",
}
PROMPT_RX = {k: re.compile(v, re.I | re.M) for k, v in PROMPT_WORDS.items()}
ILL_RX = re.compile(r"\bi['’]ll\b", re.I)
CLEAN_RX = re.compile(r"\bclean(ly)?\b", re.I)
SORRY_RX = re.compile(r"\b(i apologi[sz]e|sorry)\b", re.I)

SEG = re.compile(r"&&|\|\||;|\||\n")
ENVASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
HEREDOC = re.compile(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?")


def strip_heredocs(cmd):
    out, term = [], None
    for ln in (cmd or "").split("\n"):
        if term is not None:
            if ln.strip() == term:
                term = None
            continue
        out.append(ln)
        mm = HEREDOC.search(ln)
        if mm:
            term = mm.group(1)
    return "\n".join(out)


def seg_firsts(cmd):
    for seg in SEG.split(strip_heredocs(cmd)):
        toks = seg.strip().split()
        while toks and (ENVASSIGN.match(toks[0]) or toks[0] in ("sudo", "time", "env", "(", "{", "!", "then", "do", "else")):
            toks = toks[1:]
        if toks:
            yield os.path.basename(toks[0].lstrip("("))


def first_tok(s):
    s = (s or "").strip().split()
    return os.path.basename(s[0]) if s else ""


# --------------------------------------------------------------------------- model names

def pretty_model(mid):
    """Model id -> (pretty name, company) or None."""
    if not isinstance(mid, str):
        return None
    m = mid.strip().lower()
    m = re.sub(r"\[.*?\]$", "", m)            # context-window variants: claude-opus-4-8[1m]
    m = m.split("/")[-1]                       # provider prefixes: anthropic/claude-..., models/gemini-...
    m = re.sub(r"^(us|eu|apac|global)\.anthropic\.|^anthropic\.", "", m)
    m = re.sub(r"-v\d+(:\d+)?$", "", m)
    m = re.sub(r"[-@]\d{8}$", "", m)            # date stamps
    if not m or m in ("<synthetic>", "unknown", "default", "auto"):
        return None
    if m.startswith("claude"):
        parts = [p for p in m.split("-")[1:] if p]
        fam = [p for p in parts if not re.fullmatch(r"\d+(\.\d+)?", p)]
        nums = [p for p in parts if re.fullmatch(r"\d+(\.\d+)?", p)]
        if not fam or not nums or len(fam) > 1:
            return None
        return "%s %s" % (fam[0].capitalize(), ".".join(nums[:2])), "a"
    if m.startswith("gemini"):
        parts = m.split("-")[1:]
        parts = [p for p in parts if p not in ("high", "low", "medium", "xhigh", "minimal", "preview", "exp", "latest")
                 and not re.fullmatch(r"\d{2}-\d{2}|\d{4}|\d{3,}", p)]
        if not parts:
            return None
        return "Gemini " + " ".join(p if re.match(r"\d", p) else p.capitalize() for p in parts), "g"
    if "auto-review" in m or "review" in m.split("-"):
        return None
    if m.startswith("gpt-"):
        parts = m.split("-")[1:]
        if not parts:
            return None
        rest = [p for p in parts[1:] if p not in ("high", "low", "medium", "xhigh", "minimal")]
        return "GPT-" + parts[0] + "".join(" " + p.capitalize() for p in rest), "o"
    if re.fullmatch(r"o\d+(-mini|-pro)?", m):
        return m.replace("-", " "), "o"
    if m.startswith("codex-") and re.search(r"\d", m):
        return "Codex " + " ".join(p.capitalize() for p in m.split("-")[1:]), "o"
    return None


FAMILY_RANK = {"opus": 0, "sonnet": 1, "fable": 2, "haiku": 3}


def model_sort_key(item):
    name, co = item
    nums = re.findall(r"\d+(?:\.\d+)?", name)
    ver = tuple(float(x) for x in nums[:1]) if nums else (0.0,)
    first_word = name.split()[0].lower()
    fam = FAMILY_RANK.get(first_word, 9)
    return ("aog".index(co), tuple(-v for v in ver), fam, name)


# --------------------------------------------------------------------------- Claude Code

def claude_code(home, win, acc, notes):
    root = os.path.join(home, ".claude")
    if not os.path.isdir(root):
        return
    res = {}
    seen_rec, seen_tool, seen_req = set(), set(), set()
    req_usage = {}
    req_day = {}
    models = set()
    sess_human = DD(list)
    sess_tool_all = DD(list)
    span = {}
    bins = acc["bins"]
    svc = acc["svc"]
    wipes = C()
    cd = tools = replies = apologies = ill = clean = 0
    reads = DD(C)
    art_ids, art_urls = set(), set()
    art_publish = 0
    first = last = None
    SUB = os.sep + "subagents" + os.sep
    files = sorted(glob.glob(os.path.join(glob.escape(root), "projects", "**", "*.jsonl"), recursive=True))
    for f in files:
        sub_file = SUB in f
        try:
            fh = open(f, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"assistant"' not in line:
                    if '"user"' not in line:
                        continue
                    # user records are only needed for human prompts, compactions and artifact results
                    if not ('"origin"' in line or "isCompactSummary" in line or "artifact/" in line):
                        continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(d, dict):
                    continue
                k = d.get("type")
                if k not in ("user", "assistant"):
                    continue
                t = parse_iso(d.get("timestamp"))
                if not win.ok(t):
                    continue
                u = d.get("uuid")
                if u:
                    if u in seen_rec:
                        continue
                    seen_rec.add(u)
                sid = d.get("sessionId")
                aid = d.get("agentId") if (sub_file or d.get("isSidechain")) else None
                m = d.get("message") if isinstance(d.get("message"), dict) else {}
                content = m.get("content")
                first = t if first is None or t < first else first
                last = t if last is None or t > last else last
                if d.get("isCompactSummary"):
                    wipes[sid] += 1
                if k == "assistant":
                    model = m.get("model")
                    r = d.get("requestId") or m.get("id")
                    us = m.get("usage") if isinstance(m.get("usage"), dict) else {}
                    if r:
                        cur = req_usage.setdefault(r, {})
                        for fld in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
                            v = us.get(fld)
                            if isinstance(v, (int, float)):
                                cur[fld] = max(cur.get(fld, 0), v)
                        if r not in req_day:
                            req_day[r] = win.day(t)
                        if r not in seen_req:
                            seen_req.add(r)
                    if model and model != "<synthetic>":
                        models.add(model)
                        if aid:
                            s = span.setdefault(aid, [t, t])
                            s[0] = min(s[0], t)
                            s[1] = max(s[1], t)
                        bins[int(t // 300)].add(("h", aid) if aid else ("s", sid))
                    if isinstance(content, list):
                        for b in content:
                            if not isinstance(b, dict):
                                continue
                            bt = b.get("type")
                            if bt == "text":
                                tx = b.get("text") or ""
                                replies += 1
                                if SORRY_RX.search(tx):
                                    apologies += 1
                                ill += len(ILL_RX.findall(tx))
                                clean += len(CLEAN_RX.findall(tx))
                            elif bt == "tool_use":
                                tid = b.get("id")
                                if tid in seen_tool:
                                    continue
                                seen_tool.add(tid)
                                tools += 1
                                sess_tool_all[sid].append(t)
                                n = b.get("name") or ""
                                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                                if n.startswith("mcp__"):
                                    p = n.split("__")
                                    br = brand_of(p[1]) if len(p) >= 3 else None
                                    if br:
                                        svc[br] += 1
                                elif n == "Bash":
                                    cmd = inp.get("command") if isinstance(inp.get("command"), str) else ""
                                    if first_tok(cmd) == "cd":
                                        cd += 1
                                    for w in set(seg_firsts(cmd)):
                                        if w in CLI_BRANDS:
                                            svc[CLI_BRANDS[w]] += 1
                                elif n == "Read":
                                    fp = inp.get("file_path")
                                    if isinstance(fp, str) and fp:
                                        reads[sid][hashlib.sha1(fp.encode("utf-8", "replace")).hexdigest()] += 1
                                elif n == "Artifact":
                                    a = inp.get("action") or "publish"
                                    if a == "publish" and not inp.get("asset"):
                                        art_publish += 1
                                        art_ids.add(tid)
                                        url = inp.get("url")
                                        if isinstance(url, str):
                                            mm = ART_RX.search(url)
                                            if mm:
                                                art_urls.add(mm.group(1))
                else:
                    if isinstance(content, list) and art_ids:
                        for b in content:
                            if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") in art_ids \
                                    and not b.get("is_error"):
                                mm = ART_RX.search(json.dumps(b.get("content")))
                                if mm:
                                    art_urls.add(mm.group(1))
                    if not aid:
                        o = d.get("origin")
                        o = o.get("kind") if isinstance(o, dict) else o
                        if o == "human" and not d.get("isMeta"):
                            sess_human[sid].append(t)
    notes["claude_files"] = len(files)

    # tokens
    tok = C()
    out_days = set()
    for r, us in req_usage.items():
        for k2, v in us.items():
            tok[k2] += v
        if us.get("output_tokens"):
            out_days.add(req_day.get(r))
    total = sum(tok.values())
    if total:
        acc["tokens"]["Claude Code"] += total
        res["cacheRead"] = int(tok["cache_read_input_tokens"])
    if tok["output_tokens"]:
        res["outTokens"] = int(tok["output_tokens"])
        res["outDays"] = len(out_days)
    for mdl in models:
        acc["models"].add(mdl)
    if seen_tool:
        acc["buttons"] += tools
        res["cd"] = cd
    if replies:
        res["replies"] = replies
        res["apologies"] = apologies
        acc["ill"] += ill
        acc["clean"] += clean
    if reads:
        res["rereads"] = sum(c - 1 for s in reads.values() for c in s.values() if c > 1)
    for sid, n in wipes.items():
        acc["wipes"][("cc", sid)] += n
    if art_publish:
        # distinct artifact URLs; a publish whose URL could not be seen counts as one
        res["artifacts"] = len(art_urls) if art_urls else art_publish

    # most tool calls (helpers included) after one human prompt
    best = 0
    for sid, tl in sess_tool_all.items():
        hp = sorted(sess_human.get(sid, []))
        if not hp:
            continue
        cnt = C(bisect.bisect_right(hp, t) for t in tl)
        cnt.pop(0, None)
        if cnt:
            best = max(best, max(cnt.values()))
    if best:
        res["bigGo"] = best

    # busiest helper day
    hires = DD(list)
    for s, e in span.values():
        hires[win.day(s)].append((s, e))
    if hires:
        pick = min(hires, key=lambda x: (-len(hires[x]), x))
        H = hires[pick]
        L = sorted(e - s for s, e in H)
        hours = C(win.local(s).hour for s, _ in H)
        res["helperDay"] = pick
        res["helpers"] = len(H)
        res["hiresByHour"] = [hours[i] for i in range(24)]
        res["medianSeconds"] = int(round(statistics.median(L)))
        res["longestSeconds"] = int(round(L[-1]))
        res["tenure"] = [sum(x < 60 for x in L), sum(60 <= x < 300 for x in L),
                         sum(300 <= x < 600 for x in L), sum(x >= 600 for x in L)]
        acc["helper_day"] = pick
    if first is not None:
        acc["activity"]["Claude Code"] = {"first": first, "last": last, "actions": tools}

    # prompt history
    hp = os.path.join(root, "history.jsonl")
    hn = 0
    for d in jsonl(hp):
        t = d.get("timestamp")
        t = t / 1000.0 if isinstance(t, (int, float)) else None
        if not win.ok(t):
            continue
        hn += 1
        tx = d.get("display") if isinstance(d.get("display"), str) else ""
        for k, rx in PROMPT_RX.items():
            if rx.search(tx):
                acc["prompt"][k] += 1
        a = acc["activity"].setdefault("Claude Code", {"first": t, "last": t, "actions": 0})
        a["first"] = min(a["first"], t)
        a["last"] = max(a["last"], t)
    if hn:
        acc["prompt_sources"] += 1
    return res


ART_RX = re.compile(r"claude\.ai/(?:code/)?artifacts?/([A-Za-z0-9_-]{6,})")


# --------------------------------------------------------------------------- Codex

CODEX_ACTIONS = {"commandExecution", "fileChange", "mcpToolCall", "webSearch", "dynamicToolCall",
                 "collabAgentToolCall", "imageView", "imageGeneration", "sleep"}


def codex(home, win, acc, notes):
    root = os.environ.get("CODEX_HOME") if acc.get("use_env") else None
    root = root or os.path.join(home, ".codex")
    if not os.path.isdir(root):
        return
    res = {}
    threads = {}
    state = versioned(root, "state")
    if state:
        con = ro_sqlite(state)
        try:
            cols = set(cols_of(con, "threads"))
            want = ["id", "created_at", "source", "thread_source", "model", "tokens_used", "agent_nickname"]
            sel = ", ".join(c if c in cols else "NULL" for c in want)
            ntok = 0
            nicks = C()
            subs = 0
            for tid, ca, src, tsrc, model, tokn, nick in con.execute("select %s from threads" % sel):
                ca = any_ts(ca)
                if not win.ok(ca):
                    continue
                sub = (isinstance(src, str) and src.startswith('{"subagent"')) or tsrc == "subagent"
                threads[tid] = sub
                if model:
                    acc["models"].add(model)
                ntok += tokn or 0
                if sub:
                    subs += 1
                    if nick:
                        nicks[nick] += 1
                a = acc["activity"].setdefault("Codex", {"first": ca, "last": ca, "actions": 0})
                a["first"] = min(a["first"], ca)
                a["last"] = max(a["last"], ca)
            if ntok:
                acc["tokens"]["Codex"] += ntok
            if subs:
                res["codexHelpers"] = subs
            if nicks:
                res["names"] = [[n, c] for n, c in nicks.most_common(9)]
                res["nameCount"] = len(nicks)
        finally:
            con.close()

    hist = sorted(glob.glob(os.path.join(glob.escape(root), "thread_history_*.sqlite")))
    if not hist:
        return res
    seen = set()
    types = C()
    sleeps = []
    exit127 = retries = 0
    last_cmd = {}
    wipes = C()
    longest = 0
    ill = clean = 0
    nuser = 0
    bins = acc["bins"]
    helper_day = acc.get("helper_day")
    for db in hist:
        try:
            con = ro_sqlite(db)
        except sqlite3.Error:
            continue
        try:
            icols = set(cols_of(con, "thread_items"))
            if {"thread_id", "item_id", "created_at_ms", "item_type", "item_json"} <= icols:
                order = "thread_id, created_at_ms" + (", rollout_ordinal" if "rollout_ordinal" in icols else "")
                q = "select thread_id, item_id, created_at_ms, item_type, item_json from thread_items order by " + order
                for tid, iid, ms, typ, js in con.execute(q):
                    if ms is None:
                        continue
                    t = ms / 1000.0
                    if not win.ok(t) or (iid, ms) in seen:
                        continue
                    seen.add((iid, ms))
                    types[typ] += 1
                    if typ != "userMessage":
                        bins[int(t // 300)].add(("c", tid))
                    if typ not in ("commandExecution", "mcpToolCall", "sleep", "userMessage", "agentMessage"):
                        if typ == "contextCompaction":
                            wipes[tid] += 1
                        continue
                    try:
                        d = json.loads(js)
                    except (ValueError, TypeError):
                        continue
                    if not isinstance(d, dict):
                        continue
                    if typ == "commandExecution":
                        ec = d.get("exitCode")
                        if ec == 127:
                            exit127 += 1
                        failed = d.get("status") == "failed" or ec not in (0, None)
                        h = hashlib.sha1(str(d.get("command")).encode("utf-8", "replace")).digest()
                        prev = last_cmd.get(tid)
                        if prev and prev[1] and prev[0] == h:
                            retries += 1
                        last_cmd[tid] = (h, failed)
                    elif typ == "mcpToolCall":
                        sv = d.get("server") or ""
                        br = brand_of((d.get("tool") or "").split(".")[0]) if sv == "codex_apps" else brand_of(sv)
                        if br:
                            acc["svc"][br] += 1
                    elif typ == "sleep":
                        sleeps.append(d.get("durationMs") or 0)
                    elif typ == "userMessage":
                        nuser += 1
                        parts = d.get("content")
                        if isinstance(parts, list):
                            tx = "\n".join(x.get("text") or "" for x in parts if isinstance(x, dict) and x.get("type") == "text")
                        else:
                            tx = d.get("text") if isinstance(d.get("text"), str) else ""
                        for k, rx in PROMPT_RX.items():
                            if rx.search(tx):
                                acc["prompt"][k] += 1
                    elif typ == "agentMessage":
                        tx = d.get("text") if isinstance(d.get("text"), str) else ""
                        ill += len(ILL_RX.findall(tx))
                        clean += len(CLEAN_RX.findall(tx))
            tcols = set(cols_of(con, "thread_turns"))
            if {"status", "started_at", "duration_ms"} <= tcols:
                for st, started, dur in con.execute("select status, started_at, duration_ms from thread_turns"):
                    if win.ok(any_ts(started)) and st == "completed" and dur:
                        longest = max(longest, dur)
        except sqlite3.Error:
            notes["codex_db_errors"] += 1
        finally:
            con.close()
    if not seen:
        return res
    acts = sum(types[k] for k in CODEX_ACTIONS)
    acc["buttons"] += acts
    a = acc["activity"].setdefault("Codex", {"first": None, "last": None, "actions": 0})
    a["actions"] += acts
    res["naps"] = len(sleeps)
    res["napHours"] = round(sum(sleeps) / 3.6e6, 1)
    if types["commandExecution"]:
        res["retries"] = retries
        res["notFound"] = exit127
    for tid, n in wipes.items():
        acc["wipes"][("cx", tid)] += n
    if not wipes:
        acc["wipes_sources"] += 1
    if longest:
        res["longestShiftH"] = round(longest / 3.6e6, 1)
    if types["agentMessage"]:
        acc["ill"] += ill
        acc["clean"] += clean
    if nuser:
        acc["prompt_sources"] += 1
    return res


# --------------------------------------------------------------------------- Claude desktop (Cowork, desktop code)

def app_support(home, app):
    cands = [os.path.join(home, "Library", "Application Support", app), os.path.join(home, ".config", app)]
    appdata = os.environ.get("APPDATA") if os.name == "nt" else None
    if appdata:
        cands.append(os.path.join(appdata, app))
    return [c for c in cands if os.path.isdir(c)]


def walk_files(root, prune=()):
    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if d not in prune)
        for f in sorted(fn):
            yield dp, f


def claude_desktop(home, win, acc, notes):
    res = {}
    for base in app_support(home, "Claude"):
        cw = os.path.join(base, "local-agent-mode-sessions")
        if os.path.isdir(cw):
            sessions = 0
            tool_ids = set()
            first = last = None
            for dp, f in walk_files(cw):
                p = os.path.join(dp, f)
                rel = os.path.relpath(p, cw).split(os.sep)
                if f.endswith(".jsonl"):
                    if len(rel) != 4 or any(x.startswith(".") for x in rel[:-1]):
                        continue
                    for e in jsonl(p):
                        t = any_ts(e.get("timestamp") or e.get("_audit_timestamp"))
                        if not win.ok(t):
                            continue
                        m = e.get("message")
                        if e.get("type") != "assistant" or not isinstance(m, dict):
                            continue
                        first = t if first is None or t < first else first
                        last = t if last is None or t > last else last
                        if m.get("model") and m["model"] != "<synthetic>":
                            acc["models"].add(m["model"])
                        for c in m.get("content") or []:
                            if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("id") not in tool_ids:
                                tool_ids.add(c.get("id"))
                elif f.endswith(".json") and not f.startswith("."):
                    try:
                        with open(p, encoding="utf-8", errors="replace") as fh:
                            d = json.load(fh)
                    except (OSError, ValueError):
                        continue
                    if isinstance(d, dict) and "sessionId" in d and "createdAt" in d:
                        c = any_ts(d.get("createdAt"))
                        if win.ok(c):
                            sessions += 1
                            if d.get("model"):
                                acc["models"].add(d["model"])
                            first = c if first is None or c < first else first
                            last = c if last is None or c > last else last
            if tool_ids:
                acc["buttons"] += len(tool_ids)
            if first is not None:
                acc["activity"]["Cowork"] = {"first": first, "last": last, "actions": len(tool_ids), "opens": sessions}
        cs = os.path.join(base, "claude-code-sessions")
        if os.path.isdir(cs):
            n = 0
            first = last = None
            for dp, f in walk_files(cs):
                if not f.endswith(".json"):
                    continue
                try:
                    with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                        d = json.load(fh)
                except (OSError, ValueError):
                    continue
                if not isinstance(d, dict) or "sessionId" not in d or "createdAt" not in d:
                    continue
                c = any_ts(d.get("createdAt"))
                if not win.ok(c):
                    continue
                n += 1
                if d.get("model"):
                    acc["models"].add(d["model"])
                la = any_ts(d.get("lastActivityAt")) or c
                la = min(la, win.end - 1)
                first = c if first is None or c < first else first
                last = la if last is None or la > last else last
            if n:
                acc["activity"]["Claude Code desktop"] = {"first": first, "last": last, "actions": 0, "opens": n}
    return res


# --------------------------------------------------------------------------- Cursor

def cursor(home, win, acc, notes):
    for base in app_support(home, "Cursor"):
        dbp = os.path.join(base, "User", "globalStorage", "state.vscdb")
        if not os.path.isfile(dbp):
            continue
        con = ro_sqlite(dbp, immutable=True)
        n = 0
        first = last = None
        try:
            for k, v in con.execute("select key, value from cursorDiskKV where key like 'composerData:%'"):
                try:
                    d = json.loads(v)
                except (ValueError, TypeError):
                    continue
                if not isinstance(d, dict):
                    continue
                c = any_ts(d.get("createdAt"))
                la = any_ts(d.get("lastUpdatedAt")) or c
                if win.ok(c):
                    n += 1
                    first = c if first is None or c < first else first
                if la is not None and win.ok(la):
                    last = la if last is None or la > last else last
                    first = la if first is None or la < first else first
                mc = d.get("modelConfig")
                if isinstance(mc, dict) and win.ok(la):
                    acc["models"].add(mc.get("modelName"))
        except sqlite3.Error:
            notes["cursor_db_errors"] += 1
        finally:
            con.close()
        if first is not None:
            acc["activity"]["Cursor"] = {"first": first, "last": last or first, "actions": 0, "opens": n}
    return {}


# --------------------------------------------------------------------------- Gemini CLI / Antigravity

def gemini(home, win, acc, notes):
    g = os.path.join(home, ".gemini")
    if not os.path.isdir(g):
        return {}
    brain = os.path.join(g, "antigravity-cli", "brain")
    if os.path.isdir(brain):
        tc = tok = 0
        first = last = None
        for dp, f in walk_files(brain):
            if not f.endswith(".jsonl"):
                continue
            for e in jsonl(os.path.join(dp, f)):
                t = any_ts(e.get("created_at"))
                if not win.ok(t):
                    continue
                first = t if first is None or t < first else first
                last = t if last is None or t > last else last
                if e.get("model"):
                    acc["models"].add(e["model"])
                if isinstance(e.get("tool_calls"), list):
                    tc += len(e["tool_calls"])
                for fld in ("input_tokens", "output_tokens", "cache_read_tokens"):
                    v = e.get(fld)
                    if isinstance(v, (int, float)):
                        tok += int(v)
        if first is not None:
            acc["buttons"] += tc
            acc["tokens"]["Gemini"] += tok
            acc["activity"]["Antigravity"] = {"first": first, "last": last, "actions": tc}
    tmp = os.path.join(g, "tmp")
    if os.path.isdir(tmp):
        tc = tok = 0
        first = last = None
        for dp, f in walk_files(tmp):
            if not (f.endswith(".jsonl") or (f.startswith("session-") and f.endswith(".json"))):
                continue
            if f.endswith(".jsonl"):
                items = jsonl(os.path.join(dp, f))
            else:
                try:
                    with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                        d = json.load(fh)
                    items = d.get("messages") if isinstance(d, dict) and isinstance(d.get("messages"), list) else []
                except (OSError, ValueError):
                    continue
            for e in items:
                if not isinstance(e, dict):
                    continue
                t = any_ts(e.get("timestamp"))
                if not win.ok(t):
                    continue
                first = t if first is None or t < first else first
                last = t if last is None or t > last else last
                if e.get("type") == "gemini":
                    if e.get("model"):
                        acc["models"].add(e["model"])
                    if isinstance(e.get("toolCalls"), list):
                        tc += len(e["toolCalls"])
                    tk = e.get("tokens")
                    if isinstance(tk, dict) and isinstance(tk.get("total"), (int, float)):
                        tok += int(tk["total"])
        if first is not None:
            acc["buttons"] += tc
            acc["tokens"]["Gemini"] += tok
            acc["activity"]["Gemini CLI"] = {"first": first, "last": last, "actions": tc}
    return {}


# --------------------------------------------------------------------------- git

PRUNE_DIRS = {"Library", "node_modules", ".cache", "vendor", "vendors", "third_party", "third-party", ".Trash",
              ".venv", "venv", "site-packages", "bower_components", "Pods", ".npm", ".pnpm-store", ".cargo",
              ".rustup", ".gradle", ".m2", "AppData", "Applications", "Pictures", "Music", "Movies",
              ".docker", ".local", ".nvm", ".pyenv", ".rbenv", "go", ".Trash-1000", "snap", "__pycache__"}
MAX_DEPTH = 5
OUTLIER_LINES = 5000
LOCKFILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "cargo.lock", "gemfile.lock",
             "composer.lock", "uv.lock", "bun.lockb", "bun.lock", "go.sum", "pipfile.lock", "flake.lock",
             "npm-shrinkwrap.json", "podfile.lock", "package.resolved", "mix.lock", "pubspec.lock", "deno.lock"}
GEN_SEGMENTS = {"node_modules", "vendor", "vendors", "third_party", "third-party", "dist", "build", ".next", "out",
                "coverage", "__pycache__", ".venv", "venv", "site-packages", "bower_components", ".turbo", ".vercel",
                ".svelte-kit", ".nuxt", ".output", "target", ".parcel-cache", "generated", "__generated__", "Pods",
                ".yarn"}
GEN_SUFFIXES = (".min.js", ".min.css", ".map", ".pyc", ".lock", ".snap", ".pb.go", "_pb2.py", ".generated.ts",
                ".d.ts.map")
CODE_EXT = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".php", ".css", ".scss", ".sh", ".bash", ".zsh",
            ".swift", ".html", ".htm", ".go", ".rs", ".rb", ".java", ".kt", ".c", ".h", ".cpp", ".sql", ".vue",
            ".svelte", ".astro", ".yml", ".yaml", ".toml", ".ini", ".lua", ".r", ".ipynb", ".gs", ".liquid", ".twig",
            ".graphql", ".prisma", ".mdx", "dockerfile", "makefile", ".ps1", ".applescript", ".jsonc"}
COAUTH_RE = re.compile(r"^\s*co-authored-by:\s*(.+)$", re.I | re.M)
FIX_RE = re.compile(r"fix", re.I)
FINAL_RE = re.compile(r"\bfinal\b", re.I)
SEP_REC, SEP_F = "\x1e", "\x1f"
FMT = SEP_REC + SEP_F.join(["%H", "%ae", "%an", "%at", "%s", "%b"]) + SEP_F + "END"


def git(args, cwd=None, timeout=300):
    try:
        r = subprocess.run(["git"] + args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           stdin=subprocess.DEVNULL, timeout=timeout,
                           env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0"))
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def bot_kind(email, name):
    e, n = (email or "").lower(), (name or "").lower()
    if "anthropic" in e or "claude" in e or "claude" in n:
        return "claude"
    if "openai" in e or "codex" in e or "codex" in n or "chatgpt" in n:
        return "codex"
    if "copilot" in e or "copilot" in n:
        return "copilot"
    if "cursor" in e or "cursoragent" in n:
        return "cursor"
    if "gemini" in n or "google-labs-jules" in e or "jules" in n:
        return "gemini"
    if "[bot]" in n or "[bot]" in e or "github-actions" in e or e.startswith("action@") \
            or "dependabot" in e or "renovate" in e or re.search(r"\bbot\b", n):
        return "other_bot"
    if re.search(r"\bagent\b", n):
        return "other_agent"
    return None


def ext_of(path):
    base = path.rsplit("/", 1)[-1].lower()
    if base.startswith(".") and base.count(".") == 1:
        return base
    if "." not in base:
        return "(none)"
    return "." + base.rsplit(".", 1)[-1]


def excluded_path(path):
    p = path.lower()
    base = p.rsplit("/", 1)[-1]
    if base in LOCKFILES:
        return True
    if any(s in GEN_SEGMENTS for s in path.split("/")[:-1]):
        return True
    return base.endswith(GEN_SUFFIXES) or ".min." in base


def norm_rename(path):
    if "=>" not in path:
        return path
    m = re.match(r"^(.*)\{(.*) => (.*)\}(.*)$", path)
    if m:
        return (m.group(1) + m.group(3) + m.group(4)).replace("//", "/")
    return path.split(" => ", 1)[1]


def find_repos(roots, home):
    found = []
    seen_real = set()
    for top in roots:
        top = os.path.abspath(os.path.expanduser(top))
        if not os.path.isdir(top):
            continue
        base_depth = top.rstrip(os.sep).count(os.sep)
        for root, dirs, files in os.walk(top):
            rp = os.path.realpath(root)
            if rp in seen_real:
                dirs[:] = []
                continue
            seen_real.add(rp)
            depth = root.rstrip(os.sep).count(os.sep) - base_depth
            if ".git" in dirs or ".git" in files:
                found.append(root)
            dirs[:] = sorted(d for d in dirs if d not in PRUNE_DIRS and d != ".git")
            if depth >= MAX_DEPTH:
                dirs[:] = []
    return sorted(set(found))


def read_log(cd, since):
    out = git(["--git-dir", cd, "log", "--all", "--exclude=refs/stash", "--since=" + since, "-M", "--numstat",
               "--no-abbrev", "--date=unix", "--format=" + FMT])
    commits = []
    if not out:
        return commits
    for rec in out.split(SEP_REC)[1:]:
        head, _, tail = rec.partition(SEP_F + "END")
        f = head.split(SEP_F)
        if len(f) < 6:
            continue
        try:
            at = int(f[3])
        except ValueError:
            continue
        c = {"h": f[0], "ae": f[1].lower(), "an": f[2], "at": at, "s": f[4], "b": SEP_F.join(f[5:]), "num": []}
        for line in tail.splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3:
                a, d, p = parts
                try:
                    c["num"].append((None if a == "-" else int(a), None if d == "-" else int(d), norm_rename(p)))
                except ValueError:
                    pass
        commits.append(c)
    return commits


def git_stats(home, win, args, acc, notes):
    roots = args.git_root or [home]
    repos = find_repos(roots, home)
    if not repos:
        return {}
    notes["git_repos"] = len(repos)
    cdirs = {}
    for r in repos:
        cd = git(["rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=r, timeout=30)
        if not cd:
            continue
        cd = os.path.realpath(cd.strip())
        try:
            bt = getattr(os.stat(cd), "st_birthtime", None)
        except OSError:
            continue
        if bt is not None and bt >= win.end:   # cloned after the freeze
            continue
        cdirs.setdefault(cd, r)
    cd_list = sorted(cdirs, key=lambda k: cdirs[k])
    acc["git_worktrees"] = repos

    # group clones of one project by shared root commits
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for cd in cd_list:
        out = git(["--git-dir", cd, "rev-list", "--max-parents=0", "--all", "--exclude=refs/stash"], timeout=120) or ""
        find("C:" + cd)
        for h in set(out.split()):
            parent[find("R:" + h)] = find("C:" + cd)
    proj_of = {cd: find("C:" + cd) for cd in cd_list}

    since = dt.datetime.fromtimestamp(win.start - 31 * 86400, dt.timezone.utc).strftime("%Y-%m-%d")
    seen = set()
    commits = []
    for cd in cd_list:
        for c in read_log(cd, since):
            if not (win.start <= c["at"] < win.end) or c["h"] in seen:
                continue
            seen.add(c["h"])
            c["proj"] = proj_of[cd]
            commits.append(c)
    if not commits:
        return {}

    # identities: global git email/name + --git-email values, closed over name<->email pairs
    owner_emails, owner_names = set(), set()
    ge = (git(["config", "--global", "--get", "user.email"]) or "").strip().lower()
    gn = (git(["config", "--global", "--get", "user.name"]) or "").strip().lower()
    if args.home_given:
        ge = gn = ""   # a fake home has no global identity of its own
        hc = os.path.join(home, ".gitconfig")
        if os.path.isfile(hc):
            ge = (git(["config", "--file", hc, "--get", "user.email"]) or "").strip().lower()
            gn = (git(["config", "--file", hc, "--get", "user.name"]) or "").strip().lower()
    if ge:
        owner_emails.add(ge)
    if gn:
        owner_names.add(gn)
    for v in args.git_email or []:
        v = v.strip().lower()
        if v:
            (owner_emails if "@" in v else owner_names).add(v)
    names_by_email, emails_by_name = DD(set), DD(set)
    for c in commits:
        if bot_kind(c["ae"], c["an"]):
            continue
        names_by_email[c["ae"]].add(c["an"].strip().lower())
        emails_by_name[c["an"].strip().lower()].add(c["ae"])
    changed = True
    while changed:
        changed = False
        for e in list(owner_emails):
            for n in names_by_email.get(e, ()):
                if n not in owner_names:
                    owner_names.add(n)
                    changed = True
        for n in list(owner_names):
            for e in emails_by_name.get(n, ()):
                if e not in owner_emails:
                    owner_emails.add(e)
                    changed = True
    acc["owner_emails"], acc["owner_names"] = owner_emails, owner_names

    for c in commits:
        c["role"] = "owner" if (c["ae"] in owner_emails or c["an"].strip().lower() in owner_names) else (
            "bot" if bot_kind(c["ae"], c["an"]) else "other")
    # third-party projects: the user's identities and bots made under half of the year's commits
    per_proj = DD(C)
    for c in commits:
        per_proj[c["proj"]][c["role"]] += 1
    excluded = {p for p, cnt in per_proj.items() if cnt["owner"] + cnt["bot"] < 0.5 * sum(cnt.values())}
    kept = [c for c in commits if c["proj"] not in excluded and c["role"] in ("owner", "bot")]
    kept.sort(key=lambda c: (c["at"], c["h"]))
    if not kept:
        return {}

    res = {"commits": len(kept)}
    day = C(win.local(c["at"]).date() for c in kept)
    d0 = win.local(win.start).date()
    d1 = win.local(win.end - 1).date()
    res["days"] = [day.get(d0 + dt.timedelta(days=i), 0) for i in range((d1 - d0).days + 1)]
    ds = sorted(day)
    best = run = 1
    for a, b in zip(ds, ds[1:]):
        run = run + 1 if (b - a).days == 1 else 1
        best = max(best, run)
    res["streak"] = best
    bd, bn = sorted(day.items(), key=lambda kv: (-kv[1], kv[0]))[0]
    res["busiest"] = [bd.isoformat(), bn]
    claude_co = sum(1 for c in kept if any("claude" in v.lower() or "anthropic" in v.lower()
                                           for v in COAUTH_RE.findall(c["b"])))
    res["coShare"] = int(round(100.0 * claude_co / len(kept)))
    add = code = 0
    for c in kept:
        for a, d, p in c["num"]:
            if a is None or excluded_path(p) or a + d > OUTLIER_LINES:
                continue
            add += a
            e = ext_of(p)
            if e in CODE_EXT or p.rsplit("/", 1)[-1].lower() in CODE_EXT:
                code += a
    res["linesAdded"] = add
    res["codeLines"] = code
    res["fixCommits"] = sum(1 for c in kept if FIX_RE.search(c["s"]))
    res["final"] = sum(1 for c in kept if FINAL_RE.search(c["s"]))
    return res


# --------------------------------------------------------------------------- skills

SKILL_CACHE_SEGS = {"plugins", "marketplaces", "cache"}
SKILL_SKIP_SEGS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "site-packages"}
WT_SEGS = {"worktrees", ".worktrees"}


def skills(home, win, acc, notes):
    """Distinct skill folder names whose SKILL.md the user wrote: first added to git by one of the
    user's identities, or never committed. Plugin caches, worktree copies and vendored copies are skipped."""
    owner_e = acc.get("owner_emails") or set()
    owner_n = acc.get("owner_names") or set()
    files = set()
    for sub in (".claude", ".agents", ".codex"):
        r = os.path.join(home, sub)
        if not os.path.isdir(r):
            continue
        for dp, dn, fn in os.walk(r, followlinks=False):
            dn[:] = [d for d in dn if d not in SKILL_SKIP_SEGS]
            for f in fn:
                if f.lower() == "skill.md":
                    files.add(os.path.join(dp, f))
        sk = os.path.join(r, "skills")
        if os.path.isdir(sk):   # symlinked skill folders
            for e in sorted(os.listdir(sk)):
                p = os.path.join(sk, e)
                if os.path.islink(p) and os.path.isdir(p):
                    for f in os.listdir(p):
                        if f.lower() == "skill.md":
                            files.add(os.path.join(p, f))
    for repo in acc.get("git_worktrees") or []:
        out = git(["-C", repo, "ls-files", "-co", "--exclude-standard", "--", "*SKILL.md", "*skill.md"], timeout=60)
        for rel in (out or "").splitlines():
            if rel:
                files.add(os.path.join(repo, rel))
    by_real = {}
    for p in files:
        segs = set(s.lower() for s in os.path.relpath(p, home).split(os.sep))
        if segs & SKILL_SKIP_SEGS or segs & WT_SEGS:
            continue
        top = os.path.relpath(p, home).split(os.sep)[0]
        if top in (".claude", ".codex", ".agents") and segs & SKILL_CACHE_SEGS:
            continue
        try:
            rp = os.path.realpath(p)
        except OSError:
            continue
        by_real.setdefault(rp, p)
    if not by_real:
        return {}
    # first-add author per file, one git log per repository
    by_top = DD(list)
    for rp in by_real:
        top = git(["-C", os.path.dirname(rp), "rev-parse", "--show-toplevel"], timeout=30)
        by_top[os.path.realpath(top.strip()) if top else None].append(rp)
    mine = set()
    for top, lst in by_top.items():
        first_author = {}
        if top:
            out = git(["-C", top, "log", "--all", "--diff-filter=A", "--format=" + SEP_REC + "%ae" + SEP_F + "%an",
                       "--name-only", "--", "*SKILL.md", "*skill.md"], timeout=120) or ""
            for rec in out.split(SEP_REC)[1:]:
                lines = rec.split("\n")
                ae, _, an = lines[0].partition(SEP_F)
                for rel in lines[1:]:
                    if rel.strip():
                        first_author[os.path.realpath(os.path.join(top, rel.strip()))] = (ae.lower(), an.lower())
        for rp in lst:
            fa = first_author.get(rp)
            if fa is None or fa[0] in owner_e or fa[1] in owner_n:
                mine.add(os.path.basename(os.path.dirname(rp)).lower())
    return {"skills": len(mine)} if mine else {}


# --------------------------------------------------------------------------- main

def nice_step(x):
    if x <= 1:
        return 1
    e = 10 ** int(math.floor(math.log10(x)))
    for m in (1, 2, 5, 10):
        if m * e >= x:
            return m * e
    return 10 * e


def build(args):
    home = os.path.abspath(os.path.expanduser(args.home)) if args.home else os.path.expanduser("~")
    win = Win(args.year, args.until, args.tz)
    acc = {"bins": DD(set), "svc": C(), "tokens": C(), "models": set(), "prompt": C(), "wipes": C(),
           "activity": {}, "buttons": 0, "ill": 0, "clean": 0, "prompt_sources": 0, "wipes_sources": 0,
           "use_env": not args.home}
    out = {"year": win.year, "frozenAt": win.local(win.end).strftime("%Y-%m-%dT%H:%M")}
    if win.tzname:
        out["tz"] = win.tzname
    summary = []
    notes = C()

    def run(name, fn, *a):
        before = set(out)
        try:
            r = fn(*a) or {}
            out.update({k: v for k, v in r.items() if v is not None})
            got = sorted(set(out) - before)
            summary.append("%-14s %s" % (name, ", ".join(got) if got else "(only shared totals)" if r == {} else "-"))
        except Exception as e:  # never crash, never print a traceback
            summary.append("%-14s skipped (%s)" % (name, type(e).__name__))

    run("Claude Code", claude_code, home, win, acc, notes)
    run("Codex", codex, home, win, acc, notes)
    run("Claude desktop", claude_desktop, home, win, acc, notes)
    run("Cursor", cursor, home, win, acc, notes)
    run("Gemini", gemini, home, win, acc, notes)
    if not args.no_git:
        run("git", git_stats, home, win, args, acc, notes)
    run("skills", skills, home, win, acc, notes)

    # shared totals
    before = set(out)
    try:
        ms = {}
        for mid in acc["models"]:
            p = pretty_model(mid)
            if p:
                ms[p[0]] = p[1]
        if ms:
            out["models"] = [list(x) for x in sorted(ms.items(), key=model_sort_key)]
        if acc["buttons"]:
            out["buttons"] = acc["buttons"]
            out["perCube"] = nice_step(acc["buttons"] / 2500.0)
        if acc["svc"]:
            out["svc"] = [[k, v] for k, v in sorted(acc["svc"].items(), key=lambda kv: (-kv[1], kv[0]))[:9]]
        if acc["tokens"]:
            out["tokens"] = [[k, int(v)] for k, v in sorted(acc["tokens"].items(), key=lambda kv: -kv[1]) if v]
        if acc["wipes"] or acc["wipes_sources"]:
            out["wipes"] = sum(acc["wipes"].values())
            if acc["wipes"]:
                out["wipesOne"] = max(acc["wipes"].values())
        if acc["prompt_sources"]:
            for k in PROMPT_WORDS:
                out[k] = acc["prompt"][k]
        if "replies" in out or acc["ill"] or acc["clean"]:
            out["ill"] = acc["ill"]
            out["clean"] = acc["clean"]
        hd = out.get("helperDay")
        if hd:
            cand = [b for b in acc["bins"] if win.day(b * 300) == hd]
            if cand:
                b = max(cand, key=lambda x: (len(acc["bins"][x]), -x))
                out["peak"] = {"workers": len(acc["bins"][b]), "time": win.local(b * 300).strftime("%H:%M")}
        # leaver: barely used, gone for 90+ days; joiner: first used in the last quarter of the window
        act = acc["activity"]
        span = win.end - win.start
        leavers = [(v.get("opens") or 0, v["last"], k) for k, v in act.items()
                   if v.get("last") and v.get("opens") and win.end - v["last"] > 90 * 86400]
        if leavers:
            opens, last, name = min(leavers)
            out["leaver"] = {"name": name, "opens": opens, "last": win.day(last)}
        joiners = [(v.get("actions") or 0, k) for k, v in act.items()
                   if v.get("first") and v["first"] >= win.start + 0.75 * span and v.get("actions")]
        if joiners:
            n, name = max(joiners)
            v = act[name]
            out["joiner"] = {"name": name, "actions": n,
                             "hours": max(1, int(round((v["last"] - v["first"]) / 3600.0))),
                             "since": win.day(v["first"])}
    except Exception as e:
        summary.append("%-14s partly skipped (%s)" % ("totals", type(e).__name__))
    got = sorted(set(out) - before)
    summary.append("%-14s %s" % ("combined", ", ".join(got) if got else "-"))
    return out, summary


def main(argv=None):
    p = argparse.ArgumentParser(description="Collect yearly AI-tool totals into one JSON file (counts only).")
    p.add_argument("--year", type=int, help="calendar year (default: year of --until, or this year)")
    p.add_argument("--until", help="stop counting at this local time, e.g. 2026-12-14T19:00 (default: now)")
    p.add_argument("--tz", help="IANA time zone for days and hours, e.g. Europe/Berlin (default: this computer's)")
    p.add_argument("--out", default="wrapped-data.json", help="output JSON file")
    p.add_argument("--git-root", action="append", help="folder to search for git repos (repeatable; default: home)")
    p.add_argument("--git-email", action="append", help="extra git email or name that is you (repeatable)")
    p.add_argument("--no-git", action="store_true", help="skip git")
    p.add_argument("--home", help="read logs from this home folder instead of yours (for testing)")
    args = p.parse_args(argv)
    args.home_given = bool(args.home)
    if args.year and not args.until:
        now = dt.datetime.now()
        if args.year < now.year:
            args.until = "%d-01-01T00:00" % (args.year + 1)
    try:
        data, summary = build(args)
    except SystemExit:
        raise
    except Exception as e:
        sys.stderr.write("Could not collect (%s).\n" % type(e).__name__)
        return 1
    try:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
    except OSError as e:
        sys.stderr.write("Could not write the output file (%s).\n" % type(e).__name__)
        return 1
    sys.stderr.write("Fields found per source:\n")
    for line in summary:
        sys.stderr.write("  " + line + "\n")
    sys.stderr.write("Wrote %d fields. Read the file before you share it.\n" % len(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
