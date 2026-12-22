# 研究子代理

6 个独立角色并行做行业研究，每个角色：模型出检索词 → 抓 Bing 摘要 → 模型写带出处的简报。互不共享上下文，失败隔离。

## 运行

```bash
python research/run_research.py --roles all --parallel 1
python research/run_research.py --roles legal,pricing --parallel 2
```

产物在 `research/out/`：`<role>.md` + `index.md`。角色定义在 `run_research.py` 的 `ROLES`。

## 角色

`sources` 数据源选品 / `legal` 合规边界 / `channels` 销售渠道 / `pricing` 定价 / `moat` 复利产品化 / `landscape` 现有玩家。

## 模型与密钥

`config.json` 里按顺序尝试 provider，失败自动换下一个（400/429/空返回会重试 3 次）：

1. `a6`：`https://a6api666.top/v1` + `gpt-4o-mini`
2. `moonshot`：`https://api.moonshot.cn/v1` + `kimi-k2.7-code`（k2.6 并发限 1，易 429）

仓库中的 `api_key` 均为空。运行前请在本地填入你的密钥，或用环境变量覆盖第一个 provider：`RESEARCH_BASE_URL`、`RESEARCH_API_KEY`、`RESEARCH_MODEL`。不要把真实密钥提交回仓库。

> 注意：第三方聚合接口的可用性可能变化，a6 失败时会自动尝试下一个 provider。Moonshot 并发容易 429，默认 `parallel_roles: 1`。

## 局限

- 材料是搜索引擎摘要，不是全文；数字与判例需回源核对。
- 长文任务 `max_tokens=8000`，思考型模型偶尔空 content，已做重试与 reasoning 兜底。
- Bing 可能对高频请求限流，角色间有间隔。
