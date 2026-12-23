from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import timedelta

from .config import DEFAULT_CONFIG, load_config
from .pipeline import run_pipeline
from .serve import serve
from .store import Store


def _sleep_until(cfg, hh: int, mm: int) -> None:
    while True:
        now = cfg.now()
        target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        remaining = (target - now).total_seconds()
        print(
            f"[daemon] 下次运行 {target.isoformat()}（{remaining / 3600:.1f} 小时后）"
        )
        while remaining > 0:
            time.sleep(min(60, remaining))
            remaining = (target - cfg.now()).total_seconds()


def cmd_daemon(cfg) -> int:
    hh, mm = cfg.parse_schedule()
    print(f"[daemon] 已启动，每日 {cfg.schedule}（{cfg.timezone}）产出，Ctrl+C 退出")
    while True:
        try:
            _sleep_until(cfg, hh, mm)
            result = run_pipeline(cfg)
            print("[daemon] 完成", json.dumps(result, ensure_ascii=False))
        except KeyboardInterrupt:
            print("\n[daemon] 退出")
            return 0
        except Exception as exc:
            print(f"[daemon] 本轮失败: {type(exc).__name__}: {exc}", file=sys.stderr)
            time.sleep(300)


def cmd_status(cfg) -> int:
    store = Store(cfg.db_path)
    try:
        runs = [
            dict(r)
            for r in store.conn.execute(
                "SELECT run_id,date,status,started_at,finished_at FROM runs ORDER BY started_at DESC LIMIT 10"
            ).fetchall()
        ]
        counts = dict(
            store.conn.execute(
                "SELECT date, COUNT(*) c FROM items GROUP BY date ORDER BY date DESC LIMIT 10"
            ).fetchall()
        )
        print(
            json.dumps(
                {"db": str(cfg.db_path), "recent_runs": runs, "items_by_date": counts},
                ensure_ascii=False,
                indent=2,
            )
        )
    finally:
        store.close()
    return 0


def cmd_add_key(cfg, key: str) -> int:
    raw = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    keys = raw.setdefault("api_keys", [])
    if key not in keys:
        keys.append(key)
    DEFAULT_CONFIG.write_text(
        json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"已添加 API key（共 {len(keys)} 个）")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hotradar", description="全网热榜数据产品流水线")
    p.add_argument("--config", help="配置文件路径")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="立即执行一次采集与产出")
    r.add_argument("--date", help="覆盖产出日期 YYYY-MM-DD")
    r.add_argument("--quiet", action="store_true")

    sub.add_parser("daemon", help="常驻，按 config.schedule 每日执行")
    sub.add_parser("serve", help="启动只读 API（免费预览 + key 全量）")
    sub.add_parser("status", help="查看运行状态")
    k = sub.add_parser("add-key", help="添加付费 API key")
    k.add_argument("key")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    cfg.data_dir.mkdir(parents=True, exist_ok=True)

    if args.cmd == "run":
        result = run_pipeline(cfg, date=args.date, quiet=args.quiet)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] in ("ok", "partial") else 1
    if args.cmd == "daemon":
        return cmd_daemon(cfg)
    if args.cmd == "serve":
        serve(cfg)
        return 0
    if args.cmd == "status":
        return cmd_status(cfg)
    if args.cmd == "add-key":
        return cmd_add_key(cfg, args.key)
    return 1
