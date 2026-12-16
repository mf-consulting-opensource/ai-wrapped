# wrapped-data.json

One JSON object of totals. No names of projects, clients, files or people; no prompt or reply text. Every field is optional: the page drops a screen when its fields are missing, `null` or `0`.

| Field | Type | Meaning |
|---|---|---|
| `year` | int | Calendar year counted |
| `frozenAt` | string | ISO local time the count stopped, e.g. `2026-12-14T19:00` |
| `tz` | string | IANA time zone used for days and hours |
| `models` | `[[name, co]]` | Distinct AI models used. `co` is `a` (Anthropic), `o` (OpenAI) or `g` (Google). Pretty names, e.g. `Opus 4.5`, `GPT-5.5` |
| `helperDay` | string | ISO date with the most Claude Code subagents started |
| `helpers` | int | Subagents started that day (with at least one reply) |
| `hiresByHour` | int[24] | Those helpers by local start hour |
| `peak` | `{workers, time}` | Most sessions+helpers with a logged step in one 5‑minute window that day, and its start `HH:MM` |
| `medianSeconds` | int | Median first-to-last-reply seconds of that day's helpers |
| `longestSeconds` | int | Longest such span |
| `tenure` | int[4] | Helpers lasting <1 min, 1–5, 5–10, ≥10 min |
| `names` | `[[name, n]]` | Top 9 Codex subagent nicknames and how often used |
| `nameCount` | int | Distinct Codex subagent nicknames |
| `codexHelpers` | int | Codex subagent threads |
| `bigGo` | int | Most tool calls (helpers included) following one human prompt |
| `buttons` | int | All tool calls, all tools, in the year |
| `perCube` | int | Tool calls per cube in the 3D pile (pick so cubes ≤ 2,500) |
| `cd` | int | Shell commands that start with `cd` |
| `svc` | `[[name, n]]` | Up to 9 outside apps by tool calls (MCP server / connector / CLI), biggest first |
| `naps` | int | Codex sleep/wait steps |
| `napHours` | number | Their total hours |
| `wipes` | int | Context compactions (Claude Code + Codex) |
| `wipesOne` | int | Most compactions in one session |
| `retries` | int | Failed shell command re-run identically straight after |
| `notFound` | int | Shell exits with code 127 |
| `longestShiftH` | number | Longest single agent turn, hours, one decimal |
| `apologies` | int | Claude Code reply text blocks containing “sorry” / “I apologize” |
| `replies` | int | Claude Code reply text blocks counted |
| `canYou`, `alright`, `awesome`, `thanks`, `still`, `actually`, `again` | int | Own prompts (Claude Code history + Codex user messages) containing the word |
| `ill`, `clean` | int | Occurrences of “I'll” and “clean(ly)” in Claude Code + Codex reply text |
| `fixCommits` | int | Commit subjects containing “fix” |
| `final` | int | Commit messages containing “final” |
| `rereads` | int | Same file read again in the same session |
| `tokens` | `[[tool, n]]` | All tokens per tool (input, cache, output) |
| `cacheRead` | int | Of which cache reads |
| `outTokens` | int | Claude Code output tokens |
| `outDays` | int | Days covered by those output tokens |
| `commits` | int | Commits in the year by the user's git identities and AI bot identities, deduped by hash |
| `days` | int[] | Commits per day from 1 January to the freeze date |
| `streak` | int | Longest run of consecutive days with a commit |
| `busiest` | `[isoDate, n]` | Day with most commits |
| `coShare` | int | Percent of those commits with a Co-Authored-By line naming Claude |
| `linesAdded` | int | Lines added in those commits |
| `codeLines` | int | Of which in code files |
| `skills` | int | Agent skills (`SKILL.md`) the user wrote, deduped |
| `artifacts` | int | Claude Artifacts published (distinct URLs) |
| `leaver` | `{name, opens, last}` | An AI tool barely used this year: launches and last-seen ISO date |
| `joiner` | `{name, actions, hours, since}` | A tool first used late in the year: actions in its first `hours` hours, first-use ISO date |
| `makeYourOwn` | string | Optional link shown on the last screen |
