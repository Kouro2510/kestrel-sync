from kbsync.converter import build_documents, html_to_markdown, slugify
from kbsync.scraper import Article

BASE = "https://support.optisigns.com"


def convert(html, slug_by_id=None):
    return html_to_markdown(html, base_url=BASE, slug_by_id=slug_by_id)


def test_slugify_is_stable_and_unique():
    assert slugify("How to Add a YouTube Video!", "123") == "how-to-add-a-youtube-video-123"
    assert slugify("???", "9") == "9"


def test_headings_and_bold_heading_cleanup():
    out = convert("<h2>Setup</h2><h3><strong>Step one</strong></h3><p>Text</p>")
    assert "## Setup" in out
    assert "### Step one" in out


def test_removes_navigation_and_scripts():
    html = '<nav>Menu</nav><div class="breadcrumbs">Home</div><script>x()</script><p>Body</p>'
    out = convert(html)
    assert "Menu" not in out and "Home" not in out and "x()" not in out
    assert "Body" in out


def test_keeps_code_blocks():
    out = convert("<pre><code>docker run app</code></pre>")
    assert "```" in out
    assert "docker run app" in out


def test_links_to_scraped_articles_become_relative_md():
    html = '<a href="/hc/en-us/articles/42-Other#part">other</a> <a href="#local">here</a>'
    out = convert(html, {"42": "other-42"})
    assert "(./other-42.md#part)" in out
    assert "(#local)" in out


def test_unknown_relative_links_and_images_become_absolute():
    out = convert('<a href="/hc/en-us/sections/7">s</a><img src="/img/a.png" alt="A">')
    assert f"({BASE}/hc/en-us/sections/7)" in out
    assert f"({BASE}/img/a.png)" in out


def test_single_column_callout_table_becomes_blockquote():
    out = convert("<table><tr><td><strong>TIP</strong></td></tr><tr><td>Use the app.</td></tr></table>")
    assert "| --- |" not in out
    assert "> **TIP**" in out and "> Use the app." in out


def test_multi_column_table_kept():
    out = convert("<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>")
    assert "| A | B |" in out


def test_underscores_not_escaped():
    assert "YOUR_KEY" in convert("<p>YOUR_KEY</p>")


def test_iframe_becomes_link():
    out = convert('<iframe src="//www.youtube.com/embed/abc"></iframe>')
    assert "https://www.youtube.com/embed/abc" in out


def test_document_has_title_and_article_url():
    article = Article(id="1", title="Hello", html_url=f"{BASE}/hc/en-us/articles/1", updated_at="", body="<p>Hi</p>")
    (doc,) = build_documents([article], BASE)
    assert doc.markdown.startswith("# Hello\n\nArticle URL: https://support.optisigns.com/hc/en-us/articles/1")
    assert doc.filename == "hello-1.md"
    assert len(doc.content_hash) == 64


def test_article_url_repeated_under_each_h2():
    body = "<h2>A</h2><p>x</p><h2>B</h2><p>y</p>"
    article = Article(id="1", title="T", html_url="URL", updated_at="", body=body)
    (doc,) = build_documents([article], BASE)
    assert doc.markdown.count("Article URL: URL") == 3
