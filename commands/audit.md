---
description: "Everything once: all four stages in one report with a traffic light for each measure (Markdown and HTML)."
argument-hint: "[--log path/to/access.log]"
allowed-tools: Bash(python3:*), Read, Write, Edit, Glob, Grep, WebFetch, AskUserQuestion
---

Tool: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aiv.py"` (AIV). If the variable is empty, find the script with
`find ~/.claude/plugins -path "*ai-visibility/scripts/aiv.py" | head -1`.

1. If there is no `.ai-visibility/config.json`, start with steps 1 to 5 of `/ai-visibility:articulate`.
2. Run `AIV align`. If the user gave an access log ($ARGUMENTS `--log <file>`), pass it to the audit call below.
3. If no tracking run exists, offer one: run `AIV estimate`, show the cost, ask with AskUserQuestion. Only on yes run
   `AIV track --yes`, then `AIV activate`. On no, the audit marks Track as not checked.
4. Run `AIV audit [--log <file>]`. It writes `.ai-visibility/reports/audit-<date>.md` and `.html`.
5. Show the summary line (green, yellow, red, not checked) and the three most important red items with the next
   step for each. Point to the report files.
6. Do not change site files during the audit. Fixes go through `/ai-visibility:align`, with the user's confirmation.
