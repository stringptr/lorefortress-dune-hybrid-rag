from __future__ import annotations

import json
import re

from . import config

# direction "out": (entry)-[label]->(resolved target); "in": (target)-[label]->(entry)
CARD_RELATIONS: dict[str, tuple[str, str]] = {
    "father": ("HAS_FATHER", "out"),
    "mother": ("HAS_MOTHER", "out"),
    "grandfather": ("HAS_GRANDFATHER", "out"),
    "grandmother": ("HAS_GRANDMOTHER", "out"),
    "mentor": ("HAS_MENTOR", "out"),
    "house": ("MEMBER_OF_HOUSE", "out"),
    "allegiance": ("MEMBER_OF_HOUSE", "out"),
    "enemy": ("HAS_ENEMY", "out"),
    "historical enemy": ("HAS_ENEMY", "out"),
    "homeworld": ("LOCATED_IN", "out"),
    "original homeworld": ("LOCATED_IN", "out"),
    "later seat": ("LOCATED_IN", "out"),
    "capital": ("LOCATED_IN", "out"),
    "place": ("LOCATED_IN", "out"),
    "system": ("PART_OF_SYSTEM", "out"),
    "rulers": ("RULED", "in"),
    "notable rulers": ("RULED", "in"),
    "founder": ("FOUNDED", "out"),
    "leader": ("LED", "out"),
    "species": ("HAS_SPECIES", "out"),
}

LLM_RELATIONS = sorted({label for label, _ in CARD_RELATIONS.values()} | {
    "ALLY_OF",
    "CHILD_OF",
    "SIBLING_OF",
    "KILLED_BY",
    "PARTICIPATED_IN",
    "OCCURRED_AT",
})

# Card keys whose values are commonly lists rather than one entity.
LIST_KEYS = {"rulers", "notable rulers", "satellites", "resource", "notable members", "members"}

_PAREN_RE = re.compile(r"\([^)]*\)")


def normalize(text: str) -> str:
    text = _PAREN_RE.sub(" ", text or "")
    text = text.lower().replace("’", "'")
    text = re.sub(r"[^a-z0-9' ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def load_aliases(path=None) -> dict[str, str]:
    """Raw alias -> canonical entry_id, from gold/aliases.json (empty if missing)."""
    path = config.GOLD / "aliases.json" if path is None else path
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def alias_index(aliases: dict[str, str]) -> dict[str, str]:
    return {normalize(alias): canonical for alias, canonical in aliases.items()}


def build_index(entries: list[dict], aliases: dict[str, str] | None = None) -> dict[str, str]:
    """Map normalized titles, slugs, card aliases, and manual aliases to entry_id."""
    if aliases is None:
        aliases = load_aliases()
    index: dict[str, str] = {}
    for entry in entries:
        keys = [entry["title"], entry["entry_id"].replace("-", " ")]
        for fact in entry.get("facts", []):
            if normalize(fact["key"]) in {"other names", "aliases", "also known as"}:
                keys.extend(part for part in re.split(r"[,;]", fact["value"]))
        for key in keys:
            norm = normalize(key)
            if norm and norm not in index:
                index[norm] = entry["entry_id"]
    for norm, canonical in alias_index(aliases).items():
        if norm and norm not in index:
            index[norm] = canonical
    return index


def candidates(value: str, key: str) -> list[str]:
    parts = [value]
    if normalize(key) in LIST_KEYS or "," in value or " and " in value:
        parts = re.split(r",| and ", value)
    return [p.strip(" .;") for p in parts if p.strip(" .;")]


def card_relations(entry: dict, index: dict[str, str]) -> list[dict]:
    edges: list[dict] = []
    for fact in entry.get("facts", []):
        mapping = CARD_RELATIONS.get(normalize(fact["key"]))
        if not mapping:
            continue
        label, direction = mapping
        for candidate in candidates(fact["value"], fact["key"]):
            target = index.get(normalize(candidate))
            if not target or target == entry["entry_id"]:
                continue
            source, dest = (
                (entry["entry_id"], target) if direction == "out" else (target, entry["entry_id"])
            )
            edges.append(
                {
                    "source": source,
                    "target": dest,
                    "label": label,
                    "kind": "card",
                    "key": fact["key"],
                    "value": fact["value"],
                }
            )
    return edges


def resolution_report(entries: list[dict], index: dict[str, str]) -> dict:
    mapped = total = 0
    unresolved: dict[str, int] = {}
    for entry in entries:
        for fact in entry.get("facts", []):
            if normalize(fact["key"]) not in CARD_RELATIONS:
                continue
            for candidate in candidates(fact["value"], fact["key"]):
                total += 1
                if normalize(candidate) in index:
                    mapped += 1
                else:
                    unresolved[candidate] = unresolved.get(candidate, 0) + 1
    return {
        "relation_candidates": total,
        "resolved": mapped,
        "resolution_rate": round(mapped / total, 3) if total else 0,
        "top_unresolved": sorted(unresolved.items(), key=lambda kv: -kv[1])[:15],
    }
