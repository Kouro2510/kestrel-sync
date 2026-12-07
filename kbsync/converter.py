"""Turn Zendesk article HTML into clean, self-describing Markdown documents."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from markdownify import markdownify

from .scraper import Article

ARTICLE_PATH = re.compile(r"/hc/[\w-]+/articles/(\d+)")
# Page chrome that should never reach the knowledge base. The API body is
# usually free of it, but this keeps the converter safe for full-page HTML too.
NOISE_TAGS = ["script", "style", "noscript", "nav", "header", "footer", "form", "button", "svg"]
NOISE_SELECTORS = [
    '[role="navigation"]',
    ".breadcrumbs",
    ".article-votes",
    ".article-relatives",
    ".article-subscribe",
    ".share",
]


@dataclass(frozen=True)
class Doc:
    article_id: str
    title: str
    url: str
    updated_at: str
    slug: str
    markdown: str
    content_hash: str

    @property
    def filename(self) -> str:
        return f"{self.slug}.md"


def slugify(title: str, article_id: str) -> str:
    """URL-safe slug; the article id suffix keeps it unique and stable."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80].rstrip("-")
    return f"{slug}-{article_id}" if slug else str(article_id)


def _absolute(url: str, base_url: str) -> str:
    url = url.strip()
    if url.startswith("//"):
        return "https:" + url
    return urljoin(base_url + "/", url)


def html_to_markdown(html: str, *, base_url: str, slug_by_id: dict[str, str] | None = None) -> str:
    slug_by_id = slug_by_id or {}
    soup = BeautifulSoup(html or "", "html.parser")

    for tag in soup(NOISE_TAGS):
        tag.decompose()
    for selector in NOISE_SELECTORS:
        for el in soup.select(selector):
            el.decompose()

    # Embedded players (mostly YouTube) become plain links so they are not lost.
    for iframe in soup.find_all("iframe"):
        src = iframe.get("src")
        if not src:
            iframe.decompose()
            continue
        url = _absolute(src, base_url)
        para = soup.new_tag("p")
        link = soup.new_tag("a", href=url)
        link.string = f"Embedded content: {url}"
        para.append(link)
        iframe.replace_with(para)

    # Links to other scraped articles point at the local .md file (relative);
    # in-page anchors stay as they are; everything else becomes absolute.
    base_host = urlparse(base_url).netloc
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("#", "mailto:", "tel:")):
            continue
        absolute = _absolute(href, base_url)
        parsed = urlparse(absolute)
        match = ARTICLE_PATH.search(parsed.path) if parsed.netloc == base_host else None
        if match and match.group(1) in slug_by_id:
            fragment = f"#{parsed.fragment}" if parsed.fragment else ""
            a["href"] = f"./{slug_by_id[match.group(1)]}.md{fragment}"
        else:
            a["href"] = absolute

    for img in soup.find_all("img", src=True):
        img["src"] = _absolute(img["src"], base_url)

    # Zendesk callouts (TIP / NOTE / WARNING) are single-column tables;
    # as Markdown they read better as blockquotes.
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if rows and all(len(row.find_all(["td", "th"], recursive=False)) <= 1 for row in rows):
            quote = soup.new_tag("blockquote")
            for row in rows:
                cell = row.find(["td", "th"])
                if cell and cell.get_text(strip=True):
                    para = soup.new_tag("p")
                    para.extend(list(cell.contents))
                    quote.append(para)
            table.replace_with(quote)

    text = markdownify(str(soup), heading_style="ATX", bullets="-", escape_underscores=False)
    text = text.replace("\xa0", " ")
    # "### **Title**" -> "### Title" (Zendesk editors often bold their headings).
    text = re.sub(r"^(#{1,6})\s+\*\*(.+?)\*\*\s*$", r"\1 \2", text, flags=re.MULTILINE)
    # Blank out whitespace-only lines, then collapse runs of blank lines.
    text = re.sub(r"^[ \t]+$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def build_documents(articles: list[Article], base_url: str) -> list[Doc]:
    slug_by_id = {a.id: slugify(a.title, a.id) for a in articles}
    docs = []
    for article in articles:
        body = html_to_markdown(article.body, base_url=base_url, slug_by_id=slug_by_id)
        # The "Article URL:" line is what lets the assistant cite its sources.
        # It is repeated under every H2 so chunks from the middle of a long
        # article can still be cited.
        url_line = f"Article URL: {article.html_url}"
        body = re.sub(r"^(## .+)$", lambda m: f"{m.group(1)}\n\n{url_line}", body, flags=re.MULTILINE)
        markdown = f"# {article.title}\n\n{url_line}\n\n{body}\n"
        docs.append(
            Doc(
                article_id=article.id,
                title=article.title,
                url=article.html_url,
                updated_at=article.updated_at,
                slug=slug_by_id[article.id],
                markdown=markdown,
                content_hash=hashlib.sha256(markdown.encode("utf-8")).hexdigest(),
            )
        )
    return docs
