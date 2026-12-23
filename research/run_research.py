"""并行研究子代理：先让模型出检索词，再抓 Bing 摘要，最后综合成带出处的简报。

每个角色是一个独立子代理，互不共享上下文，可并行跑；模型调用优先 a6 聚合接口，
失败自动回退 Moonshot。产物写入 research/out/。
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hotradar.fetch import http_get  # noqa: E402

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
OUT_DIR = HERE / "out"

ROLES: dict[str, dict] = {
    "sources": {
        "title": "数据源与选品",
        "brief": "哪些行业/店铺/评论数据有交易价值、采集难度、平台风控现状、可替代性。",
    },
    "legal": {
        "title": "合规边界",
        "brief": "公开数据采集与转卖的判例、反不正当竞争法、PIPL、授权链、降风险做法。",
    },
    "channels": {
        "title": "销售渠道",
        "brief": "数据交易所、API 市场、自建站、私域/闲鱼、B 端直销的准入与转化现实。",
    },
    "pricing": {
        "title": "定价与单位经济",
        "brief": "按量/订阅/私有化定价区间、代理与服务器成本、毛利、回本周期。",
    },
    "moat": {
        "title": "复利与产品化",
        "brief": "历史快照、指标体系、监控告警、垂直化、渠道资产如何形成复利与反脆弱。",
    },
    "landscape": {
        "title": "现有玩家与轮子",
        "brief": "MediaCrawler、Apify、聚合数据、Bright Data 等替代品，以及空档。",
    },
}

SYSTEM = (
    "你是严谨的行业研究员。只根据给定材料与常识作答，不编造数据。"
    "结论要具体、可执行，标注不确定处。用中文 Markdown 输出。"
)


def load_cfg() -> dict:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    for i, p in enumerate(cfg["providers"]):
        p["api_key"] = (os.environ.get("RESEARCH_API_KEY") if i == 0 else "") or p.get(
            "api_key", ""
        )
        p["base_url"] = os.environ.get("RESEARCH_BASE_URL") or p["base_url"]
        p["model"] = os.environ.get("RESEARCH_MODEL") or p["model"]
    return cfg


def chat(cfg: dict, messages: list[dict], max_tokens: int = 2400) -> str:
    body = {"messages": messages, "max_tokens": max_tokens}
    errors = []
    import subprocess

    for p in cfg["providers"]:
        if not p.get("api_key"):
            continue
        payload = json.dumps({**body, "model": p["model"]}, ensure_ascii=False).encode()
        for attempt in (1, 2, 3, 4):
            try:
                args = [
                    "curl",
                    "-sS",
                    "--compressed",
                    "--max-time",
                    str(cfg["timeout_seconds"]),
                    "-X",
                    "POST",
                    "--data-binary",
                    "@-",
                    "-H",
                    f"Authorization: Bearer {p['api_key']}",
                    "-H",
                    "Content-Type: application/json",
                    "-A",
                    "Mozilla/5.0",
                    "-w",
                    "\n%{http_code}",
                ]
                if sys.platform.startswith("win"):
                    args.append("--ssl-no-revoke")
                args.append(p["base_url"].rstrip("/") + "/chat/completions")
                proc = subprocess.run(
                    args,
                    input=payload,
                    capture_output=True,
                    timeout=cfg["timeout_seconds"] + 10,
                )
                raw = proc.stdout.decode("utf-8", "replace")
                raw, _, code_s = raw.rpartition("\n")
                code = int(code_s or 0)
                data = json.loads(raw or "{}")
                if code == 200 and "choices" in data:
                    msg = data["choices"][0]["message"]
                    content = (msg.get("content") or "").strip()
                    if not content:  # 思考型模型可能被 max_tokens 截断
                        content = (msg.get("reasoning_content") or "").strip()
                    if content:
                        return content
                    errors.append(f"{p['name']}#{attempt}: 空 content")
                    time.sleep(5 * attempt)
                    continue
                msg = data.get("error", {}).get("message") or f"HTTP {code}"
                errors.append(f"{p['name']}#{attempt}: {msg}")
                if code in (401, 403, 404):
                    break
                # 400/429/5xx：退避重试
                time.sleep(10 * attempt)
            except Exception as exc:
                errors.append(f"{p['name']}#{attempt}: {type(exc).__name__}: {exc}")
                time.sleep(10 * attempt)
    raise RuntimeError("全部模型不可用 → " + " | ".join(errors))


def _first_json_array(text: str) -> list[str]:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M)
    a, b = text.find("["), text.rfind("]")
    if a < 0 or b <= a:
        return [x.strip(" -•\t") for x in text.splitlines() if x.strip()][:4]
    try:
        arr = json.loads(text[a : b + 1])
        return [str(x) for x in arr if str(x).strip()][:6]
    except json.JSONDecodeError:
        return []


def web_search(query: str, limit: int) -> list[dict]:
    url = "https://cn.bing.com/search?q=" + urllib.parse.quote(query) + "&count=10"
    page = http_get(url, timeout=20, retries=2).decode("utf-8", "replace")
    out = []
    for block in re.findall(r'<li class="b_algo".*?</li>', page, re.S):
        m = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        s = re.search(r"<p[^>]*>(.*?)</p>", block, re.S)
        if not m:
            continue
        title = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        snippet = html.unescape(re.sub(r"<[^>]+>", "", s.group(1))).strip() if s else ""
        out.append({"title": title, "url": m.group(1), "snippet": snippet})
        if len(out) >= limit:
            break
    return out


def run_role(name: str, spec: dict, cfg: dict) -> dict:
    started = datetime.now().isoformat(timespec="seconds")
    q_prompt = (
        f"研究主题：{spec['title']}。关注：{spec['brief']}\n"
        f"给出 {cfg['max_queries']} 条互不重复的中文搜索词，覆盖现状、案例、风险、数据。"
        "只输出 JSON 数组，每项是字符串。"
    )
    queries = _first_json_array(
        chat(
            cfg,
            [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": q_prompt},
            ],
            max_tokens=1200,
        )
    )
    queries = queries or [spec["title"]]

    results: list[dict] = []
    for q in queries:
        try:
            results.extend(web_search(q, cfg["results_per_query"]))
        except Exception:
            continue

    material = (
        "\n".join(
            f"[{i}] {r['title']} — {r['snippet']} ({r['url']})"
            for i, r in enumerate(results, 1)
        )
        or "（未检索到材料，可依据常识作答并明确标注）"
    )
    synth = (
        f"研究主题：{spec['title']}。关注：{spec['brief']}\n\n"
        f"检索材料：\n{material}\n\n"
        "写一份 800-1200 字中文简报：分 3-5 个小节，给出可执行结论、"
        "数字或区间、风险与不确定性；关键结论后用 [编号] 标出处。"
        "最后单列“参考来源”列出用到的 URL。不要写客套话。"
    )
    body = chat(
        cfg,
        [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": synth},
        ],
        max_tokens=8000,
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{name}.md"
    path.write_text(
        f"# {spec['title']}\n\n- 角色：`{name}`\n- 生成：{started}\n"
        f"- 检索词：{' / '.join(queries)}\n- 材料数：{len(results)}\n\n{body}\n",
        encoding="utf-8",
    )
    return {
        "role": name,
        "title": spec["title"],
        "file": str(path),
        "queries": queries,
        "sources": len(results),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--roles", default="all", help="逗号分隔，或 all")
    ap.add_argument("--parallel", type=int, default=0)
    args = ap.parse_args()

    cfg = load_cfg()
    names = (
        list(ROLES)
        if args.roles == "all"
        else [r.strip() for r in args.roles.split(",")]
    )
    names = [n for n in names if n in ROLES]
    if not names:
        print("没有有效角色", file=sys.stderr)
        return 1

    parallel = args.parallel or cfg["parallel_roles"]
    print(f"[research] {len(names)} 个子代理，并行 {parallel}")
    results = []
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        futs = {pool.submit(run_role, n, ROLES[n], cfg): n for n in names}
        for fut in as_completed(futs):
            n = futs[fut]
            try:
                r = fut.result()
                results.append(r)
                print(f"[ok] {n} -> {r['file']}（{r['sources']} 条材料）")
            except Exception as exc:
                print(f"[fail] {n}: {type(exc).__name__}: {exc}", file=sys.stderr)
            time.sleep(0.2)

    results.sort(key=lambda r: names.index(r["role"]))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    index = OUT_DIR / "index.md"
    index.write_text(
        "# 研究索引\n\n"
        + "\n".join(f"- [{r['title']}]({Path(r['file']).name})" for r in results)
        + f"\n\n生成时间：{datetime.now().isoformat(timespec='seconds')}\n",
        encoding="utf-8",
    )
    print(f"[done] {len(results)}/{len(names)} → {index}")
    return 0 if len(results) == len(names) else 2


if __name__ == "__main__":
    raise SystemExit(main())
