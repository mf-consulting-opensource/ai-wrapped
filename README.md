# AI year wrapped: I accidentally became a manager of robots

A swipeable, funny "annual staff review" of your year with AI coding agents, built from the logs already on your computer. Sixteen bright screens: the models you managed, the day you hired the most helpers, how fast they quit, the 3D pile of every tool call, the apps they called, the incident report, “can you” versus “I’ll”, the token receipt, your commit skyline and more.

**Example:** [my 2026 wrapped](https://claude.ai/artifact/Mh6SYtcHNcJ2k98wmfyGJG) · a synthetic one is in [`example/index.html`](example/index.html) (download and open it).

## Make yours

The easy way: open Claude Code or Codex and paste the prompt in [`PROMPT.md`](PROMPT.md).

By hand (Python 3.9+, nothing to install):

```bash
git clone https://github.com/mf-consulting-opensource/ai-wrapped && cd ai-wrapped
python3 collect.py --year 2026            # reads your logs, writes wrapped-data.json (totals only)
python3 build.py                          # writes my-wrapped/index.html
open my-wrapped/index.html                # or double-click it
```

Useful options for `collect.py`: `--until 2026-12-14T19:00` (stop counting at a moment), `--tz Europe/Berlin`, `--git-email you@work.com` (repeatable, for every identity you commit with), `--git-root ~/code` (where your repos live). Run `python3 collect.py --help` for all of them.

Try it without your data: `python3 build.py --data sample/sample-data.json --out demo/index.html`.

## What it reads

Everything is optional; a screen disappears when its numbers are missing or zero.

| Source | Where | Screens |
|---|---|---|
| Claude Code | `~/.claude/projects/**/*.jsonl`, `~/.claude/history.jsonl` | helpers, turnover, one prompt, buttons, apps, apologies, words, tokens |
| Codex | `~/.codex/*.sqlite` (opened read-only) | helper names, naps, memory wipes, buttons, apps, words, tokens |
| Gemini CLI, Claude desktop, Cursor | their local app data | models, leavers and joiners |
| git | repos under your home folder, your identities plus AI bot identities | commits, streak, skyline, lines, “fix” and “final” |

Claude Code keeps detailed transcripts for about a month by default, so some screens only cover recent weeks. The page says “In five weeks…” where that matters.

## Privacy

- `collect.py` only writes `wrapped-data.json`: counts, dates, public model names and public app names. Field list: [`SCHEMA.md`](SCHEMA.md).
- It never prints or saves prompt or reply text, file paths, project names or emails, and never opens auth or `.env` files.
- The built page is one HTML file with everything inlined. It makes no network requests.
- Read `wrapped-data.json` before you share anything. `.gitignore` keeps your data and page out of git.

## Share it as a Claude Artifact

1. Open `my-wrapped/index.html` and check every number.
2. In Claude Code: “Publish my-wrapped/index.html as an Artifact, exactly as it is.” Or attach the file in a claude.ai chat and ask for the same.
3. Open the Artifact, check it, then share the link.

## Files

| File | What it is |
|---|---|
| `collect.py` | Reads local logs, writes totals |
| `build.py` | Puts totals into `template.html`, writes one self-contained page |
| `template.html` | The page: plain HTML, CSS and JS |
| `vendor/three.min.js` | three.js r149 (MIT), inlined for the 3D scenes |
| `vendor/scenes.js` | The 3D robot crowd, cube pile and commit skyline |
| `sample/` | Synthetic data for trying it out |
| `test_collect.py` | Tests on fake logs with planted secrets |

## Honest numbers

These are activity counts, not productivity. More tool calls doesn't mean better work. Prompt counts include pasted text and messages relayed by other tools. Word counts are case-insensitive substring matches.

MIT licence.
