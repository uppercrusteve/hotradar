from __future__ import annotations

import csv
import hashlib
import html
import json
import shutil
from pathlib import Path

DISCLAIMER = (
    "数据由第三方公开热榜接口采集，按“现状”提供，平台可能调整接口或排序；"
    "本产品为加工后的聚合指数，不构成投资建议。"
)


def _dir(root: Path, date: str) -> Path:
    d = root / date
    d.mkdir(parents=True, exist_ok=True)
    return d


def _base_meta(cfg, date: str, run_id: str, generated_at: str) -> dict:
    return {
        "product": cfg.product["name"],
        "vendor": cfg.product["vendor"],
        "schema_version": cfg.product["schema_version"],
        "date": date,
        "run_id": run_id,
        "generated_at": generated_at,
        "license": cfg.product["license"],
        "sources": list(cfg.enabled_sources().keys()),
        "source_notes": "公开热榜接口，采集时间见 fetched_at",
        "disclaimer": DISCLAIMER,
    }


def _public_topic(t: dict, with_history: bool = True) -> dict:
    out = {
        "topic_id": t["topic_id"],
        "title": t["title"],
        "heat_index": t["heat_index"],
        "platform_count": t["platform_count"],
        "best_rank": t["best_rank"],
        "total_hot": t["total_hot"],
        "rank_delta": t["rank_delta"],
        "hot_delta": t["hot_delta"],
        "is_new": t["is_new"],
        "platforms": t["platforms"],
    }
    if with_history:
        out["history_7d"] = t["history_7d"]
    return out


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_products(
    cfg,
    date: str,
    run_id: str,
    generated_at: str,
    items: list[dict],
    topics: list[dict],
    summary: dict,
) -> Path:
    out = _dir(cfg.output_dir, date)
    meta = _base_meta(cfg, date, run_id, generated_at)
    meta.update(
        {
            "record_count": len(items),
            "topic_count": len(topics),
            "summary": summary,
        }
    )

    free_n = int(cfg.api["free_preview"])
    preview = {
        "meta": {**meta, "tier": "free_preview", "preview_size": free_n},
        "topics": [_public_topic(t, False) for t in topics[:free_n]],
    }
    dataset = {
        "meta": {**meta, "tier": "full"},
        "topics": [_public_topic(t) for t in topics],
    }
    _write_json(out / "preview.json", preview)
    _write_json(out / "dataset.json", dataset)

    with (out / "topics.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "topic_id",
                "rank",
                "heat_index",
                "title",
                "platform_count",
                "sources",
                "best_rank",
                "total_hot",
                "rank_delta",
                "hot_delta",
                "is_new",
            ]
        )
        for i, t in enumerate(topics, 1):
            w.writerow(
                [
                    t["topic_id"],
                    i,
                    t["heat_index"],
                    t["title"],
                    t["platform_count"],
                    "|".join(p["source"] for p in t["platforms"]),
                    t["best_rank"],
                    t["total_hot"],
                    t["rank_delta"],
                    t["hot_delta"],
                    int(t["is_new"]),
                ]
            )

    (out / "report.md").write_text(_markdown(meta, topics, summary), encoding="utf-8")
    (out / "report.html").write_text(_html(meta, topics, summary), encoding="utf-8")

    _write_json(out / "meta.json", meta)

    checks = {}
    for name in (
        "preview.json",
        "dataset.json",
        "topics.csv",
        "report.md",
        "report.html",
        "meta.json",
    ):
        checks[name] = hashlib.sha256((out / name).read_bytes()).hexdigest()
    (out / "checksums.sha256").write_text(
        "\n".join(f"{v}  {k}" for k, v in checks.items()) + "\n", encoding="utf-8"
    )

    latest = cfg.output_dir / "latest"
    if latest.exists():
        shutil.rmtree(latest)
    shutil.copytree(out, latest)
    return out


def _arrow(t: dict) -> str:
    if t["rank_delta"] is None:
        return "🆕"
    if t["rank_delta"] > 0:
        return f"↑{t['rank_delta']}"
    if t["rank_delta"] < 0:
        return f"↓{abs(t['rank_delta'])}"
    return "—"


def _markdown(meta: dict, topics: list[dict], summary: dict) -> str:
    lines = [
        f"# {meta['product']} · {meta['date']}",
        "",
        f"> {meta['disclaimer']}",
        "",
        f"- 话题数：{summary['topics']}｜条目数：{summary['items']}｜跨平台共振：{summary['cross_platform_topics']}",
        f"- 生成时间：{meta['generated_at']}｜run_id：`{meta['run_id']}`",
        "",
        "## 综合热度 TOP 20",
        "",
        "| # | 话题 | 热度 | 平台数 | 排名变化 | 7日出现 |",
        "|---|---|---|---|---|---|",
    ]
    for i, t in enumerate(topics[:20], 1):
        spark = "".join("▁▂▃▄▅▆▇█"[min(7, c)] for c in t["history_7d"][-7:]) or "·"
        lines.append(
            f"| {i} | {t['title']} | {t['heat_index']} | {t['platform_count']} | {_arrow(t)} | {spark} |"
        )
    movers = [t for t in topics if t["rank_delta"] and t["rank_delta"] > 0][:10]
    fresh = [t for t in topics if t["is_new"]][:10]
    if movers:
        lines += ["", "## 上升最快", ""]
        lines += [
            f"- ↑{t['rank_delta']} {t['title']}（热度 {t['heat_index']}）"
            for t in movers
        ]
    if fresh:
        lines += ["", "## 新上榜", ""]
        lines += [f"- {t['title']}（热度 {t['heat_index']}）" for t in fresh]
    for src in summary["sources"]:
        group = [
            t for t in topics if src["source"] in {p["source"] for p in t["platforms"]}
        ]
        lines += ["", f"## {src['source_label']} TOP 10", ""]
        lines += [
            f"{i}. {t['title']}（{t['heat_index']}）"
            for i, t in enumerate(group[:10], 1)
        ] or ["（无数据）"]
    return "\n".join(lines) + "\n"


_CSS = """
*{box-sizing:border-box}body{margin:0;background:#0f1115;color:#e8eaee;
font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif}
.wrap{max-width:960px;margin:0 auto;padding:40px 20px 80px}
h1{font-size:26px;margin:0 0 8px}h2{font-size:17px;margin:36px 0 12px;color:#9fb3c8}
.meta{color:#7d8896;font-size:13px;border-bottom:1px solid #232a35;padding-bottom:16px}
.kpis{display:flex;gap:12px;margin:20px 0}
.kpi{flex:1;background:#161b23;border:1px solid #232a35;border-radius:10px;padding:14px}
.kpi b{display:block;font-size:24px;color:#5ad1a5}
.kpi span{font-size:12px;color:#7d8896}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{text-align:left;padding:9px 8px;border-bottom:1px solid #1d232c;vertical-align:top}
th{color:#7d8896;font-weight:500;font-size:12px}
td.n{color:#5ad1a5;font-variant-numeric:tabular-nums}
.up{color:#ff6b6b}.new{color:#ffd166}
.badge{display:inline-block;font-size:11px;color:#9fb3c8;background:#1c232d;
border-radius:5px;padding:1px 6px;margin:1px 3px 1px 0}
.spark{color:#4f7cff;letter-spacing:1px}
footer{margin-top:48px;padding-top:16px;border-top:1px solid #232a35;color:#5f6a78;font-size:12px}
"""


def _html(meta: dict, topics: list[dict], summary: dict) -> str:
    def esc(v) -> str:
        return html.escape(str(v))

    rows = []
    for i, t in enumerate(topics[:20], 1):
        badges = "".join(
            f'<span class="badge">{esc(p["source_label"])} #{p["rank"]}</span>'
            for p in t["platforms"]
        )
        spark = "".join("▁▂▃▄▅▆▇█"[min(7, c)] for c in t["history_7d"][-7:]) or "·"
        arrow = _arrow(t)
        cls = "new" if t["is_new"] else "up" if (t["rank_delta"] or 0) > 0 else ""
        rows.append(
            f"<tr><td>{i}</td><td><b>{esc(t['title'])}</b><br>{badges}</td>"
            f"<td class='n'>{t['heat_index']}</td><td>{t['platform_count']}</td>"
            f"<td class='{cls}'>{esc(arrow)}</td><td class='spark'>{spark}</td></tr>"
        )
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(meta["product"])} {esc(meta["date"])}</title><style>{_CSS}</style></head>
<body><div class="wrap">
<h1>{esc(meta["product"])} · {esc(meta["date"])}</h1>
<div class="meta">生成于 {esc(meta["generated_at"])} ｜ run_id {esc(meta["run_id"])} ｜ {esc(meta["license"])}</div>
<div class="kpis">
<div class="kpi"><b>{summary["topics"]}</b><span>话题</span></div>
<div class="kpi"><b>{summary["items"]}</b><span>原始条目</span></div>
<div class="kpi"><b>{summary["cross_platform_topics"]}</b><span>跨平台共振</span></div>
</div>
<h2>综合热度 TOP 20</h2>
<table><thead><tr><th>#</th><th>话题</th><th>热度</th><th>平台</th><th>变化</th><th>7日</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>
<footer>{esc(meta["disclaimer"])}<br>{esc(meta["vendor"])}</footer>
</div></body></html>"""
