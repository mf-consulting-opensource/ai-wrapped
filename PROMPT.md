# Copy-paste prompt

Paste this into Claude Code (or Codex) on your own computer. It counts your year from local logs and builds your page. Nothing leaves your machine unless you publish it yourself.

```text
Make my "AI year wrapped" page with https://github.com/mf-consulting-opensource/ai-wrapped.

1. Clone the repo into a new folder and read README.md and SCHEMA.md.
2. Run: python3 collect.py --year <this year> --until <now, local time>
   Add --git-email for every email I commit with if it isn't my global git email.
3. Show me a table of every field in wrapped-data.json with its value. Flag anything
   that looks wrong (a zero, a huge outlier, a missing source) and explain it in one line.
4. Privacy check before building: wrapped-data.json must contain only counts, dates,
   public model names and public app names. No project, client, repo, file or person
   names, no emails, no prompt or reply text. Check the Codex helper `names` too: they
   should be famous scientists and thinkers. If anything else is in there, remove it
   and tell me.
5. Ask me which fields to drop or change. Missing or zero fields simply hide that screen.
6. Run: python3 build.py   (writes my-wrapped/index.html) and open it in my browser.
7. Only if I say so: publish my-wrapped/index.html as a Claude Artifact exactly as it is,
   and give me the link.

Rules: read logs read-only, never open auth or .env files, never print log text,
never commit or push wrapped-data.json or my-wrapped/.
```
