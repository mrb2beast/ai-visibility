# AI crawlers on brambleworth.example

5 requests claim to come from an AI crawler. Verified: 3, fake: 1 (20 %), unverifiable: 1.

| Operator | Bot | Purpose | Requests | IPs | Verified | Fake | Unverifiable | Probes | Check |
|---|---|---|---|---|---|---|---|---|---|
| OpenAI | OAI-SearchBot | search index | 2 | 1 | 2 | 0 | 0 | 0 | official list |
| OpenAI | GPTBot | training | 1 | 1 | 0 | 1 | 0 | 1 | official list |
| Google | Googlebot | search and AI Overviews | 1 | 1 | 1 | 0 | 0 | 0 | official list |
| Anthropic | ClaudeBot | training | 1 | 1 | 0 | 0 | 1 | 0 | none published |

Probes = requests for .env files, keys or admin paths. Real crawlers rarely do this.

## Most read pages (verified or unverifiable, status 200)

- **OAI-SearchBot:** `/notes` (1), `/pricing` (1)
- **Googlebot:** `/robots.txt` (1)
- **ClaudeBot:** `/notes` (1)

## robots.txt and llms.txt

| File | Fetches | By bot |
|---|---|---|
| `/robots.txt` | 1 | Googlebot: 1 |
| `/llms.txt` | 0 | none |
