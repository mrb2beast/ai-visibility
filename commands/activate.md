---
description: "Stage 4: get into the sources the LLMs cite. Clusters cited domains, ranks them, and turns each citation gap into an outreach draft with your best matching page. Never sends anything."
argument-hint: "[--top 10]"
allowed-tools: Bash(python3:*), Read, Write, Edit, WebFetch, AskUserQuestion
---

Tool: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aiv.py"` (AIV). If the variable is empty, find the script with
`find ~/.claude/plugins -path "*ai-visibility/scripts/aiv.py" | head -1`. Needs at least one run of
`/ai-visibility:track`.

1. Run `AIV activate --top 10`. It writes `.ai-visibility/outreach/priorities-<run>.md` (clusters and ranking) and
   `.ai-visibility/outreach/drafts-<run>.md` (drafts).
2. Show the clusters: where the answers come from, which clusters can be influenced (lists, guides, media, review
   sites, communities) and which cannot (official docs, research, competitors' own pages).
3. For the top drafts: open the cited page with WebFetch, find the author or editor if the page names one, and make
   the draft refer to something specific on that page. Fill the `[one sentence ...]` placeholder from
   `.ai-visibility/boilerplate.md`. Keep facts to what `positioning.md` proves.
4. Forums and social threads get no email draft: suggest a genuinely helpful answer the user posts themselves.
5. **Nothing is sent.** Do not send email, DMs, forms or comments, and do not open mail clients. The user decides
   and sends.
6. Next step: work through the drafts, then `/ai-visibility:track` again next month.
