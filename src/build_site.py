import datetime as dt
import html
import json
import os
import shutil
from email.utils import format_datetime
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
ARTICLES_DIR = ROOT / "data" / "articles"
SITE_DIR = ROOT / "site"

DEFAULT_BASE_URL = os.getenv("SITE_BASE_URL", "https://ibsistems.github.io/ibs-content-pipeline").rstrip("/")
BRAND_NAME = "Intelligent Business Systems® (IBS)"
AUTHOR_NAME = "Alexander Kharchenko"
AUTHOR_ROLE = "CEO Intelligent Business Systems® (IBS)"

STYLE_CSS = """
:root {
  --bg: #F6F4EF;
  --surface: #FFFFFF;
  --ink: #16181A;
  --muted: #52575C;
  --dark: #141619;
  --accent: #9A6F1D;
  --accent-light: #C89B3C;
  --border: #E2DDD4;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: "Inter", "IBM Plex Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background: var(--bg);
  color: var(--ink);
  line-height: 1.65;
}
header.site-header {
  background: var(--dark);
  color: #FFFFFF;
  padding: 18px 24px;
  border-bottom: 2px solid var(--accent-light);
}
header.site-header .inner, main, footer .inner {
  max-width: 900px;
  margin: 0 auto;
}
.brand-link {
  color: #FFFFFF;
  text-decoration: none;
  font-weight: 700;
  letter-spacing: 0.02em;
}
.brand-sub { color: var(--accent-light); font-size: 0.9rem; margin-left: 10px; }
main { padding: 32px 24px 56px; }
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 28px 32px;
  margin-bottom: 24px;
}
h1 { font-size: 1.9rem; line-height: 1.25; margin: 0 0 12px; }
h2 { font-size: 1.35rem; margin: 28px 0 12px; color: var(--ink); }
.meta { font-size: 0.88rem; color: var(--muted); font-variant-numeric: tabular-nums; margin-bottom: 20px; }
.tldr {
  background: #FCFBFA;
  border-left: 4px solid var(--accent);
  padding: 16px 20px;
  border-radius: 0 8px 8px 0;
  margin: 18px 0 24px;
}
.tldr strong { color: var(--accent); text-transform: uppercase; font-size: 0.78rem; letter-spacing: 0.06em; display: block; margin-bottom: 6px; }
table { width: 100%; border-collapse: collapse; margin: 18px 0; font-size: 0.94rem; }
th, td { border: 1px solid var(--border); padding: 10px 12px; text-align: left; vertical-align: top; }
th { background: #F1EDE5; font-weight: 600; }
ol.steps li { margin-bottom: 8px; }
.faq-item { border-top: 1px solid var(--border); padding: 14px 0; }
.faq-item h3 { font-size: 1.05rem; margin: 0 0 6px; }
.cta-box {
  background: var(--dark);
  color: #FFFFFF;
  border-radius: 10px;
  padding: 20px 24px;
  margin-top: 28px;
}
.cta-btn {
  display: inline-block;
  margin-top: 10px;
  background: var(--accent-light);
  color: var(--dark);
  text-decoration: none;
  font-weight: 600;
  padding: 10px 18px;
  border-radius: 8px;
}
.eeat {
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  font-size: 0.92rem;
  color: var(--muted);
}
.cluster-tag {
  display: inline-block;
  font-size: 0.78rem;
  color: var(--accent);
  border: 1px solid var(--border);
  background: #FAF8F4;
  padding: 2px 10px;
  border-radius: 999px;
  margin-bottom: 10px;
}
.article-list a { color: var(--ink); text-decoration: none; font-weight: 600; }
.article-list a:hover { color: var(--accent); }
footer { border-top: 1px solid var(--border); padding: 20px 24px; font-size: 0.85rem; color: var(--muted); }
"""


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def render_article_body_html(article: Dict[str, Any], canonical_url: str, is_rss: bool = False) -> str:
    parts: List[str] = []
    parts.append(f'<div class="tldr"><strong>Короткий ответ</strong>{esc(article.get("tldr", ""))}</div>')

    for sec in article.get("sections", []):
        parts.append(f"<h2>{esc(sec.get('h2', ''))}</h2>")
        for p in sec.get("paragraphs", []):
            parts.append(f"<p>{esc(p)}</p>")
        steps = sec.get("steps") or []
        if steps:
            parts.append('<ol class="steps">' + "".join(f"<li>{esc(s)}</li>" for s in steps) + "</ol>")
        table = sec.get("table")
        if isinstance(table, dict) and table.get("headers") and table.get("rows"):
            thead = "<tr>" + "".join(f"<th>{esc(h)}</th>" for h in table["headers"]) + "</tr>"
            tbody = "".join(
                "<tr>" + "".join(f"<td>{esc(c)}</td>" for c in row) + "</tr>"
                for row in table["rows"]
            )
            parts.append(f"<table><thead>{thead}</thead><tbody>{tbody}</tbody></table>")

    faq = article.get("faq", [])
    if faq:
        parts.append("<h2>Частые вопросы (FAQ)</h2>")
        for item in faq:
            parts.append(
                f'<div class="faq-item"><h3>{esc(item.get("question", ""))}</h3>'
                f'<p>{esc(item.get("answer", ""))}</p></div>'
            )

    target_url = str(article.get("target_url", "")).strip()
    cta_text = str(article.get("cta_text", "")).strip()
    if cta_text:
        link_html = f'<br><a class="cta-btn" href="{esc(target_url)}">Написать в Telegram (IBS)</a>' if target_url.startswith("http") else ""
        parts.append(f'<div class="cta-box"><p style="margin:0">{esc(cta_text)}</p>{link_html}</div>')

    if is_rss:
        parts.append(f'<p>Первоисточник: <a href="{esc(canonical_url)}">{esc(canonical_url)}</a></p>')

    return "\n".join(parts)


def build_json_ld(article: Dict[str, Any], canonical_url: str, base_url: str) -> str:
    faq_entities = [
        {
            "@type": "Question",
            "name": item.get("question", ""),
            "acceptedAnswer": {"@type": "Answer", "text": item.get("answer", "")},
        }
        for item in article.get("faq", [])
    ]
    graph: List[Dict[str, Any]] = [
        {
            "@type": "Organization",
            "@id": f"{base_url}/#organization",
            "name": BRAND_NAME,
            "url": base_url,
        },
        {
            "@type": "Person",
            "@id": f"{base_url}/#author",
            "name": article.get("author", {}).get("name", AUTHOR_NAME),
            "jobTitle": article.get("author", {}).get("role", AUTHOR_ROLE),
            "worksFor": {"@id": f"{base_url}/#organization"},
        },
        {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Главная IBS", "item": f"{base_url}/"},
                {"@type": "ListItem", "position": 2, "name": article.get("title", ""), "item": canonical_url},
            ],
        },
        {
            "@type": "Article",
            "mainEntityOfPage": canonical_url,
            "headline": article.get("title", ""),
            "description": article.get("meta_description", ""),
            "datePublished": article.get("date_published", ""),
            "dateModified": article.get("date_modified", ""),
            "inLanguage": "ru",
            "author": {"@id": f"{base_url}/#author"},
            "publisher": {"@id": f"{base_url}/#organization"},
            "keywords": ", ".join(article.get("tags", [])),
        },
    ]
    if faq_entities:
        graph.append({"@type": "FAQPage", "mainEntity": faq_entities})

    return json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False)


def load_articles() -> List[Dict[str, Any]]:
    if not ARTICLES_DIR.exists():
        return []
    articles = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(ARTICLES_DIR.glob("*.json"))]
    articles.sort(key=lambda a: (a.get("date_published", ""), a.get("id", "")), reverse=True)
    return articles


def build_article_page(article: Dict[str, Any], all_articles: List[Dict[str, Any]], base_url: str) -> str:
    canonical_url = f"{base_url}/articles/{article['id']}.html"
    related = [
        a for a in all_articles
        if a["id"] != article["id"] and a.get("cluster") == article.get("cluster")
    ][:3]
    related_html = ""
    if related:
        items = "".join(
            f'<li><a href="{esc(base_url)}/articles/{esc(a["id"])}.html">{esc(a["title"])}</a></li>'
            for a in related
        )
        related_html = f'<section class="card"><h2>Ещё по теме</h2><ul class="article-list">{items}</ul></section>'

    body_html = render_article_body_html(article, canonical_url, is_rss=False)
    json_ld = build_json_ld(article, canonical_url, base_url)
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(article['title'])} | IBS</title>
  <meta name="description" content="{esc(article['meta_description'])}">
  <link rel="canonical" href="{esc(canonical_url)}">
  <meta property="og:type" content="article">
  <meta property="og:title" content="{esc(article['title'])}">
  <meta property="og:description" content="{esc(article['meta_description'])}">
  <meta property="og:url" content="{esc(canonical_url)}">
  <meta property="og:site_name" content="{esc(BRAND_NAME)}">
  <link rel="alternate" type="application/rss+xml" title="IBS RSS" href="{esc(base_url)}/rss.xml">
  <style>{STYLE_CSS}</style>
  <script type="application/ld+json">{json_ld}</script>
</head>
<body>
  <header class="site-header"><div class="inner"><a class="brand-link" href="{esc(base_url)}/">Intelligent Business Systems®</a><span class="brand-sub">Аналитика · P&amp;L · SOP</span></div></header>
  <main>
    <article class="card">
      <span class="cluster-tag">{esc(article.get('cluster', 'ibs'))}</span>
      <h1>{esc(article['title'])}</h1>
      <div class="meta">Автор: {esc(article.get('author', {}).get('name', AUTHOR_NAME))} · Опубликовано: {esc(article.get('date_published', ''))} · Обновлено: {esc(article.get('date_modified', ''))}</div>
      {body_html}
      <div class="eeat">
        <strong>Об авторе:</strong> {esc(article.get('author', {}).get('name', AUTHOR_NAME))}, {esc(article.get('author', {}).get('role', AUTHOR_ROLE))}. Практика: аналитика данных, P&amp;L / Cash Flow, управленческие дашборды, регламенты (SOP), стандарты сервиса 5★.
      </div>
    </article>
    {related_html}
  </main>
  <footer><div class="inner">© {dt.date.today().year} {esc(BRAND_NAME)} · <a href="{esc(base_url)}/rss.xml">RSS</a> · <a href="{esc(base_url)}/rss_dzen.xml">RSS для Дзена</a> · <a href="{esc(base_url)}/sitemap.xml">Sitemap</a></div></footer>
</body>
</html>
"""


def build_index_page(articles: List[Dict[str, Any]], base_url: str) -> str:
    items_html = []
    for a in articles:
        url = f"{base_url}/articles/{a['id']}.html"
        items_html.append(
            f'<div class="card article-list">'
            f'<span class="cluster-tag">{esc(a.get("cluster", "ibs"))}</span>'
            f'<h2 style="margin-top:4px"><a href="{esc(url)}">{esc(a["title"])}</a></h2>'
            f'<p style="color:var(--muted);margin:6px 0 8px">{esc(a["meta_description"])}</p>'
            f'<div class="meta" style="margin:0">{esc(a.get("date_published", ""))} · {esc(AUTHOR_NAME)}</div>'
            f'</div>'
        )
    content = "\n".join(items_html) if items_html else '<div class="card"><p>Статьи появятся здесь после первого merge Pull Request.</p></div>'
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(BRAND_NAME)} — База знаний по аналитике, P&amp;L и регламентам</title>
  <meta name="description" content="Прикладные материалы Intelligent Business Systems® (IBS) и Alexander Kharchenko: управленческий учёт, P&amp;L, кассовые разрывы, дашборды и SOP.">
  <link rel="canonical" href="{esc(base_url)}/">
  <link rel="alternate" type="application/rss+xml" title="IBS RSS" href="{esc(base_url)}/rss.xml">
  <style>{STYLE_CSS}</style>
</head>
<body>
  <header class="site-header"><div class="inner"><a class="brand-link" href="{esc(base_url)}/">Intelligent Business Systems®</a><span class="brand-sub">База знаний IBS</span></div></header>
  <main>
    <h1 style="margin-bottom:20px">Практика управления: P&amp;L, дашборды, регламенты</h1>
    {content}
  </main>
  <footer><div class="inner">© {dt.date.today().year} {esc(BRAND_NAME)} · <a href="{esc(base_url)}/rss.xml">RSS</a> · <a href="{esc(base_url)}/rss_dzen.xml">RSS для Дзена</a></div></footer>
</body>
</html>
"""


def rfc822_date(iso_date: str) -> str:
    try:
        parsed = dt.datetime.fromisoformat(iso_date)
    except ValueError:
        parsed = dt.datetime.now(dt.timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return format_datetime(parsed)


def build_rss_xml(articles: List[Dict[str, Any]], base_url: str, dzen_mode: bool = False) -> str:
    items = []
    for a in articles:
        url = f"{base_url}/articles/{a['id']}.html"
        full_html = render_article_body_html(a, url, is_rss=True)
        if dzen_mode:
            extra_tags = (
                f"\n      <pdalink>{esc(url)}</pdalink>"
                f"\n      <category>native-yes</category>"
                f"\n      <author>{esc(AUTHOR_NAME)}</author>"
                f"\n      <content:encoded><![CDATA[{full_html}]]></content:encoded>"
            )
        else:
            extra_tags = f"\n      <content:encoded><![CDATA[{full_html}]]></content:encoded>"

        items.append(
            f"""    <item>
      <title>{esc(a['title'])}</title>
      <link>{esc(url)}</link>
      <guid isPermaLink="true">{esc(url)}</guid>
      <pubDate>{rfc822_date(a.get('date_published', ''))}</pubDate>
      <description>{esc(a['meta_description'])}</description>{extra_tags}
    </item>"""
        )

    ns = (
        'xmlns:content="http://purl.org/rss/1.0/modules/content/" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:media="http://search.yahoo.com/mrss/" '
        'xmlns:atom="http://www.w3.org/2005/Atom"'
    )
    feed_file = "rss_dzen.xml" if dzen_mode else "rss.xml"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" {ns}>
  <channel>
    <title>{esc(BRAND_NAME)}</title>
    <link>{esc(base_url)}/</link>
    <description>Прикладные статьи IBS по аналитике, P&amp;L, Cash Flow и автоматизации процессов.</description>
    <language>ru</language>
    <atom:link href="{esc(base_url)}/{feed_file}" rel="self" type="application/rss+xml"/>
{chr(10).join(items)}
  </channel>
</rss>
"""


def build_sitemap_xml(articles: List[Dict[str, Any]], base_url: str) -> str:
    urls = [f"  <url><loc>{esc(base_url)}/</loc><lastmod>{dt.date.today().isoformat()}</lastmod></url>"]
    for a in articles:
        url = f"{base_url}/articles/{a['id']}.html"
        lastmod = a.get("date_modified") or a.get("date_published") or dt.date.today().isoformat()
        urls.append(f"  <url><loc>{esc(url)}</loc><lastmod>{esc(lastmod)}</lastmod></url>")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>\n"
    )


def main() -> int:
    SITE_DIR.mkdir(parents=True, exist_ok=True)
    (SITE_DIR / "articles").mkdir(parents=True, exist_ok=True)
    articles = load_articles()

    (SITE_DIR / "index.html").write_text(build_index_page(articles, DEFAULT_BASE_URL), encoding="utf-8")
    for article in articles:
        html_page = build_article_page(article, articles, DEFAULT_BASE_URL)
        (SITE_DIR / "articles" / f"{article['id']}.html").write_text(html_page, encoding="utf-8")

    (SITE_DIR / "sitemap.xml").write_text(build_sitemap_xml(articles, DEFAULT_BASE_URL), encoding="utf-8")
    (SITE_DIR / "rss.xml").write_text(build_rss_xml(articles, DEFAULT_BASE_URL, dzen_mode=False), encoding="utf-8")
    (SITE_DIR / "rss_dzen.xml").write_text(build_rss_xml(articles, DEFAULT_BASE_URL, dzen_mode=True), encoding="utf-8")
    (SITE_DIR / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {DEFAULT_BASE_URL}/sitemap.xml\n",
        encoding="utf-8",
    )
    static_dir = ROOT / "static"
    if static_dir.exists():
        for item in static_dir.iterdir():
            if item.is_file():
                shutil.copy2(item, SITE_DIR / item.name)
    print(f"[OK] Сайт собран в {SITE_DIR} (статей: {len(articles)}, base_url: {DEFAULT_BASE_URL})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
