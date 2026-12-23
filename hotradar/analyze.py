from __future__ import annotations

import hashlib

from .normalize import topic_key

CROSS_THRESHOLD = 0.6
MIN_FUZZY_LEN = 6


def _grams(key: str) -> set[str]:
    return {key[i : i + 2] for i in range(len(key) - 1)} or {key}


def _similar(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) < MIN_FUZZY_LEN:
        return False
    if a in b or b in a:
        return True
    ga, gb = _grams(a), _grams(b)
    return len(ga & gb) / max(1, len(ga | gb)) >= CROSS_THRESHOLD


def _topic_id(key: str) -> str:
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


class _Cluster:
    __slots__ = ("key", "items", "platforms")

    def __init__(self, key: str, item: dict):
        self.key = key
        self.items: list[dict] = [item]
        self.platforms: dict[str, dict] = {item["source"]: item}

    def add(self, item: dict) -> None:
        self.items.append(item)
        prev = self.platforms.get(item["source"])
        if prev is None or item["rank"] < prev["rank"]:
            self.platforms[item["source"]] = item


def _find_cluster(clusters: list[_Cluster], key: str) -> _Cluster | None:
    for c in clusters:
        if _similar(c.key, key):
            return c
    return None


def build_topics(
    items: list[dict],
    prev: dict[str, dict],
    *,
    source_weights: dict[str, float],
    history_fn,
    dataset_limit: int,
) -> tuple[list[dict], dict]:
    by_source_max: dict[str, int] = {}
    for it in items:
        if it.get("hot_value"):
            by_source_max[it["source"]] = max(
                by_source_max.get(it["source"], 1), it["hot_value"]
            )

    ordered = sorted(items, key=lambda x: (-(x.get("hot_value") or 0), x["rank"]))
    clusters: list[_Cluster] = []
    for it in ordered:
        key = it["topic_key"]
        cluster = _find_cluster(clusters, key)
        if cluster is None:
            clusters.append(_Cluster(key, it))
        else:
            cluster.add(it)

    topics: list[dict] = []
    for c in clusters:
        rep = max(c.items, key=lambda x: len(x["title"]))
        key = topic_key(rep["title"]) or c.key
        platforms = []
        norm_scores = []
        for source, it in c.platforms.items():
            mx = by_source_max.get(source) or 1
            norm = (
                (it["hot_value"] / mx)
                if it.get("hot_value")
                else max(0.1, (60 - it["rank"]) / 60)
            )
            weight = float(source_weights.get(source, 1.0))
            norm_scores.append((norm, weight))
            platforms.append(
                {
                    "source": source,
                    "source_label": it["source_label"],
                    "rank": it["rank"],
                    "hot_value": it.get("hot_value"),
                    "url": it.get("url", ""),
                    "label": it.get("label", ""),
                }
            )

        weight_sum = sum(w for _, w in norm_scores) or 1.0
        base = sum(n * w for n, w in norm_scores) / weight_sum * 100 * 0.7
        cross_bonus = min(30.0, 12.0 * (len(platforms) - 1))
        heat = round(min(100.0, base + cross_bonus), 1)

        prev_hit = prev.get(key)
        if prev_hit is None:
            for pkey, pval in prev.items():
                if _similar(pkey, key):
                    prev_hit = pval
                    break
        best_rank = min(p["rank"] for p in platforms)
        rank_delta = (prev_hit["rank"] - best_rank) if prev_hit else None
        hot_best = max((p["hot_value"] or 0) for p in platforms)
        hot_delta = (hot_best - (prev_hit.get("hot_value") or 0)) if prev_hit else None

        topics.append(
            {
                "topic_id": _topic_id(key),
                "topic_key": key,
                "title": rep["title"],
                "platforms": sorted(platforms, key=lambda p: p["rank"]),
                "platform_count": len(platforms),
                "heat_index": heat,
                "best_rank": best_rank,
                "total_hot": sum(p["hot_value"] or 0 for p in platforms),
                "label": rep.get("label", ""),
                "rank_delta": rank_delta,
                "hot_delta": hot_delta,
                "is_new": prev_hit is None,
                "history_7d": history_fn(key, 7),
            }
        )

    topics.sort(key=lambda t: (-t["heat_index"], t["best_rank"]))

    per_source = {}
    for it in items:
        s = per_source.setdefault(
            it["source"],
            {
                "source": it["source"],
                "source_label": it["source_label"],
                "items": 0,
                "hot_total": 0,
            },
        )
        s["items"] += 1
        s["hot_total"] += it.get("hot_value") or 0

    summary = {
        "items": len(items),
        "topics": len(topics),
        "cross_platform_topics": sum(1 for t in topics if t["platform_count"] > 1),
        "sources": sorted(per_source.values(), key=lambda s: -s["hot_total"]),
    }
    return topics[:dataset_limit], summary
