from __future__ import annotations

import hashlib
import re
import unicodedata

_WS = re.compile(r"\s+")
_KEEP = re.compile(r"[^0-9a-z一-鿿]+")


def clean_title(raw: str) -> str:
    text = unicodedata.normalize("NFKC", str(raw or ""))
    text = text.replace("​", "").strip()
    text = text.strip("#＃").strip()
    return _WS.sub(" ", text)


def topic_key(title: str) -> str:
    """跨平台聚类与历史追踪用的稳定键。"""
    return _KEEP.sub("", clean_title(title).lower())


def item_id(source: str, key: str) -> str:
    return hashlib.sha1(f"{source}|{key}".encode("utf-8")).hexdigest()[:16]


def to_int(value) -> int | None:
    try:
        n = int(float(value))
        return n if n >= 0 else None
    except (TypeError, ValueError):
        return None


def normalize_rows(
    source: str,
    label: str,
    rows: list[dict],
    *,
    limit: int,
    fetched_at: str,
    date: str,
) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        if row.get("is_ad"):
            continue
        title = clean_title(row.get("title", ""))
        if not (2 <= len(title) <= 80):
            continue
        key = topic_key(title)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "item_id": item_id(source, key),
                "source": source,
                "source_label": label,
                "rank": len(out) + 1,
                "title": title,
                "topic_key": key,
                "hot_value": to_int(row.get("hot_value")),
                "url": row.get("url") or "",
                "label": clean_title(row.get("label", "")),
                "is_top": row.get("label") == "置顶",
                "fetched_at": fetched_at,
                "date": date,
            }
        )
        if len(out) >= limit:
            break
    return out
