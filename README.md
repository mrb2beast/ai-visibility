# ai-visibility

A Claude Code plugin that checks whether ChatGPT, Perplexity, Gemini and Claude name your brand, finds out why not,
and gives you the next steps. Five slash commands, plain Python, no dependencies, your own API keys, a hard cost cap.

![Demo: /ai-visibility:audit runs the four stages, shows the cost before it asks the LLMs, and ends with a report that has a traffic light per check](demo.gif)

## Why I built it

I asked four LLMs 24 questions that my own articles answer. In 96 answers my brand came up 0 times. The site was
cited once. I wanted to know why, fix what I could, and measure again a month later without paying for a dashboard.
This is the tool I wrote for that, cleaned up so it works on any site.

## Install

In a terminal:

```bash
claude plugin marketplace add mrb2beast/ai-visibility && claude plugin install ai-visibility@ai-visibility
```

Or inside Claude Code: `/plugin marketplace add mrb2beast/ai-visibility`, then `/plugin install ai-visibility@ai-visibility`.

Then open your site's repository in Claude Code and run `/ai-visibility:audit`.

## Commands

The inspiration is the [AI Visibility Framework by Flow Agency](https://www.flow-agency.com/blog/ai-visibility-framework/).
Articulate, Align and Activate are three of its four stages. Their fourth, Author (original research, talks, podcasts), is
work a tool cannot do for you, so it is not a command here. Prompt tracking sits in their appendix and is its own command
here. The checks, scripts and wording are my own.

| Command | What it does |
|---|---|
| `/ai-visibility:articulate` | Reads your project and writes your positioning in 7 fields, a boilerplate in 25, 50 and 100 words, and a topic map. Missing proof stays a TODO, nothing is made up. |
| `/ai-visibility:align` | Checks robots.txt for 15 AI crawlers, llms.txt, Organization or Person schema, sameAs, the About page, noindex and whether your firewall blocks AI crawlers. Drafts the fixes and only edits your site after you pick them. |
| `/ai-visibility:track` | Asks several LLMs your prompts with web search on, counts mentions, positions and cited sources, per LLM. Shows the cost first and asks. |
| `/ai-visibility:activate` | Clusters the domains the LLMs cite, ranks them, and writes outreach drafts. Never sends anything. |
| `/ai-visibility:audit` | All of the above once, as a Markdown and HTML report with a traffic light per check. |

## What it adds to the framework

1. **Fake AI crawler detection.** Anyone can call themselves GPTBot. `align --log access.log` checks every request
   against the official IP lists of OpenAI, Anthropic, Perplexity, Google, Microsoft and Apple, with reverse DNS as a fallback,
   and counts fakes. Fakes usually go for `/.env` and admin paths. Logs with anonymised IPs are reported as
   unverifiable instead of guessed.
2. **Prompt set built for you.** `aiv.py prompts` reads your sitemap and an optional Search Console queries export
   and writes a prompt set: short search-style prompts and long chat questions, tracked separately, each mapped to the
   page that should be cited. New prompts are appended, old ids never change, so month-over-month numbers hold.
3. **From citation gap to outreach draft.** For every page an LLM cites while you are missing, it picks your best
   matching page and writes a short draft to that page's author. Drafts are files. The tool has no way to send.
4. **Monthly comparison.** Mentions won and lost per LLM since the last run, as a table and as an image you can share.

![Example comparison image for the made-up brand Brambleworth: mentions per LLM before and now, with won and lost counts](examples/brambleworth/compare.svg)

## Two ways to pay for the LLM calls

| Way | Keys | Rough cost per question |
|---|---|---|
| Your own API keys (default) | `OPENAI_API_KEY`, `PERPLEXITY_API_KEY`, `GEMINI_API_KEY`, optional `ANTHROPIC_API_KEY` | 0.01 to 0.04 USD per LLM |
| DataForSEO (optional, `"provider": "dataforseo"`) | `DATAFORSEO_LOGIN`, `DATAFORSEO_PASSWORD` | 0.004 to 0.027 USD, and it reaches the ChatGPT and Gemini web apps |

24 prompts on three LLMs with your own keys come to roughly 1 to 1.50 USD per month. You can mix both ways per LLM
with `"providers": {"openai": "dataforseo"}`.

**Cost cap.** `budget.max_usd_per_run` and `budget.max_usd_per_month` in `.ai-visibility/config.json` (defaults 2 and
5 USD). The tool estimates before the first request, refuses to start if the estimate would cross a cap, and checks
again before every single request. Every paid call goes into `.ai-visibility/costs.jsonl`. Where the API reports its
own cost (Perplexity, DataForSEO) that number is used, otherwise the cost is computed from token usage and the
prices in `engines.py`, which you can override in the config.

**Keys.** Environment variables or `.ai-visibility/.env`. The tool creates `.ai-visibility/.gitignore` so `.env` and
raw answers never get committed. Keys are never printed or logged.

## What it writes, and what it never does

- Everything goes into `.ai-visibility/` in your project: config, prompts, runs, reports, suggestions, drafts.
- It reads your public site. It does not change your site. `/ai-visibility:align` shows each fix as a diff and asks
  which ones to apply.
- It does not send email, DMs, forms or comments.
- It does not add hidden links anywhere. The report ends with one visible credit line, which you can turn off with
  `"report": {"credit_line": false}`.

## Example report

Made-up brand, made-up answers: [examples/brambleworth/audit-report.md](examples/brambleworth/audit-report.md).
Also in the folder: the [outreach drafts](examples/brambleworth/outreach-drafts.md), the
[priorities](examples/brambleworth/priorities.md) and the [crawler check](examples/brambleworth/crawlers.md).
Rebuild it with `python3 examples/make_example.py`.

An excerpt:

> **12 green, 6 yellow, 1 red, 0 not checked.**

| Light | Check | Result |
|---|---|---|
| GREEN | AI search crawlers can read the site | All 9 search and user-fetch crawlers are allowed. |
| YELLOW | Training crawlers have an explicit rule | No own rule for: ClaudeBot, Google-Extended, Applebot-Extended, CCBot, meta-externalagent |
| RED | About page exists | About page answered HTTP 404. |
| YELLOW | Share of fake AI crawlers | 1 of 5 requests (20 %) fail the IP check. |
| GREEN | Trend since 2026-10-04 | 8 mentions won, 2 lost. |

## Badge (optional)

If you want to show the check on your site or README, the report prints this snippet. It is off with
`"report": {"badge_snippet": false}`.

```html
<a href="https://mrb2beast.com/tools/ai-visibility" rel="nofollow"><img src="https://img.shields.io/badge/AI%20visibility-checked-7A45F0" alt="AI visibility checked"></a>
```

## Without Claude Code

The scripts run on their own with Python 3.9 or newer:

```bash
python3 scripts/aiv.py init --brand "Your Brand" --site https://yourbrand.com
python3 scripts/aiv.py prompts --gsc Queries.csv --max 24
python3 scripts/aiv.py estimate
python3 scripts/aiv.py track --yes
python3 scripts/aiv.py activate
python3 scripts/aiv.py audit --log access.log
python3 scripts/aiv.py compare
```

## Limits

- LLM answers change from run to run. One run is a sample, the trend over months is the signal.
- OpenAI, Gemini and Anthropic answers over the API are not the same as the consumer apps. DataForSEO gets closer for
  ChatGPT and Gemini.
- Meta, Common Crawl and some smaller operators publish no IP lists, so their crawlers show up as unverifiable unless reverse DNS settles it.
- Google says Search does not use llms.txt. The check treats it as a cheap bonus, not a fix.

## Tests

```bash
python3 -m unittest discover tests
```

## Docs and changelog

[mrb2beast.com/tools/ai-visibility](https://mrb2beast.com/tools/ai-visibility) and [CHANGELOG.md](CHANGELOG.md).

## License

MIT. See [LICENSE](LICENSE).

---

Follow [@mrb2beast](https://github.com/mrb2beast) for one new Claude Code tool every month.
Newsletter, twice a week, free: [mrb2beast.com/newsletter](https://mrb2beast.com/newsletter)
