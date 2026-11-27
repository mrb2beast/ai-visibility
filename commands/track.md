---
description: "Stage 3: measure whether ChatGPT, Perplexity, Gemini and Claude name you. Builds the prompt set from your sitemap and Search Console, shows the cost first, then asks."
argument-hint: "[--gsc queries.csv] [--engines openai,perplexity,gemini]"
allowed-tools: Bash(python3:*), Read, Write, Edit, AskUserQuestion
---

Tool: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aiv.py"` (AIV). If the variable is empty, find the script with
`find ~/.claude/plugins -path "*ai-visibility/scripts/aiv.py" | head -1`.

1. Keys: the engines in `config.json` need `OPENAI_API_KEY`, `PERPLEXITY_API_KEY`, `GEMINI_API_KEY` (or
   `ANTHROPIC_API_KEY`), or DataForSEO with `"provider": "dataforseo"`. Keys belong in `.ai-visibility/.env`, which
   is git-ignored. Never print a key, never write one anywhere else, never commit `.env`.
2. If `.ai-visibility/prompts.json` is missing or the user asks for new prompts, run
   `AIV prompts [--gsc <Search Console queries export>] --max 24 --audience "<who the buyer is>"`. It reads the
   sitemap, splits short search-style prompts from long chat questions and maps each one to the page that should be
   cited. Show the list and let the user remove or edit prompts before the first run. Never renumber existing ids.
3. Run `AIV estimate`. Show queries per engine, the estimated USD, what was already spent this month and the caps
   from `config.json` (`budget.max_usd_per_run`, `budget.max_usd_per_month`).
4. **Ask before spending.** AskUserQuestion: run for about X USD, or cancel. Only on yes run `AIV track --yes`. The
   tool stops by itself before a cap would be crossed.
5. Summarise: answers, how often the brand is named, how often the site is cited, per engine, and which brands are
   named instead. If an earlier run exists, run `AIV compare` and show won and lost mentions per LLM. The shareable
   image is `.ai-visibility/reports/compare-<before>-<after>.svg`.
6. Next step: `/ai-visibility:activate`.
