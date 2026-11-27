---
description: "Stage 2: make the site readable for AI. Checks robots.txt for AI crawlers, llms.txt, structured data, About page and firewall, spots fake AI crawlers in your log, drafts fixes and applies them only after you confirm."
argument-hint: "[--log path/to/access.log]"
allowed-tools: Bash(python3:*), Read, Glob, Grep, Write, Edit, AskUserQuestion
---

Tool: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aiv.py"` (AIV). If the variable is empty, find the script with
`find ~/.claude/plugins -path "*ai-visibility/scripts/aiv.py" | head -1`. Needs `.ai-visibility/config.json`
(run `/ai-visibility:articulate` or `AIV init` first).

1. Run `AIV align`. It reads the public site and writes drafts to `.ai-visibility/suggestions/`
   (`robots-ai.txt`, `llms.txt`, `organization.jsonld`). It never changes the site.
2. If $ARGUMENTS contains `--log <file>` (or the user has an access log), run `AIV crawlers --log <file>`. It checks
   each AI crawler request against the operator's official IP list or reverse DNS and counts fakes. Summarise:
   verified, fake, unverifiable, and which pages the real crawlers read.
3. Show a short table: check, light (green, yellow, red), what to do.
4. For every red or yellow check you can fix in this repository, find the file that produces it (robots route or
   file, llms.txt, the head or layout component with JSON-LD, the About page). Prepare the change and show the diff.
5. **Ask before writing.** Use AskUserQuestion with one option per fix plus "none". Apply only the fixes the user
   picked. Never edit site files without that answer. Never deploy.
6. Training crawlers (GPTBot, ClaudeBot, Google-Extended, CCBot and others) are the user's choice. Explain the
   trade-off in one sentence each way, do not pick for them.
7. Next step: `/ai-visibility:track`.
