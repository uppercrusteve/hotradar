from __future__ import annotations

import json
import re

from .fetch import post_json

_SYSTEM = (
    "你是服务品牌方与 MCN 的资深社媒选题分析师。"
    "基于跨平台热榜数据，判断可借势角度、内容形式与舆情风险。"
    "语言克制、具体，不说套话。只输出 JSON，不要 Markdown 代码块。"
)


def available(cfg) -> bool:
    return bool(cfg.llm.get("enabled") and cfg.llm.get("api_key"))


def _chat(cfg, user_prompt: str) -> str:
    payload = {
        "model": cfg.llm["model"],
        "messages": [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": 1600,
    }
    resp = post_json(
        cfg.llm["base_url"].rstrip("/") + "/chat/completions",
        payload,
        headers={"Authorization": f"Bearer {cfg.llm['api_key']}"},
        timeout=int(cfg.llm["timeout_seconds"]),
        retries=2,
        proxy=cfg.fetch["proxy"],
    )
    if "error" in resp:
        raise RuntimeError(resp["error"].get("message", "LLM 返回错误"))
    return resp["choices"][0]["message"]["content"]


def _extract_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("响应中没有 JSON 对象")
    return json.loads(text[start : end + 1])


def enrich(cfg, topics: list[dict]) -> dict:
    picked = [t for t in topics if len(t["title"]) >= 4][: int(cfg.llm["max_topics"])]
    if not picked:
        return {"brief": "", "comments": {}, "model": cfg.llm["model"]}
    compact = [
        {
            "topic_id": t["topic_id"],
            "title": t["title"],
            "heat": t["heat_index"],
            "platforms": [p["source_label"] for p in t["platforms"]],
            "rank_delta": t["rank_delta"],
            "is_new": t["is_new"],
        }
        for t in picked
    ]
    prompt = (
        f"日期 {cfg.now().strftime('%Y-%m-%d')}。以下是当日全网热榜聚合结果（已按热度排序）：\n"
        + json.dumps(compact, ensure_ascii=False)
        + "\n\n请输出严格 JSON：\n"
        '{"brief":"120 字内今日总观察，点出 2-3 个可借势方向与 1 个舆情风险",'
        '"comments":[{"topic_id":"原样返回","comment":"30 字内，给品牌/MCN 一个具体角度或提醒"}]}\n'
        "要求：comments 覆盖全部输入话题；跨平台（platforms 数量>1）标为“共振”并说明；"
        "新上榜优先；不要复述标题；不要编造数据。"
    )
    data = _extract_json(_chat(cfg, prompt))
    comments = {
        str(c.get("topic_id")): str(c.get("comment", "")).strip()
        for c in data.get("comments", [])
        if isinstance(c, dict) and c.get("topic_id")
    }
    return {
        "brief": str(data.get("brief", "")).strip(),
        "comments": comments,
        "model": cfg.llm["model"],
    }
