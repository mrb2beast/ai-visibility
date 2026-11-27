---
description: "Stage 1: write down who you are. Positioning in 7 fields, boilerplate in 25, 50 and 100 words, topic map from your project files."
argument-hint: "[brand name] [site url]"
allowed-tools: Bash(python3:*), Read, Glob, Grep, Write, Edit, WebFetch, AskUserQuestion
---

You help the user state clearly what their brand is, so that LLMs can repeat it. All output goes into
`.ai-visibility/` in the current project. Do not edit any other file.

Tool: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aiv.py"` (called AIV below). If `${CLAUDE_PLUGIN_ROOT}` is empty, find
the script with `find ~/.claude/plugins -path "*ai-visibility/scripts/aiv.py" | head -1`.

1. If `.ai-visibility/config.json` is missing, run `AIV init --brand "<brand>" --site "<url>"` with the values from
   $ARGUMENTS, or ask the user for brand name and site URL.
2. Run `AIV scan`. Read the files it lists under `read_first` (README, landing and about pages, pricing, package
   descriptions). Also read the live home and About page with WebFetch if a site URL is set.
3. Write `.ai-visibility/positioning.md` from `${CLAUDE_PLUGIN_ROOT}/templates/positioning.md`. Seven fields, one
   or two sentences each, in the words customers use. Rules:
   - Only facts you found in the files or the user told you. A claim without a source goes into the file as
     `TODO: source?`, never as an invented number.
   - Proof needs a date: "since 2024", "on 2026-03-01", "in Q2 2025".
   - The Category field uses the words a buyer would type, not internal jargon.
4. Write `.ai-visibility/boilerplate.md` from the template: the same core sentence in 25, 50 and 100 words. Count the
   words. The 25-word version starts with the brand name and the category.
5. Write `.ai-visibility/topic-map.md`: 3 to 6 topic clusters the brand should own. For each: the cluster name, 3 to 8
   questions buyers ask, and the existing page that answers it (or "missing"). Use `frequent_heading_words` from
   the scan and, if present, `.ai-visibility/pages.json` (created by `AIV prompts`).
6. Show the user the 25-word boilerplate and the open TODOs. Ask with AskUserQuestion whether to adjust anything.
   Then name the next step: `/ai-visibility:align`.
