import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import requests

from build_site import DEFAULT_BASE_URL

ROOT = Path(__file__).resolve().parent.parent
TOPICS_PATH = ROOT / "data" / "topics.json"
ARTICLES_DIR = ROOT / "data" / "articles"


def article_to_nodes(article: Dict[str, Any], canonical_url: str) -> List[Any]:
    nodes: List[Any] = [
        {"tag": "p", "children": [{"tag": "b", "children": ["Короткий ответ: "]}, article.get("tldr", "")]}
    ]
    for sec in article.get("sections", []):
        nodes.append({"tag": "h3", "children": [sec.get("h2", "")]})
        for p in sec.get("paragraphs", []):
            nodes.append({"tag": "p", "children": [p]})
        steps = sec.get("steps") or []
        if steps:
            nodes.append({"tag": "ol", "children": [{"tag": "li", "children": [s]} for s in steps]})
    nodes.append(
        {
            "tag": "p",
            "children": [
                "Полная версия с таблицами и FAQ: ",
                {"tag": "a", "attrs": {"href": canonical_url}, "children": [canonical_url]},
            ],
        }
    )
    return nodes


def publish_to_telegraph(article: Dict[str, Any], access_token: str) -> str:
    canonical_url = f"{DEFAULT_BASE_URL}/articles/{article['id']}.html"
    resp = requests.post(
        "https://api.telegra.ph/createPage",
        json={
            "access_token": access_token,
            "title": article["title"][:128],
            "author_name": "Alexander Kharchenko (IBS)",
            "author_url": canonical_url,
            "content": article_to_nodes(article, canonical_url),
            "return_content": False,
        },
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegraph API error: {data}")
    return data["result"]["url"]


def main() -> int:
    access_token = os.getenv("TELEGRAPH_ACCESS_TOKEN", "").strip()
    if not access_token:
        print("[SKIP] TELEGRAPH_ACCESS_TOKEN не задан. Посев в Telegra.ph пропущен.")
        return 0

    topics = json.loads(TOPICS_PATH.read_text(encoding="utf-8"))
    updated = False
    for topic in topics:
        if topic.get("status") != "published":
            continue
        if "telegraph" not in topic.get("channels", []):
            continue
        if topic.get("published_urls", {}).get("telegraph"):
            continue

        article_path = ARTICLES_DIR / f"{topic['id']}.json"
        if not article_path.exists():
            continue

        article = json.loads(article_path.read_text(encoding="utf-8"))
        try:
            tg_url = publish_to_telegraph(article, access_token)
            topic.setdefault("published_urls", {})["telegraph"] = tg_url
            updated = True
            print(f"[OK] Telegra.ph: {topic['id']} -> {tg_url}")
        except Exception as exc:
            print(f"[WARN] Ошибка Telegra.ph для {topic['id']}: {exc}", file=sys.stderr)

    if updated:
        TOPICS_PATH.write_text(json.dumps(topics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
