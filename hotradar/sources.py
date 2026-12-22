from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .fetch import get_json


def _walk_words(node, found: list[dict]) -> None:
    if isinstance(node, dict):
        if isinstance(node.get("word"), str):
            found.append(node)
        for v in node.values():
            _walk_words(v, found)
    elif isinstance(node, list):
        for v in node:
            _walk_words(v, found)


def parse_baidu(payload: dict) -> list[dict]:
    found: list[dict] = []
    _walk_words(payload, found)
    return [
        {
            "title": x.get("word", ""),
            "hot_value": x.get("hotScore") or x.get("hot_score"),
            "url": x.get("url", ""),
            "label": "置顶" if x.get("isTop") else "",
            "is_ad": bool(x.get("isAd")),
        }
        for x in found
    ]


def parse_weibo(payload: dict) -> list[dict]:
    rows = ((payload.get("data") or {}).get("realtime")) or []
    out = []
    for x in rows:
        title = x.get("word") or ""
        if not title:
            continue
        out.append(
            {
                "title": title,
                "hot_value": x.get("num"),
                "url": "https://s.weibo.com/weibo?q=%23"
                + str(title).strip("#").replace(" ", "%20")
                + "%23",
                "label": x.get("label_name") or "",
                "is_ad": bool(x.get("is_ad")) or title.startswith("广告"),
            }
        )
    return out


def parse_douyin(payload: dict) -> list[dict]:
    rows = payload.get("word_list") or []
    out = []
    for x in rows:
        title = x.get("word") or ""
        if not title:
            continue
        out.append(
            {
                "title": title,
                "hot_value": x.get("hot_value"),
                "url": "https://www.douyin.com/search/"
                + str(title).replace(" ", "%20"),
                "label": x.get("label") or "",
                "is_ad": bool(x.get("is_ad")),
            }
        )
    return out


def parse_toutiao(payload: dict) -> list[dict]:
    rows = payload.get("data") or []
    out = []
    for x in rows:
        title = x.get("Title") or ""
        if not title:
            continue
        out.append(
            {
                "title": title,
                "hot_value": x.get("HotValue"),
                "url": x.get("Url") or "",
                "label": x.get("Label") or "",
                "is_ad": False,
            }
        )
    return out


@dataclass(frozen=True)
class Source:
    name: str
    label: str
    url: str
    parser: Callable[[dict], list[dict]]
    referer: str = ""


SOURCES: dict[str, Source] = {
    "baidu": Source(
        name="baidu",
        label="百度热搜",
        url="https://top.baidu.com/api/board?platform=wise&tab=realtime",
        parser=parse_baidu,
        referer="https://top.baidu.com/",
    ),
    "weibo": Source(
        name="weibo",
        label="微博热搜",
        url="https://weibo.com/ajax/side/hotSearch",
        parser=parse_weibo,
        referer="https://weibo.com/",
    ),
    "douyin": Source(
        name="douyin",
        label="抖音热榜",
        url="https://www.iesdouyin.com/web/api/v2/hotsearch/billboard/word/",
        parser=parse_douyin,
        referer="https://www.douyin.com/",
    ),
    "toutiao": Source(
        name="toutiao",
        label="头条热榜",
        url="https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc",
        parser=parse_toutiao,
        referer="https://www.toutiao.com/",
    ),
}


def fetch_source(name: str, cfg) -> list[dict]:
    src = SOURCES[name]
    headers = {"Referer": src.referer, "Accept": "application/json, text/plain, */*"}
    payload = get_json(
        src.url,
        headers=headers,
        timeout=cfg.fetch["timeout_seconds"],
        retries=cfg.fetch["retries"],
        proxy=cfg.fetch["proxy"],
    )
    return src.parser(payload)
