[![CI](https://github.com/uppercrusteve/hotradar/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/uppercrusteve/hotradar/actions/workflows/ci.yml)

# HotRadar · 全网热榜指数（可定时 / 可交付 / 可授权）

把「公开热榜」加工成**能按订阅卖的产品**：每日自动采集 4 个平台 → 落历史快照 → 算跨平台共振与热度指数 → 产出日报、数据集、CSV 和带付费墙的 API。

零第三方依赖（Python 标准库 + 系统 curl），Windows / Linux / Docker 均可跑。

## 产出一览

每天在 `out/YYYY-MM-DD/` 生成：

| 文件 | 用途 | 权限 |
|---|---|---|
| `report.html` / `report.md` | 可读日报，公众号/邮件/交付 | 免费引流 |
| `preview.json` | 只含 Top N（默认 10） | 免费 |
| `dataset.json` | 全量话题 + 指标 + 7 日轨迹 | 付费 |
| `topics.csv` | 进 Excel / BI | 付费 |
| `meta.json` / `checksums.sha256` | 来源、时间、许可、完整性校验 | 审计 |

同时写 `out/latest/` 便于固定地址访问；SQLite（`data/hotradar.sqlite3`）按天保留全量快照和原始 JSON，**历史是不可再生资产**。

## 快速开始

```bash
cd hotradar
cp config.json config.local.json     # 可选：本地覆盖配置
python -m hotradar run               # 立刻跑一次
# python -m hotradar --config config.local.json run   # 使用上面的本地覆盖配置
python -m hotradar status            # 看运行记录
python -m hotradar add-key sk_xxx    # 加一个付费 key
python -m hotradar serve             # 起只读 API（默认 127.0.0.1:8787）
```

`config.local.json` 已被 `.gitignore` 忽略，适合放本地覆盖项和 `api_keys`。改 `config.json`（或本地配置）里的 `product.vendor`、`product.license`、`schedule`、`api.port`。测试：

```bash
python -m unittest discover -s tests
```

GitHub Actions 的 CI workflow 在 `ubuntu-24.04` 上对 Python 3.10 / 3.12 分别执行 `compileall` 与上面这组离线单测（5 个测试）；不访问热榜接口，不需要 API key。

## 定时运行（四选一）

- **常驻进程（最省事）**：`python -m hotradar daemon`，按 `schedule` 每日执行，失败隔 5 分钟重试。
- **Windows 任务计划**：右键管理员运行 `deploy\register_windows.bat`；立即测试 `schtasks /Run /TN "HotRadar Daily"`。
- **Linux cron**：把 `deploy\crontab.txt` 一行加进 `crontab -e`。
- **systemd**：拷 `deploy/hotradar.service` 到 `/etc/systemd/system/`，`systemctl enable --now hotradar`。
- **Docker**：`docker compose -f deploy/docker-compose.yml up -d --build`（容器内常驻 daemon）。

> 生产建议：单源失败不会中断整体（记为 `partial` 并在 `meta.json` 留痕）；但接口大改时仍要人看告警日志 `data/scheduler.log`。

## API 与付费分层

```
GET /health
GET /v1/meta                              # 可用日期、产品信息
GET /v1/daily/latest                      # 默认免费预览
GET /v1/daily/2026-12-14                  # 指定日期
GET /files/2026-12-14/report.html         # 日报静态页
```

带 `X-API-Key: <key>` 或 `?key=<key>` 返回全量 `dataset.json`。免费档只返回 `api.free_preview` 条，足够做 SEO 落地页和试用；付费 key 用 `add-key` 发放，存 `config.json`（生产可改读数据库）。内置按 IP 每分钟限流。

**套餐建议**：免费 1,000 次/月（仅预览）→ 标准 299/月（全量 + 邮件日报）→ 专业 999/月（历史 + Webhook 告警）→ 企业 3–10 万/年（私有化 + 定制源）。定价锚在“客户每天要看”，不锚在“爬虫多辛苦”。

## 这套东西怎么产生复利

1. **数据账户**：`run` 每天追加不可回补的快照；跑满 90 天就有别家没有的热度轨迹，客户迁移成本陡增。
2. **指标账户**：`heat_index`、`platform_count`、`rank_delta`、`history_7d` 是加工品，规避“原始数据转卖”，可白标、可做指数。
3. **模板账户**：新平台只需在 `sources.py` 加 20 行 parser 和一条 `SOURCES` 注册，调度/存储/发布/API 全部复用。
4. **交付账户**：同一份数据同时供给 HTML（拉新）、API（留存）、CSV（BI）、Webhook（高频场景），ARPU 逐级抬升。
5. **渠道账户**：`/files/.../report.html` 可直接挂独立站做 SEO，免费预览当钩子，key 当转化。

## 配套研究子代理

`research/` 下是独立于产品链路的研究工具：6 个角色（选源、合规、渠道、定价、复利、现有玩家）各自检索并写带出处简报，供选题和定价前做功课。`python research/run_research.py --roles all`，详见 `research/README.md`。仓库里的 `research/config.json` 不包含任何 API key：运行前请在本地填入自己的 key，或对第一个 provider 使用环境变量 `RESEARCH_API_KEY`（`RESEARCH_BASE_URL`、`RESEARCH_MODEL` 也可覆盖），不要把真实密钥提交回来。产品内 AI 解读骨架在 `hotradar/llm.py`，默认不启用（可用 `HOTRADAR_LLM_KEY` 环境变量或本地配置提供密钥）。

## 加数据源 / 加指标

- 新源：在 `hotradar/sources.py` 写 `parse_xxx(payload) -> [{title, hot_value, url, label}]`，注册 `SOURCES["xxx"]`，在 `config.json` 开 `sources.xxx`。抓取失败自动隔离。
- 新指标：在 `hotradar/analyze.py` 的 topic 字典里加字段，并在 `publish.py` 的 `_public_topic` 暴露；记得升 `schema_version`。
- 换存储：`dataset.json` 可直接同步到 S3/OSS；SQLite 换 ClickHouse 只需改 `store.py`。

## 合规与边界

- 只采公开热榜接口，`meta.json` 记录来源、抓取时间和免责声明；产品是**加工后的聚合指数**，不是原始数据整包转卖。
- 热榜基本不含个人信息；若扩到评论/店铺数据，务必做手机号掩码、用户 ID 哈希，并保留来源日志。
- 商用前把 `product.license` 改成真实条款；规模化后注册个体户/公司并开票。
- 平台接口随时可能变；`robots.txt` 与判例（反不正当竞争法第 12 条、PIPL）要持续跟。

## 已知局限

- 默认是热榜快照，不是全量评论/成交数据；要店铺/评论需另加源和登录态。
- 抖音、头条在 Windows 上依赖 `curl --ssl-no-revoke`（已内置），Linux 下自动跳过。
- 跨平台聚类用字符 2-gram 相似度，阈值在 `analyze.py` 的 `CROSS_THRESHOLD`，可按行业调。
- SQLite 适合单机 MVP；多实例并发采集需换 PG/ClickHouse 并加分布式锁。

## 目录

```
hotradar/            包（config/fetch/sources/normalize/analyze/store/publish/serve/cli）
scripts/run_daily.py 单次入口（cron 用）
deploy/              Windows 计划任务 / cron / systemd / Docker
tests/               离线单测
config.json          产品、源权重、限流、密钥
```

## 许可

[MIT](LICENSE)
