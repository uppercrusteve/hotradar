from __future__ import annotations

import copy
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.json"

DEFAULTS = {
    "timezone": "Asia/Shanghai",
    "schedule": "08:30",
    "top_n_per_source": 50,
    "max_report_topics": 40,
    "retention_days": 120,
    "output_dir": "out",
    "data_dir": "data",
    "fetch": {"timeout_seconds": 20, "retries": 3, "proxy": ""},
    "api": {
        "host": "127.0.0.1",
        "port": 8787,
        "free_preview": 10,
        "rate_limit_per_min": 60,
    },
    "sources": {},
    "llm": {
        "enabled": False,
        "base_url": "https://api.moonshot.cn/v1",
        "model": "kimi-k2.6",
        "api_key": "",
        "max_topics": 15,
        "timeout_seconds": 90,
    },
    "product": {
        "name": "HotRadar 全网热榜指数",
        "vendor": "YOUR_NAME",
        "license": "商业授权",
        "schema_version": "1.0.0",
    },
    "api_keys": [],
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    def __init__(self, raw: dict):
        self.raw = raw
        self.root = ROOT
        self.output_dir = self._path(raw["output_dir"])
        self.data_dir = self._path(raw["data_dir"])
        self.db_path = self.data_dir / "hotradar.sqlite3"
        self.fetch = raw["fetch"]
        self.api = raw["api"]
        self.sources = raw["sources"]
        self.llm = raw["llm"]
        self.product = raw["product"]
        self.llm["api_key"] = (
            os.environ.get("HOTRADAR_LLM_KEY") or self.llm.get("api_key") or ""
        )
        self.api_keys = set(raw.get("api_keys") or [])
        env_key = os.environ.get("HOTRADAR_API_KEY")
        if env_key:
            self.api_keys.add(env_key)
        self.fetch["proxy"] = (
            os.environ.get("HOTRADAR_PROXY") or self.fetch.get("proxy") or ""
        )
        self.schedule = raw["schedule"]
        self.timezone = raw["timezone"]
        self.top_n_per_source = int(raw["top_n_per_source"])
        self.max_report_topics = int(raw["max_report_topics"])
        self.retention_days = int(raw["retention_days"])

    def _path(self, value: str) -> Path:
        p = Path(value)
        return p if p.is_absolute() else self.root / p

    def enabled_sources(self) -> dict:
        return {k: v for k, v in self.sources.items() if v.get("enabled", True)}

    def now(self) -> datetime:
        try:
            from zoneinfo import ZoneInfo

            tz = ZoneInfo(self.timezone)
        except Exception:
            tz = timezone(timedelta(hours=8))
        return datetime.now(tz)

    def parse_schedule(self) -> tuple[int, int]:
        hh, mm = self.schedule.split(":")
        hh, mm = int(hh), int(mm)
        if not (0 <= hh < 24 and 0 <= mm < 60):
            raise ValueError(f"非法 schedule: {self.schedule}")
        return hh, mm


def load_config(path: str | None = None) -> Config:
    cfg_path = Path(path or os.environ.get("HOTRADAR_CONFIG") or DEFAULT_CONFIG)
    if not cfg_path.exists():
        raise FileNotFoundError(f"配置文件不存在: {cfg_path}")
    with cfg_path.open("r", encoding="utf-8") as f:
        user = json.load(f)
    return Config(_deep_merge(DEFAULTS, user))
