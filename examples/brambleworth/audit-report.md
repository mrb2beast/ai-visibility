# AI visibility audit: Brambleworth

Site: https://brambleworth.example  
Date: 2026-11-04

**12 green, 6 yellow, 1 red, 0 not checked.**

In 18 answers from 3 LLMs, Brambleworth is named 9 times and its site is cited 3 times. Cost of the run: 0.29 USD.

## 1. Articulate: say clearly who you are

| Light | Check | Result | Next step |
|---|---|---|---|
| GREEN | Positioning written down (7 fields) | 7 fields, 0 open. |  |
| GREEN | Boilerplate in three lengths | 3 of 3 lengths. |  |
| YELLOW | Topic map | No topic-map.md. | Run /ai-visibility:articulate |

## 2. Align: make the site readable for AI

| Light | Check | Result | Next step |
|---|---|---|---|
| GREEN | AI search crawlers can read the site | All 9 search and user-fetch crawlers are allowed. |  |
| YELLOW | Training crawlers have an explicit rule | No own rule for: ClaudeBot, Google-Extended, Applebot-Extended, CCBot, meta-externalagent | Decide per bot (allow or disallow) and write it down, so the choice is deliberate. |
| YELLOW | robots.txt points to the sitemap | No Sitemap line. | Add: Sitemap: https://<your-domain>/sitemap.xml |
| YELLOW | llms.txt exists | No /llms.txt. | Optional, but cheap: a markdown map of your best pages. Draft: suggestions/llms.txt. Google says its search does not use it, so treat it as a bonus, not a fix. |
| GREEN | Home page names the entity in structured data | Organization found |  |
| YELLOW | Entity links to its other profiles (sameAs) | 1 sameAs links. | List your profiles (LinkedIn, X, GitHub, YouTube, Crunchbase, Wikidata). |
| GREEN | Home page is indexable | No noindex. |  |
| GREEN | Firewall lets AI crawlers through | Same answer for browser and crawler. |  |
| RED | About page exists | About page answered HTTP 404. | Write an About page: who, what, for whom, proof with dates, links to profiles. |
| GREEN | Sitemap reachable | HTTP 200 |  |

## Crawlers: who really reads the site

| Light | Check | Result | Next step |
|---|---|---|---|
| YELLOW | Share of fake AI crawlers | 1 of 5 requests (20 %) fail the IP check. | Block by IP check at the edge, not by user agent. |
| GREEN | Verified AI search crawlers seen | Googlebot, OAI-SearchBot |  |

## 3. Track: are you in the answers

| Light | Check | Result | Next step |
|---|---|---|---|
| GREEN | Brand named in AI answers | 9 of 18 answers (50 %). |  |
| GREEN | Own site cited as a source | 3 of 18 answers cite your domain; retrieved but not cited: 0. |  |
| GREEN | Trend since 2026-10-04 | 8 mentions won, 2 lost. |  |

## 4. Activate: get into the sources

| Light | Check | Result | Next step |
|---|---|---|---|
| GREEN | Citation gaps turned into drafts | 5 cited pages without you, 5 drafts written (not sent). |  |

## Answers per LLM

| LLM | Answers | Named | Avg. position | Site cited | Avg. sources |
|---|---|---|---|---|---|
| ChatGPT (OpenAI API, web search) | 6 | 4 | 3.0 | 1 | 3.2 |
| Perplexity Sonar (API, web search) | 6 | 2 | 3.0 | 1 | 3.2 |
| Gemini (API, Google Search grounding) | 6 | 3 | 3.0 | 1 | 3.2 |

Most named brands: Papertrail (18), Inkwell (18), Brambleworth (9)

## Mentions 2026-10-04 vs 2026-11-04

Compared 18 answers that exist in both runs (same prompt, same LLM).

| LLM | Mentions before | Mentions now | Won | Lost | Own site cited before | now |
|---|---|---|---|---|---|---|
| ChatGPT | 2 | 4 | 3 | 1 | 0 | 1 |
| Perplexity | 0 | 2 | 2 | 0 | 0 | 1 |
| Gemini | 1 | 3 | 3 | 1 | 0 | 1 |

- **ChatGPT:** won P-001, P-002, P-005; lost P-006
- **Perplexity:** won P-001, P-004; lost none
- **Gemini:** won P-003, P-004, P-005; lost P-002

---

Generated with [ai-visibility](https://github.com/mrb2beast/ai-visibility) by [MrB2Beast](https://mrb2beast.com/tools/ai-visibility).

Want to show it? Optional badge for your README or site, remove it any time (turn this hint off with `report.badge_snippet: false`):

```html
<a href="https://mrb2beast.com/tools/ai-visibility" rel="nofollow"><img src="https://img.shields.io/badge/AI%20visibility-checked-7A45F0" alt="AI visibility checked"></a>
```
