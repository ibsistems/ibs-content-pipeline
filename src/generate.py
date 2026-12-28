import argparse
import datetime as dt
import json
import os
import random
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

ROOT = Path(__file__).resolve().parent.parent
TOPICS_PATH = ROOT / "data" / "topics.json"
DRAFTS_DIR = ROOT / "data" / "drafts"
ARTICLES_DIR = ROOT / "data" / "articles"
SYSTEM_PROMPT_PATH = ROOT / "prompts" / "ibs_article_system.txt"

AUTHOR_NAME = "Alexander Kharchenko"
AUTHOR_ROLE = "CEO Intelligent Business Systems® (IBS)"
BRAND_NAME = "Intelligent Business Systems® (IBS)"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def extract_json(raw_text: str) -> Dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise ValueError(f"Модель не вернула валидный JSON:\n{raw_text[:500]}")
        return json.loads(match.group(0))


def call_gemini_with_retry(
    prompt: str,
    system_instruction: str,
    api_key: str,
    primary_model: str,
    fallback_model: str,
    max_retries: int = 4,
) -> tuple[Dict[str, Any], str]:
    models = [primary_model]
    if fallback_model and fallback_model != primary_model:
        models.append(fallback_model)

    last_error: Optional[Exception] = None
    for model in models:
        url = f"[https://generativelanguage.googleapis.com/v1beta/models/](https://generativelanguage.googleapis.com/v1beta/models/){model}:generateContent?key={api_key}"
        payload = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.45,
                "responseMimeType": "application/json",
            },
        }
        for attempt in range(1, max_retries + 1):
            try:
                resp = requests.post(url, json=payload, timeout=90)
                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates", [])
                    if not candidates:
                        raise RuntimeError(f"Пустой ответ candidates от модели {model}: {data}")
                    text = candidates[0]["content"]["parts"][0]["text"]
                    return extract_json(text), model

                if resp.status_code in (429, 500, 502, 503, 504):
                    wait_sec = min(60.0, (2 ** attempt) + random.uniform(0.5, 2.0))
                    print(
                        f"[WARN] {model} HTTP {resp.status_code} (попытка {attempt}/{max_retries}). "
                        f"Пауза {wait_sec:.1f} с...",
                        file=sys.stderr,
                    )
                    time.sleep(wait_sec)
                    last_error = RuntimeError(f"{model} HTTP {resp.status_code}: {resp.text[:300]}")
                    continue

                raise RuntimeError(f"{model} HTTP {resp.status_code}: {resp.text[:500]}")
            except (requests.RequestException, ValueError, KeyError, RuntimeError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait_sec = min(45.0, (2 ** attempt) + random.uniform(0.5, 1.5))
                    print(f"[WARN] Ошибка запроса к {model}: {exc}. Повтор через {wait_sec:.1f} с...", file=sys.stderr)
                    time.sleep(wait_sec)

        print(f"[INFO] Переключение на резервную модель после сбоев {model}...", file=sys.stderr)

    raise RuntimeError(f"Не удалось сгенерировать статью ни одной моделью. Последняя ошибка: {last_error}")


def get_next_pending_topic(topics: List[Dict[str, Any]], topic_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    for topic in topics:
        tid = topic["id"]
        already_published = (ARTICLES_DIR / f"{tid}.json").exists()
        if topic_id:
            if tid == topic_id:
                return topic
            continue
        if topic.get("status") == "pending" and not already_published:
            return topic
    return None


def build_user_prompt(topic: Dict[str, Any], feedback: str = "") -> str:
    payload = {
        "id": topic["id"],
        "keyword": topic["keyword"],
        "cluster": topic["cluster"],
        "intent": topic["intent"],
        "verified_facts": topic["verified_facts"],
        "target_url": topic["target_url"],
        "cta_text": topic["cta_text"],
    }
    prompt = (
        "Подготовь статью строго по этим входным данным:\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2)}\n"
    )
    if feedback:
        prompt += (
            "\nЗАМЕЧАНИЯ ПРЕДЫДУЩЕЙ ПРОВЕРКИ QA (исправь все пункты, не добавляя выдуманных фактов):\n"
            f"{feedback}\n"
        )
    return prompt


def main() -> int:
    parser = argparse.ArgumentParser(description="Генератор черновиков статей IBS через Gemini API")
    parser.add_argument("--topic-id", default="", help="Конкретный ID темы (опционально)")
    parser.add_argument("--feedback", default="", help="Комментарий QA для переписывания")
    parser.add_argument("--out", default="", help="Путь сохранения JSON-черновика")
    args = parser.parse_args()

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("[ERROR] Не задана переменная окружения GEMINI_API_KEY.", file=sys.stderr)
        return 1

    primary_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    fallback_model = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash-lite").strip()

    topics = load_json(TOPICS_PATH)
    topic = get_next_pending_topic(topics, args.topic_id or None)
    if not topic:
        print("[INFO] Нет доступных тем со статусом 'pending'. Работа завершена.")
        return 0

    system_instruction = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")
    user_prompt = build_user_prompt(topic, feedback=args.feedback)
    generated, used_model = call_gemini_with_retry(
        prompt=user_prompt,
        system_instruction=system_instruction,
        api_key=api_key,
        primary_model=primary_model,
        fallback_model=fallback_model,
    )

    today = dt.date.today().isoformat()
    draft: Dict[str, Any] = {
        "id": topic["id"],
        "cluster": topic["cluster"],
        "keyword": topic["keyword"],
        "intent": topic["intent"],
        "lang": "ru",
        "title": str(generated.get("title", "")).strip(),
        "meta_description": str(generated.get("meta_description", "")).strip(),
        "tldr": str(generated.get("tldr", "")).strip(),
        "tags": list(generated.get("tags", []))[:6],
        "sections": list(generated.get("sections", [])),
        "faq": list(generated.get("faq", [])),
        "cta_text": str(generated.get("cta_text") or topic["cta_text"]).strip(),
        "target_url": topic["target_url"],
        "channels": topic.get("channels", ["github_pages", "blogger", "dzen_rss"]),
        "verified_facts": topic["verified_facts"],
        "author": {"name": AUTHOR_NAME, "role": AUTHOR_ROLE},
        "brand": BRAND_NAME,
        "date_published": today,
        "date_modified": today,
        "generated_by_model": used_model,
        "qa_status": "pending",
    }

    out_path = Path(args.out) if args.out else (DRAFTS_DIR / f"{topic['id']}.json")
    save_json(out_path, draft)
    print(f"[OK] Черновик сохранён: {out_path} (модель: {used_model})")

    gh_output = os.getenv("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a", encoding="utf-8") as f:
            f.write(f"topic_id={topic['id']}\n")
            f.write(f"draft_path={out_path.as_posix()}\n")
            f.write(f"title={draft['title'].replace(chr(10), ' ')}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
