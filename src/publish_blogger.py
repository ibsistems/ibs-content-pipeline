import json
import os
import sys
from pathlib import Path
from typing import Any, Dict

import requests

from build_site import DEFAULT_BASE_URL, render_article_body_html

ROOT = Path(__file__).resolve().parent.parent
TOPICS_PATH = ROOT / "data" / "topics.json"
ARTICLES_DIR = ROOT / "data" / "articles"


def get_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def publish_article(article: Dict[str, Any], token: str, blog_id: str) -> str:
    canonical_url = f"{DEFAULT_BASE_URL}/articles/{article['id']}.html"
    body_html = render_article_body_html(article, canonical_url, is_rss=True)
    canonical_notice = (
        f'<link rel="canonical" href="{canonical_url}">\n'
        f'<p><em>Опубликовано в базе знаний Intelligent Business Systems® (IBS). '
        f'Первоисточник: <a href="{canonical_url}">{canonical_url}</a></em></p>\n'
    )
    payload = {
        "kind": "blogger#post",
        "blog": {"id": blog_id},
        "title": article["title"],
        "content": body_html + canonical_notice,
        "labels": list(article.get("tags", []))[:5] or ["IBS", "Аналитика"],
    }
    resp = requests.post(
        f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}/posts/",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json().get("url", "")


def main() -> int:
    client_id = os.getenv("BLOGGER_CLIENT_ID", "").strip()
    client_secret = os.getenv("BLOGGER_CLIENT_SECRET", "").strip()
    refresh_token = os.getenv("BLOGGER_REFRESH_TOKEN", "").strip()
    blog_id = os.getenv("BLOGGER_BLOG_ID", "").strip()

    if not all([client_id, client_secret, refresh_token, blog_id]):
        print("[SKIP] Секреты BLOGGER_* заданы не полностью. Публикация в Blogger пропущена.")
        return 0

    topics = json.loads(TOPICS_PATH.read_text(encoding="utf-8"))
    updated = False
    token = ""

    for topic in topics:
        if topic.get("status") != "published":
            continue
        if "blogger" not in topic.get("channels", []):
            continue
        if topic.get("published_urls", {}).get("blogger"):
            continue

        article_path = ARTICLES_DIR / f"{topic['id']}.json"
        if not article_path.exists():
            continue

        if not token:
            token = get_access_token(client_id, client_secret, refresh_token)

        article = json.loads(article_path.read_text(encoding="utf-8"))
        try:
            post_url = publish_article(article, token, blog_id)
            topic.setdefault("published_urls", {})["blogger"] = post_url
            updated = True
            print(f"[OK] Blogger: {topic['id']} -> {post_url}")
        except Exception as exc:
            print(f"[WARN] Не удалось опубликовать {topic['id']} в Blogger: {exc}", file=sys.stderr)

    if updated:
        TOPICS_PATH.write_text(json.dumps(topics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
