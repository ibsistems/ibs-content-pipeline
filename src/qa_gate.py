import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

from generate import call_gemini_with_retry, load_json, save_json

ROOT = Path(__file__).resolve().parent.parent
QA_PROMPT_PATH = ROOT / "prompts" / "qa_gate_system.txt"

STOP_PHRASES = [
    "в современном мире",
    "ни для кого не секрет",
    "давайте разберёмся",
    "давайте разберемся",
    "подводя итоги",
    "играет ключевую роль",
    "революционный",
    "уникальный",
    "инновационный",
    "синергия",
    "комплексный подход",
    "выведет бизнес на новый уровень",
    "будущее уже наступило",
]

ALLOWED_CAPS = {
    "IBS", "CEO", "SOP", "KPI", "API", "RSS", "SEO", "AEO", "GEO",
    "JSON", "HTML", "XML", "URL", "HTTP", "HTTPS", "EXCEL", "HORECA",
    "B2B", "SLA", "CRM", "ERP", "ROI", "EBITDA", "P&L", "ОПИУ", "ДДС", "TL;DR", "FAQ",
}


def flatten_article_text(draft: Dict[str, Any]) -> str:
    parts: List[str] = [draft.get("title", ""), draft.get("tldr", "")]
    for sec in draft.get("sections", []):
        parts.append(sec.get("h2", ""))
        parts.extend(sec.get("paragraphs", []))
        parts.extend(sec.get("steps", []))
        table = sec.get("table")
        if isinstance(table, dict):
            parts.extend(table.get("headers", []))
            for row in table.get("rows", []):
                parts.extend(str(cell) for cell in row)
    for item in draft.get("faq", []):
        parts.append(item.get("question", ""))
        parts.append(item.get("answer", ""))
    parts.append(draft.get("cta_text", ""))
    return "\n".join(str(p) for p in parts if p)


def deterministic_checks(draft: Dict[str, Any]) -> List[str]:
    issues: List[str] = []
    body_text = flatten_article_text(draft)
    body_lower = body_text.lower()

    for phrase in STOP_PHRASES:
        if phrase in body_lower:
            issues.append(f"Найден запрещённый ИИ-штамп: «{phrase}»")

    emoji_count = len(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", body_text))
    if emoji_count > 3:
        issues.append(f"Слишком много эмодзи в тексте: {emoji_count} (макс. 3)")

    caps_words = set(re.findall(r"\b[A-ZА-ЯЁ]{4,}\b", body_text))
    bad_caps = [w for w in caps_words if w not in ALLOWED_CAPS]
    if len(bad_caps) >= 3:
        issues.append(f"Обнаружен избыточный CAPS LOCK: {', '.join(sorted(bad_caps)[:5])}")

    char_len = len(body_text)
    if char_len < 3000 or char_len > 7500:
        issues.append(f"Неоптимальная длина статьи: {char_len} знаков (целевой диапазон 3 500–6 500)")

    title = draft.get("title", "").strip()
    if not title or len(title) > 95:
        issues.append(f"Длина заголовка H1 вне нормы: {len(title)} знаков (цель до 70–80)")

    tldr_words = len(draft.get("tldr", "").split())
    if tldr_words < 30 or tldr_words > 80:
        issues.append(f"Длина TL;DR вне нормы AEO: {tldr_words} слов (цель 40–60 слов)")

    sections = draft.get("sections", [])
    if len(sections) < 3:
        issues.append(f"Недостаточно разделов H2: {len(sections)} (нужно минимум 3)")

    has_table_or_steps = any(
        (isinstance(s.get("table"), dict) and s["table"].get("rows")) or s.get("steps")
        for s in sections
    )
    if not has_table_or_steps:
        issues.append("Нет ни одной таблицы или нумерованного алгоритма шагов")

    faq = draft.get("faq", [])
    if not (3 <= len(faq) <= 6):
        issues.append(f"Количество вопросов FAQ вне нормы: {len(faq)} (цель 3–5)")

    if "intelligent business systems" not in body_lower and "ibs" not in body_lower:
        issues.append("В тексте отсутствует органичное упоминание Intelligent Business Systems® (IBS)")

    author = draft.get("author", {})
    if not author.get("name") or not draft.get("date_published"):
        issues.append("Отсутствуют обязательные E-E-A-T поля (author.name / date_published)")

    meta_desc = draft.get("meta_description", "").strip()
    if len(meta_desc) < 90 or len(meta_desc) > 190:
        issues.append(f"Длина meta description вне нормы: {len(meta_desc)} знаков (цель 140–160)")

    allowed_urls = {draft.get("target_url", "").strip()}
    for fact in draft.get("verified_facts", []):
        allowed_urls.update(re.findall(r"https?://[^\s\)\],]+", fact))
    found_urls = set(re.findall(r"https?://[^\s\)\],]+", body_text))
    allowed_hosts = {urlparse(u).netloc for u in allowed_urls if u.startswith("http")}
    for url in found_urls:
        if urlparse(url).netloc not in allowed_hosts:
            issues.append(f"Обнаружена неподтверждённая внешняя ссылка: {url}")

    return issues


def llm_qa_check(draft: Dict[str, Any]) -> Dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {"pass": True, "score": 0, "issues": [], "fix_instructions": "LLM QA пропущен (нет ключа)"}

    primary_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    fallback_model = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash-lite").strip()
    system_prompt = QA_PROMPT_PATH.read_text(encoding="utf-8")
    payload = {
        "verified_facts": draft.get("verified_facts", []),
        "target_url": draft.get("target_url", ""),
        "title": draft.get("title", ""),
        "meta_description": draft.get("meta_description", ""),
        "tldr": draft.get("tldr", ""),
        "sections": draft.get("sections", []),
        "faq": draft.get("faq", []),
        "cta_text": draft.get("cta_text", ""),
    }
    res, _ = call_gemini_with_retry(
        prompt=json.dumps(payload, ensure_ascii=False, indent=2),
        system_instruction=system_prompt,
        api_key=api_key,
        primary_model=primary_model,
        fallback_model=fallback_model,
        max_retries=3,
    )
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Anti-Slop и Compliance QA Gate для статей IBS")
    parser.add_argument("--draft", required=True, help="Путь к JSON-файлу черновика")
    parser.add_argument("--skip-llm", action="store_true", help="Выполнить только детерминированные проверки")
    args = parser.parse_args()

    draft_path = Path(args.draft)
    draft = load_json(draft_path)

    det_issues = deterministic_checks(draft)
    llm_result: Dict[str, Any] = {"pass": True, "score": None, "issues": [], "fix_instructions": ""}
    if not args.skip_llm:
        try:
            llm_result = llm_qa_check(draft)
        except Exception as exc:
            llm_result = {
                "pass": False,
                "score": 0,
                "issues": [f"Ошибка LLM QA проверки: {exc}"],
                "fix_instructions": "Проверить статью вручную при вычитке PR.",
            }

    all_issues = det_issues + list(llm_result.get("issues", []))
    passed = (len(det_issues) == 0) and bool(llm_result.get("pass", False))

    draft["qa_status"] = "passed" if passed else "needs_review"
    draft["qa_issues"] = all_issues
    save_json(draft_path, draft)

    report_path = draft_path.with_suffix(".qa_report.md")
    status_label = "PASSED (готов к 2-минутной вычитке)" if passed else "NEEDS_REVIEW (требуются правки)"
    lines = [
        f"## Отчёт QA Gate: {status_label}",
        f"- **Статья:** `{draft['id']}` — {draft['title']}",
        f"- **Оценка LLM QA:** {llm_result.get('score', '—')}/10",
        f"- **Детерминированных замечаний:** {len(det_issues)}",
        f"- **Замечаний LLM QA:** {len(llm_result.get('issues', []))}",
        "",
    ]
    if all_issues:
        lines.append("### Выявленные замечания")
        for issue in all_issues:
            lines.append(f"- {issue}")
        lines.append("")
    if llm_result.get("fix_instructions"):
        lines.append("### Рекомендации по правке")
        lines.append(llm_result["fix_instructions"])
        lines.append("")

    report_path.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))

    gh_output = os.getenv("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a", encoding="utf-8") as f:
            f.write(f"qa_status={draft['qa_status']}\n")
            f.write(f"qa_report_path={report_path.as_posix()}\n")

    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
