from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import config, progress

ENTRY_RE = re.compile(r"^https://www\.lorefortress\.com/dune/[^/]+$")


def entry_urls(sitemap_xml: str) -> list[str]:
    urls = re.findall(r"<loc>([^<]+)</loc>", sitemap_xml)
    return sorted({u for u in urls if ENTRY_RE.match(u)})


def slug_of(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = config.USER_AGENT
    return s


def _get(session: requests.Session, url: str, tries: int = 3) -> requests.Response:
    for attempt in range(1, tries + 1):
        try:
            r = session.get(url, timeout=30)
            r.raise_for_status()
            return r
        except requests.RequestException:
            if attempt == tries:
                raise
            time.sleep(2 ** attempt)
    raise AssertionError("unreachable")


def scrape(limit: int | None = None, delay: float = 0.3) -> dict:
    config.RAW.mkdir(parents=True, exist_ok=True)
    session = _session()

    sitemap_path = config.RAW / "sitemap.xml"
    if sitemap_path.exists():
        progress.log("scrape: using cached sitemap.xml")
        sitemap_xml = sitemap_path.read_text(encoding="utf-8")
    else:
        progress.log("scrape: fetching sitemap.xml")
        sitemap_xml = _get(session, f"{config.SITE}/sitemap.xml").text
        sitemap_path.write_text(sitemap_xml, encoding="utf-8")

    urls = entry_urls(sitemap_xml)
    if limit:
        urls = urls[:limit]
    progress.log(f"scrape: {len(urls)} entry pages")

    manifest: dict[str, dict] = {}
    fetched = skipped = 0
    tracker = progress.bar(urls, len(urls), "scrape")
    for url in tracker:
        slug = slug_of(url)
        path = config.RAW / f"{slug}.html"
        if path.exists() and path.stat().st_size > 0:
            skipped += 1
        else:
            r = _get(session, url)
            path.write_bytes(r.content)
            fetched += 1
            time.sleep(delay)
        tracker.set_postfix(fetched=fetched, skipped=skipped)
        body = path.read_bytes()
        manifest[slug] = {
            "slug": slug,
            "url": url,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sha256": hashlib.sha256(body).hexdigest(),
            "bytes": len(body),
        }

    manifest_path = config.RAW / "manifest.json"
    existing = {}
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
    existing.update(manifest)
    manifest_path.write_text(json.dumps(existing, indent=1, sort_keys=True), encoding="utf-8")

    return {"entries": len(urls), "fetched": fetched, "skipped": skipped, "manifest": str(manifest_path)}
