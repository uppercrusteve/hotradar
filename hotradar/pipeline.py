from __future__ import annotations

import json
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

from .analyze import build_topics
from .normalize import normalize_rows
from .publish import write_products
from .sources import SOURCES, fetch_source
from .store import Store


def run_pipeline(cfg, *, date: str | None = None, quiet: bool = False) -> dict:
    now = cfg.now()
    date = date or now.strftime("%Y-%m-%d")
    run_id = uuid.uuid4().hex[:12]
    started = now.isoformat()
    store = Store(cfg.db_path)
    store.begin_run(run_id, date, started)

    def log(*args):
        if not quiet:
            print(*args)

    enabled = cfg.enabled_sources()
    results: dict[str, list[dict]] = {}
    errors: dict[str, str] = {}

    def work(name: str):
        try:
            return name, fetch_source(name, cfg)
        except Exception as exc:  # 单源失败不阻断整体
            return name, exc

    try:
        with ThreadPoolExecutor(max_workers=min(4, max(1, len(enabled)))) as pool:
            for name, payload in pool.map(work, list(enabled)):
                if isinstance(payload, Exception):
                    errors[name] = f"{type(payload).__name__}: {payload}"
                    log(f"[warn] {name} 抓取失败: {errors[name]}")
                    continue
                store.save_raw(run_id, name, now.isoformat(), payload)
                results[name] = payload
                log(f"[ok] {name}: {len(payload)} 条原始记录")

        if not results:
            raise RuntimeError(
                "全部数据源失败: " + json.dumps(errors, ensure_ascii=False)
            )

        fetched_at = cfg.now().isoformat()
        items: list[dict] = []
        for name, rows in results.items():
            items.extend(
                normalize_rows(
                    name,
                    SOURCES[name].label,
                    rows,
                    limit=cfg.top_n_per_source,
                    fetched_at=fetched_at,
                    date=date,
                )
            )
        store.save_items(run_id, items)

        prev_date, prev = store.previous_snapshot(date)
        topics, summary = build_topics(
            items,
            prev,
            source_weights={k: v.get("weight", 1.0) for k, v in cfg.sources.items()},
            history_fn=lambda key, days: store.topic_history(key, date, days),
            dataset_limit=max(200, cfg.max_report_topics),
        )
        summary["prev_date"] = prev_date
        summary["errors"] = errors

        out_dir = write_products(
            cfg,
            date,
            run_id,
            cfg.now().isoformat(),
            items,
            topics,
            summary,
        )
        store.cleanup(cfg.retention_days, date)
        status = "partial" if errors else "ok"
        store.finish_run(
            run_id,
            status,
            cfg.now().isoformat(),
            json.dumps(errors, ensure_ascii=False),
        )
        log(f"[done] {out_dir}  topics={len(topics)} status={status}")
        return {
            "status": status,
            "run_id": run_id,
            "date": date,
            "items": len(items),
            "topics": len(topics),
            "errors": errors,
            "output": str(out_dir),
        }
    except Exception as exc:
        store.finish_run(
            run_id,
            "failed",
            cfg.now().isoformat(),
            traceback.format_exc(limit=3),
        )
        raise
    finally:
        store.close()
