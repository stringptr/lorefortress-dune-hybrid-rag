from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from . import config, progress

ENTRY_HREF_RE = re.compile(r"^/dune/([^/#?]+)$")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _ld_objects(soup: BeautifulSoup) -> list[dict]:
    objects: list[dict] = []
    for tag in soup.find_all("script", type="application/ld+json"):
        raw = tag.string or tag.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            if "@graph" in item:
                objects.extend(o for o in item["@graph"] if isinstance(o, dict))
            else:
                objects.append(item)
    return objects


def _article_ld(soup: BeautifulSoup) -> dict | None:
    for obj in _ld_objects(soup):
        if obj.get("@type") == "Article":
            return obj
    return None


def _entry_links(scope, current: str) -> list[str]:
    if scope is None:
        return []
    seen: list[str] = []
    for a in scope.find_all("a", href=True):
        m = ENTRY_HREF_RE.match(urlparse(a["href"]).path)
        if m and m.group(1) != current and m.group(1) not in seen:
            seen.append(m.group(1))
    return seen


def _section_by_heading(article, needle: str):
    for section in article.find_all("section"):
        h2 = section.find("h2")
        if h2 and needle in _clean(h2.get_text(" ")):
            return section
    return None


def _text_of(node) -> str:
    return _clean(node.get_text(" ")) if node else ""


def parse_entry(path: Path) -> dict:
    slug = path.stem
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "lxml")
    article = soup.find("article")
    ld = _article_ld(soup) or {}

    h1 = article.find("h1") if article else None
    title = _clean(h1.get_text(" ")) if h1 else (ld.get("headline") or slug)

    subtitle = None
    if h1:
        for sibling in h1.find_next_siblings("p", limit=3):
            classes = sibling.get("class") or []
            if "lf-lead" in classes:
                break
            if any("italic" in c for c in classes):
                subtitle = _text_of(sibling)
                break

    lead_node = article.select_one("p.lf-lead") if article else None
    lead = _text_of(lead_node)

    author = None
    author_link = article.select_one('a[href^="/authors/"]') if article else None
    if author_link:
        author = _clean(author_link.get_text(" ")) or author_link["href"].rsplit("/", 1)[-1]

    about = ld.get("about") or {}
    facts = [
        {"key": _clean(p.get("name", "")), "value": _clean(str(p.get("value", "")))}
        for p in (about.get("additionalProperty") or [])
        if p.get("name") and p.get("value")
    ]

    sections: list[dict] = []
    tldr = None
    prose = article.select_one(".prose-article") if article else None
    if prose:
        current = None
        for child in prose.find_all(recursive=False):
            if child.name == "aside" and _clean(child.get_text(" ")).upper().startswith("TL;DR"):
                tldr = _clean(child.get_text(" "))
                continue
            if child.name == "h2":
                heading = _clean(child.get_text(" ")).rstrip("#").strip()
                current = {"heading": heading, "text": ""}
                sections.append(current)
            elif child.name in {"p", "ul", "ol", "blockquote"}:
                text = _text_of(child)
                if not text:
                    continue
                if current is None:
                    current = {"heading": "intro", "text": ""}
                    sections.append(current)
                current["text"] = f"{current['text']}\n{text}".strip()

    faq: list[dict] = []
    faq_section = _section_by_heading(article, "Frequently asked questions") if article else None
    if faq_section:
        for row in faq_section.select("dl > div"):
            q = _text_of(row.find("dt"))
            a = _text_of(row.find("dd"))
            if q and a:
                faq.append({"question": q, "answer": a})

    sources: list[dict] = []
    for c in ld.get("citation") or []:
        if isinstance(c, dict) and c.get("name"):
            sources.append({"name": _clean(c["name"]), "description": _clean(c.get("description", ""))})

    followed = _entry_links(_section_by_heading(article, "Followed from this entry"), slug) if article else []
    mentioned = _entry_links(_section_by_heading(article, "Mentioned in"), slug) if article else []
    prose_links = _entry_links(prose, slug) if prose else []

    body_parts = [lead, tldr] + [f"{s['heading']}\n{s['text']}" for s in sections if s["text"]]
    body_parts += [f"{f['question']}\n{f['answer']}" for f in faq]
    body_text = "\n\n".join(p for p in body_parts if p)

    sections_json = ld.get("articleSection") or []
    categories = [_clean(c) for c in ([sections_json] if isinstance(sections_json, str) else sections_json)]

    return {
        "entry_id": slug,
        "url": ld.get("mainEntityOfPage", {}).get("@id", f"{config.SITE}/dune/{slug}")
        if isinstance(ld.get("mainEntityOfPage"), dict)
        else f"{config.SITE}/dune/{slug}",
        "title": title,
        "subtitle": subtitle,
        "description": _clean(ld.get("description", "")) or lead,
        "lead": lead,
        "tldr": tldr,
        "author": author,
        "published": ld.get("datePublished"),
        "modified": ld.get("dateModified"),
        "categories": categories,
        "facts": facts,
        "has_card": bool(facts),
        "sources": sources,
        "faq": faq,
        "sections": sections,
        "prose_links": prose_links,
        "followed_from": followed,
        "mentioned_in": mentioned,
        "body_text": body_text,
        "word_count": len(body_text.split()),
    }


def parse_all(limit: int | None = None) -> dict:
    config.PARSED.mkdir(parents=True, exist_ok=True)
    paths = sorted(config.RAW.glob("*.html"), key=lambda p: p.stem)
    if limit:
        paths = paths[:limit]

    records: list[dict] = []
    failures: list[str] = []
    key_counts: Counter[str] = Counter()
    tracker = progress.bar(paths, len(paths), "parse")
    for path in tracker:
        try:
            record = parse_entry(path)
        except Exception as exc:  # noqa: BLE001 - report and continue the batch
            failures.append(f"{path.name}: {exc}")
            tracker.set_postfix(failed=len(failures))
            continue
        records.append(record)
        key_counts.update(f["key"] for f in record["facts"])

    progress.log(f"parse: writing {len(records)} entries to {config.PARSED / 'entries.jsonl'}")

    out = config.PARSED / "entries.jsonl"
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")

    with (config.PARSED / "card_keys.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["key", "count"])
        writer.writerows(key_counts.most_common())

    with_card = sum(1 for r in records if r["has_card"])
    with_body = sum(1 for r in records if r["word_count"] >= 50)
    return {
        "parsed": len(records),
        "failed": len(failures),
        "failures": failures[:10],
        "with_card": with_card,
        "card_coverage": round(with_card / len(records), 3) if records else 0,
        "with_body": with_body,
        "body_coverage": round(with_body / len(records), 3) if records else 0,
        "distinct_card_keys": len(key_counts),
        "output": str(out),
    }


def load_entries(limit: int | None = None) -> list[dict]:
    path = config.PARSED / "entries.jsonl"
    if not path.exists():
        raise SystemExit("no parsed entries; run `hybridrag parse` first")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return rows[:limit] if limit else rows


def chunk_text(text: str, target: int = 1000, overlap: int = 0) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    pending = False

    def flush() -> None:
        nonlocal current, pending
        if pending and current.strip():
            chunks.append(current.strip())
        current = current[-overlap:] if overlap > 0 else ""
        pending = False

    for para in paragraphs:
        if len(para) > target * 1.5:
            for sentence in re.split(r"(?<=[.!?])\s+", para):
                if len(current) + len(sentence) + 1 > target and pending:
                    flush()
                current = f"{current} {sentence}".strip()
                pending = True
            continue
        if len(current) + len(para) + 2 > target and pending:
            flush()
        current = f"{current}\n\n{para}".strip()
        pending = True
    flush()
    return [c for c in chunks if c]
