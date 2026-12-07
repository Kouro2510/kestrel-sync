# kestrel-sync

Scrapes the OptiSigns help center, converts every article to Markdown, and keeps a
**Gemini File Search store** in sync for the **OptiBot** support assistant. Runs as a daily job.
(An OpenAI Vector Store backend is included too: set `PROVIDER=openai`.)

## Setup
```bash
cp .env.sample .env          # put your GEMINI_API_KEY in it
pip install -r requirements-dev.txt
```

## Run locally
```bash
python main.py                                   # scrape -> out/articles/*.md -> sync delta
python ask.py "How do I add a YouTube video?"    # query the store with the OptiBot prompt
pytest -q                                        # unit tests
```
Docker (runs one sync and exits 0):
```bash
docker build -t kb-sync .
docker run --rm -e API_KEY=... kb-sync main.py
```

## How it works
1. **Scrape**: reads all published articles through the public Zendesk Help Center API
   (`/api/v2/help_center/en-us/articles.json`). The API returns only the article body, so
   there is no site nav or ads to strip. A cleaner still removes scripts/nav/vote widgets as a safeguard.
2. **Clean → Markdown**: BeautifulSoup + markdownify. Headings, lists, tables and code blocks are kept;
   TIP/NOTE callouts become blockquotes; links to other scraped articles become relative `./<slug>.md` links,
   other links/images become absolute, embedded videos become links. Each file starts with `# Title` and an
   `Article URL:` line, which is what lets the assistant cite its source; the line is repeated under every H2 so
   chunks from the middle of a long article can be cited too.
3. **Upload**: `uploadToFileSearchStore` via the `google-genai` SDK, with `article_id` and `content_hash`
   stored as custom metadata on each document.
4. **Delta**: each run re-scrapes, hashes every Markdown file and compares the hash with the metadata in the store:
   new → add, changed → upload new then delete old, unchanged → skip, gone from the help center → delete.
   The store *is* the state, so the container needs no volume or database.
   Logs report `added / updated / skipped / removed` plus files and chunks embedded.

**Chunking strategy**: one document per article, Gemini white-space chunking with **400-word chunks and 80-word
(20%) overlap** (Gemini's maximum is 512). Help articles are short, step-by-step pages; ~400 words holds about one
H2 section, so a typical answer ("how do I…") is retrieved as one coherent chunk instead of fragments.
The overlap keeps numbered steps that cross a boundary together. Gemini does not return chunk counts,
so the job counts words and applies the same sliding-window rule to log them.

## Daily job
`.github/workflows/daily-sync.yml` builds the Docker image and runs it every day at 02:00 UTC
(the API key is stored as a repository secret). Every run uploads `last_run.json` plus the Markdown files as an artefact.

- Job logs: https://github.com/Kouro2510/kestrel-sync/actions/workflows/daily-sync.yml
- Last run: `added=0 updated=0 skipped=398 removed=0 failed=0` (store: 398 files / ~1185 chunks, see artefact `last-run`)

## Assistant screenshot
OptiBot (`gemini-2.5-flash` + File Search on the `optibot-kb` store, system prompt verbatim, run via `ask.py`)
answering *"How do I add a YouTube video?"* with a cited Article URL:

![OptiBot answer](docs/screenshot.png)
