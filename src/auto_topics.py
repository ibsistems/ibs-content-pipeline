import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

from generate import call_gemini_with_retry, load_json, save_json

ROOT = Path(__file__).resolve().parent.parent
TOPICS_PATH = ROOT / "data" / "topics.json"
DEFAULT_TARGET_URL = os.getenv("DEFAULT_TARGET_URL", "https://t.me/AllexMaster")

TOPIC_SYSTEM_PROMPT = """Ты — контент-стратег бренда Intelligent Business Systems® (IBS) и Alexander Kharchenko (CEO IBS).
Экспертиза IBS: аналитика данных, P&L / Cash Flow, платёжный календарь, управленческие дашборды, регламенты (SOP) на одну страницу, HoReCa и стандарты сервиса 5★, локальные ИИ-ассистенты и автоматизация рутины без хаоса в Excel.

ЗАДАЧА:
Придумать 3 НОВЫЕ прикладные B2B-темы для статей, которых НЕТ в списке уже использованных тем.

ПРАВИЛА:
- Никаких выдуманных цифр, процентов, цен, налогов, законов, кейсов клиентов и URL.
- В `verified_facts` записывай ТОЛЬКО общепринятые, проверяемые практические принципы управления и аналитики (3–4 факта на тему).
- `id`: уникальный slug на латинице (например, `ibs-003-payment-calendar`).
- `cluster`: один из `finance-analytics`, `operations-sop`, `horeca-service`, `local-ai`.
- `intent`: `informational` или `commercial_investigation`.
- `cta_text`: спокойное нативное приглашение написать в Telegram для разбора задачи (без агрессивных продаж и штампов).

Верни СТРОГО JSON-объект без Markdown-обёрток:
{
  "topics": [
    {
      "id": "string",
      "keyword": "string",
      "cluster": "string",
      "intent": "string",
      "verified_facts": ["string", "string", "string"],
      "cta_text": "string"
    }
  ]
}
"""


def next_index(topics: List[Dict[str, Any]]) -> int:
    max_num = 0
    for t in topics:
        m = re.match(r"^ibs-(\d+)", str(t.get("id", "")))
        if m:
            max_num = max(max_num, int(m.group(1)))
    return max_num + 1


def main() -> int:
    topics: List[Dict[str, Any]] = load_json(TOPICS_PATH)
    has_pending = any(t.get("status") == "pending" for t in topics)
    if has_pending:
        print("[INFO] В очереди уже есть pending-темы. Генерация новых не требуется.")
        return 0

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("[ERROR] Не задан GEMINI_API_KEY.", file=sys.stderr)
        return 1

    primary_model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
    fallback_model = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip()

    existing_keywords = [t.get("keyword", "") for t in topics]
    user_prompt = (
        f"Уже использованные темы (НЕ повторять):\n"
        f"{json.dumps(existing_keywords, ensure_ascii=False, indent=2)}\n\n"
        f"Начинай нумерацию id с ibs-{next_index(topics):03d}-..."
    )

    result, used_model = call_gemini_with_retry(
        prompt=user_prompt,
        system_instruction=TOPIC_SYSTEM_PROMPT,
        api_key=api_key,
        primary_model=primary_model,
        fallback_model=fallback_model,
    )

    new_items = result.get("topics", [])
    existing_ids = {t.get("id") for t in topics}
    existing_kw_lower = {str(t.get("keyword", "")).lower().strip() for t in topics}
    added = 0
    idx = next_index(topics)

    for raw in new_items[:3]:
        kw = str(raw.get("keyword", "")).strip()
        if not kw or kw.lower() in existing_kw_lower:
            continue
        raw_id = re.sub(r"[^a-z0-9-]+", "-", str(raw.get("id", "")).lower()).strip("-")
        if not raw_id or raw_id in existing_ids:
            raw_id = f"ibs-{idx:03d}-auto-topic"
        facts = [str(f).strip() for f in raw.get("verified_facts", []) if str(f).strip()]
        if len(facts) < 2:
            continue

        topics.append({
            "id": raw_id,
            "keyword": kw,
            "cluster": str(raw.get("cluster") or "operations-sop").strip(),
            "intent": str(raw.get("intent") or "informational").strip(),
            "verified_facts": facts,
            "target_url": DEFAULT_TARGET_URL,
            "cta_text": str(raw.get("cta_text") or "Напишите в Telegram — разберём вашу задачу на короткой рабочей сессии.").strip(),
            "channels": ["github_pages", "blogger", "dzen_rss", "telegraph"],
            "status": "pending",
            "published_urls": {},
        })
        existing_ids.add(raw_id)
        existing_kw_lower.add(kw.lower())
        idx += 1
        added += 1

    if added == 0:
        print("[WARN] Не удалось добавить новые темы.")
        return 0

    save_json(TOPICS_PATH, topics)
    print(f"[OK] Добавлено новых тем в очередь: {added} (модель: {used_model})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
