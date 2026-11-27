# Changelog

## 0.1.1 (2026-11-27)

- Crawler check: Anthropic's official IP list (ClaudeBot, Claude-SearchBot, Claude-User) is now used.
- README: the relation to the Flow Agency framework is stated exactly (their fourth stage is Author, tracking is in their appendix).

## 0.1.0 (2026-11-27)

First release.

- Five commands: `/ai-visibility:articulate`, `align`, `track`, `activate`, `audit`.
- Engines over your own keys (OpenAI, Perplexity, Gemini, Anthropic) or DataForSEO, mixable per engine.
- Cost cap per run and per month, checked before every request, ledger in `costs.jsonl`.
- Fake AI crawler detection with official IP lists and reverse DNS.
- Prompt set from sitemap and Search Console export, short and long prompts tracked apart.
- Outreach drafts from citation gaps, matched to your own pages. Never sent.
- Month-over-month comparison as table and SVG.
- Audit report in Markdown and HTML with a traffic light per check.
