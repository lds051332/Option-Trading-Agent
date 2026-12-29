# 开发进度

按时间倒序记录开发与验证，产品说明见仓库根目录 README。

## 2026-12-30 · Phase 0～4 跨阶段复审完成

- 在 `general-phase4` 修复合约错配、备兑覆盖、网页与 Finch 的决策校验、旧任务回写等 5 组问题。15 种策略共 16 例贯通到持仓，独立复核 1061 个盈亏点。1193 项 Python、30 项 Node、Wheel、三套类型检查、构建和浏览器通过。[查看复审报告](GENERAL_DESK_REVIEW_0_4.md)。

## 2026-12-29 美东时段 G1 已执行，未通过

- 5 类场景均取得双边报价。新闻覆盖不完整，部分冷启动超过 30 秒。已修复财报日期跨日、分类重试和缺失提示，并调整查询顺序。记录见 [G1 实测](GENERAL_DESK_LOG.md#g1-live)。发布和合并仍未执行。

---

## 2026-12-30 · 阶段 4 持仓管理离线验收

- 独立分支 `general-phase4` 完成 P00–P06。支持 15 种通用策略的逐腿录入、整组复估与平仓，保留原有 Wheel 展期。旧账本首次成功写入后生成 v2，保留 v1 原文。新增 6 组只读规则回放。
- 本地 [5175 持仓页](http://127.0.0.1:5175/positions)使用合成数据。最终 1,164 项 Python、29 项 Node、Wheel 冻结比对、三套类型检查、生产构建和浏览器回归通过。详见[阶段 4 验证记录](GENERAL_DESK_PHASE4.md)。本阶段开发时暂缓 G1，最新结果见上方实测记录。未合并或部署。

---

## 2026-12-29 · 阶段 3 代码复审

- `general-phase3` 在 `3e1f6a1` 后完成 10 项本地修复。跨月曲线保留相切平衡点和窄盈利区间，组合 Greeks 使用配置利率和股息率。跨月及持股保护按买卖盘复核风险预算，保留中点盈亏、现金预留和成本口径。Finch 处理含糊更正和反向指令，两端拦截与合约或图表不符的结果。
- 每项均单独回归，最终 Python 1,097 项、Node 11 项、Wheel、三套类型检查、网页构建及两套离线浏览器测试通过。[逐项记录](GENERAL_DESK_LOG.md#p3-review)和[计算口径](GENERAL_DESK_PHASE3.md)已更新。G1 暂缓，未接入真实行情、外部搜索或模型，未合并或部署。

---

## 2026-12-29 · 阶段 3 离线验收完成

- 独立分支 `general-phase3` 完成 P04–P08。支持日历价差、对角价差、保护性 Put 和领口。网页可查看双日期估值曲线，Finch 会追问缺失的股数、成本或方向。
- 全量 Python 1,036 项、Node 10 项、Wheel 基线、前端类型和构建、离线浏览器及 Web / Finch 对照均通过。详见[验收记录](GENERAL_DESK_LOG.md#p3-acceptance)及[复验手册](GENERAL_DESK_PHASE3.md)。阶段 2 G1 暂缓。未进行外部实测或部署。

---

## 2026-12-29 · 阶段 3 启动

- 在独立工作区 `general-phase3` 完成 [P00–P03](GENERAL_DESK_PHASE3.md)。支持日历和对角价差的双日期情景估值、单次筛选的分到期日缓存、近远月 IV 比。只运行本地合成样本。阶段 2 停在 `6564d4f`，G1 暂缓，尚未执行。
- Python 全量 942 项、Wheel 基线、三套 TypeScript 检查和 Node 8 项通过。原有一条 Starlette 依赖弃用警告仍在。下一步为 P04 候选生成和风险审核。新策略尚未接入网页或 Finch。

---

## 2026-12-29 · 阶段 2 离线复审

- 修复按标的平分预算时的分币边界、铁系翼宽边界、方向策略复核、Finch 金额与币种识别、并发回执、截止及重启进度。通用图表统一使用组合数量和精确金额。
- 全量 Python 857 项、Node 缓存 8 项、Wheel 基线、类型检查、构建与离线浏览器通过。G1 缺真实样本，仍待另行授权。详见[复现记录和 G1 准备](GENERAL_DESK_LOG.md#p2-review)。

---

## 2026-12-29 · 通用决策台阶段 2 本地开发及离线验收通过

- `general-phase2` 已完成 P00–P19。Web 与 Finch 共用 4 种观点和 11 种策略。新支持铁鹰、铁蝶、买跨式、买宽跨式。按原始标的数平分风险预算，逐票验证财报覆盖，缺现金或风险预算时追问，点名策略不自动替换。
- 全量 Python 测试 804 项、Wheel 基线、前端类型检查、7 项缓存测试、生产构建及离线 Chrome 均通过。两个开关默认关闭，尚未推送、合并或上线。真实行情与延迟验收 G1 需单独授权。
- [逐步验收和回退](GENERAL_DESK_LOG.md#p2-p19)与[阶段 2 手册](GENERAL_DESK_PHASE2.md)。

---

## 2026-11-30 · 通用决策台阶段 1：Beta 性能门槛调至每标的 30 秒

- 每个单标的请求分别验收，冷、热新闻缓存均计入；25 秒保留为优化目标，不改请求超时、行情要求或风控。按新口径，11/28 优化后的完整组 8/8 达标，最慢 28.320 秒，旧目标下为 5/8。该版本可提合并评审，不表示已经合并或部署。
- 在同一已提交版本 `475a14a` 用空新闻缓存复测：11/30 纽约盘前 5 个请求均无合格候选，安全返回 SKIP，未运行新闻/模型；另 3 个 NVDA 重复请求按脚本约定未执行，不作为第二组性能达标证据。509 项 Python 测试、Wheel 冻结基线、前端类型检查再次通过。后续在有有效双边报价的常规交易时段复测，详见[实测与后续验证](GENERAL_DESK_LOG.md#s14-acceptance)。

---

## 2026-11-28 · 通用决策台阶段 1：Beta 实现，延迟待复验

- `general-phase1` 上已完成 S1–S13：七种有限风险策略、一至三个标的、独立的候选编号与硬规则、中英文 `/general`。目标价限单标的，LEAPS Call 目标 450 天、实际 270–800 天。Wheel 默认入口、旧缓存和冻结基线保留。
- S14 跑了真实 NVDA 双方向、AAPL 小预算及财报标的；冻结输入的 4 次模型调用选同一编号。减少行情目录重复下载、有界并发搜索后，用独立新闻缓存复验 8 次，5 次在 25 秒内，3 次为 26.144–28.320 秒。功能通过，延迟准入未过。最终 509 项测试、Wheel 基线、前端构建和浏览器回归通过。**未合并、未上线、功能开关默认关闭。**
- [详细实测、复跑方式和下一步](GENERAL_DESK_LOG.md#s14-acceptance)；[逐步提交](GENERAL_DESK_PHASE1.md#7-步骤进度执行者每做完一步更新这里)。

---

## 2026-11-22 · 通用决策台阶段 0：多腿内核

### 背景

准备把决策台从 Wheel（卖 Put / 备兑 Call）扩展到全策略，方案见 `docs/GENERAL_DESK_PLAN.md`。阶段 0 只换内核，对外行为不变。分阶段的进度和下一步统一记在 `docs/GENERAL_DESK_LOG.md`。

### 做了什么

- 新增多腿模型（`OptionLeg`、`StrategyCandidate`、`PositionGreeks` 等）和通用引擎 `option_desk/strategy/engine.py`：到期盈亏、多个平衡点、最大盈亏（含无上限）、T+n 估值、盈利概率、组合 Greeks
- `chain/greeks.py` 补齐 Gamma、Theta、Vega
- `option_desk/strategy/wheel.py` 把现有档位转成候选；盈亏图和两套规则层都改为通过候选计算和校验，OPEN 决策附带 `candidate_id`
- 新增 Wheel 基线 `tests/golden/wheel_baseline.json`：改造期间，现有网站、Finch、报告、提示词的输出必须与基线逐字段一致

### 已知边界

- 唯一有意的行为变化：卖 Put 决策台上，模型给出的 COVERED_CALL 改为 CSP（原来会原样放行）
- 候选暂不进流式事件和运行结果；新策略种类还不能画盈亏图；合约乘数在筛链里仍写死 100

---

## 2026-11-19 · 同一问题结论不一致：SKIP 规则收紧 + 新闻侦察当日缓存

### 背景

同一时刻在网站和 Finch 上跑「NVDA 卖 Put、现金 100k」，一个 OPEN 一个 SKIP。服务器上用相同参数复跑 4 次：3 次 SKIP、1 次 OPEN 保守档。原因有三：

1. 提示词里有一句「保守档也不愿接货就 SKIP」。趋势下降、市场谨慎、标准档在 1σ 内这几条 reduce 信号叠在一起时，模型多数会借这句话直接 SKIP，而不是按规则改选保守档。
2. 新闻侦察每次实时搜，命中条数和内容都会变；分类又按输出语言各跑一次。中英文、前后两次看到的「事件」不同。
3. 提示词里击穿率写成百分比（13%）、Delta 写成小数（0.194），模型把 13% 说成「高于 Delta 0.194」。

### 做了什么

- **SKIP 收紧（Put / Call 两套提示词）**：只有硬性日历门控、新闻判为 skip、spread_only 但无价差、无候选或资金/持股不足，或说得出名字的基本面原因（仅 Put）才允许 SKIP；`why` 必须以触发 SKIP 的规则开头。reduce 信号单独或叠加都不能作为 SKIP 理由，只能改选保守档（Put 可加价差）。
- **击穿率同单位 + 预计算**：提示词改为 `hist_breach=0.130 ratio_to_delta=0.65 hist_breach_elevated=no`，模型不再自己比较。
- **新闻侦察当日缓存**：`option_desk/events/cache.py`，SQLite 存在 `~/.option_desk/scout_cache.sqlite3`，网站和 Finch 两个进程共用。
  - 搜索结果按「搜索词 + 美东交易日」缓存，空结果不缓存
  - 事件分类按「标的 + 日期 + DTE 窗口 + 搜索结果摘要」缓存；分类一次同时产出中英文标题（`title_zh` / `detail_zh`），中英文用户看到同一组 action
  - 命中缓存时 ModelCall 记为 `cached`，Web 显示「沿用今日同一批新闻的分类结果」
  - 3 天前的条目在打开时清理；`OPTION_DESK_SCOUT_CACHE=off` 关闭，测试默认关闭

### 已知边界

- 当天新出的新闻，要等第二个美东交易日才会被搜到（同一搜索词当天只搜一次）
- 终审本身仍是 LLM（temperature 0），输入一致后结论应基本一致，但不保证逐字相同；Put 的「基本面原因」仍是模型判断

---

## 2026-11-19 · v0.5b 决策质量：趋势与历史击穿率

### 背景

v0.5a 回答了「这约贵不贵、离预期波动多远、大盘什么状态」。还缺两件事：**这只股票自己在往哪走**，以及**它过去真实的波动，比期权价格隐含的大还是小**。Delta 是风险中性下的到期 ITM 概率；如果这只票过去同样长度的持有期里越过同等距离的频率明显更高，说明期权卖便宜了。

刻意不做：

- 不新增网络请求：复用 IV/HV 已经拉的 8 个月日收盘
- 不落库，不做回测框架
- 趋势和击穿率都只是 **reduce**（偏向保守档），单独不会 SKIP；Enforcer 不因此改写
- 不改选档主规则

### 公式与规则

**个股趋势（每个标的一次）**

| 条件 | 标签 |
| --- | --- |
| spot > SMA20 > SMA50 | `up` |
| spot < SMA20 < SMA50 | `down` |
| 其余 | `flat` |
| 收盘不足 50 日 | `unknown` |

另带近 5 日涨跌和 20 日收盘区间（最低/最高收盘，不是盘中高低）。卖 Put 遇 `down`、卖 Call 遇 `up` → reduce。

**历史击穿率（每个档位）**

```text
horizon = round(DTE × 5/7) 个交易日
cushion = |strike − spot| / spot
breach_rate = 过去所有长度为 horizon 的重叠窗口里，收盘到收盘跌幅 ≥ cushion（Put）或涨幅 ≥ cushion（Call）的占比
```

样本少于 40 个窗口则为空。标准档 `breach_rate ≥ 1.5 × delta` → reduce。

**评分**新增 `history` 片，权重 10：`breach/delta` 为 0 → 100、1 → 50、2 → 0。没有收盘数据时这一片为空并按剩余权重归一，所以旧快照的总分不变。

**20 日区间**：Put 行权价低于 20 日最低收盘、Call 行权价高于 20 日最高收盘 → `beyond_recent_range`。只做展示和提示词上下文，不参与 reduce（标准档在区间内很常见）。现价距离该边缘不足 1%（或已越过）时为空：那时任何虚值行权价都在区间外，这条信息没有区分度。

Web 档位表里预期波动的标注写成「在 1σ 区间内」，和「在 20 日区间外」区分开。

### 接到哪

- `TickerSnapshot.trend_context`；`ContractScore.history / hist_breach_rate / hist_breach_samples / hist_horizon_days / beyond_recent_range`
- LLM 系统提示（Put / Call 各自的方向）和 snapshot 正文带上 trend、hist_breach、beyond_20d_range
- 启发式 `_quality_reduce` 加趋势和击穿率；理由里写明是哪条信号
- Web：质量面板加「个股趋势」网格；档位表评分列下加历史击穿率（≥1.5×Δ 标红）和「在 20 日区间外」
- CLI / markdown 报告 / Finch 回复同步
- 中英：`option_desk/i18n.py` 与 `web/src/i18n.ts`

### 文件

| 路径 | 作用 |
| --- | --- |
| `option_desk/chain/quality.py` | 趋势、击穿率、history 评分片 |
| `option_desk/chain/screener.py` | 一次拉收盘，IV/趋势/评分共用 |
| `option_desk/agents/desk.py` | 提示词 + 启发式 reduce + 理由 |
| `option_desk/report.py` | `trend_summary` / `history_summary`，Finch 共用 |
| `web/src/QualityPanel.tsx` | 趋势网格 |
| `web/src/Desk.tsx` | 档位表击穿率 |
| `tests/test_quality.py`、`tests/test_desk.py` | 公式、阈值、reduce 方向、提示词 |

### 已知边界

- 击穿率只看到期收盘，不看盘中触及；重叠窗口之间不独立，样本数不等于独立观测数
- 8 个月窗口里若含一次财报跳空，会抬高击穿率——这正是想提醒的，但持有期内的财报本来就硬 SKIP
- `--as-of` 不回放历史收盘，仍用当前快照

---

## 2026-09-13 · 可选持仓管理 V1

### 背景

开仓决策台已经能给出 OPEN/SKIP。缺的是「已经开了仓，现在该怎么办」。持仓必须是可选的：不录仓也能继续用 `/put` 和 `/call`。OPEN 不能自动变成持仓，因为建议不是成交。

### 做了什么

- 新增 `/positions`。仓位只存在浏览器 `option-desk:positions:v1`，不落库、不接券商
- Home 第三张 Optional 卡；Desk OPEN 且结构为 CSP / Covered Call 时可预填「加入我的持仓」
- `POST /api/positions/evaluate` 按到期日精确查用户那张合约（不走开仓 3–9 DTE 筛链），确定性规则给出 HOLD / CLOSE / ROLL
- Profit Capture、止盈 75%、临期 2DTE/50%、指派风险滚仓；CLOSE 优先于 ROLL
- `POST /api/positions/roll-candidates` 复用现有 3–9 DTE 筛链；用户确认实际成交后旧仓 ROLLED、新仓 OPEN
- Bull Put Spread 仍只在 Entry Desk；`/api/runs` 语义未改

刻意不做：数据库、登录、自动下单、多腿持仓、LLM 决定动作。

### 文件

| 路径 | 作用 |
| --- | --- |
| `web/src/positions/` | 本地仓位、导入导出、settings |
| `web/src/PositionsPage.tsx` | 持仓页（Windows 下不能叫 Positions.tsx，会和目录撞名） |
| `option_desk/positions/` | 估值、规则、滚仓候选 |
| `tests/test_position_*.py` | 公式、规则、API |

---

## 2026-09-12 · v0.5a 决策质量

### 背景

开仓流水线已经完整：Delta 分档、财报/FOMC 硬门控、宏观软标签、新闻侦察、LLM 终审、到期损益图。产品断层在持仓管理，但那一块需要状态对象。先补开仓决策本身缺的一层：**这约贵不贵、行权价离预期波动有多远、大盘现在什么状态**。

刻意不做：

- 不落库、不存每日 IV 序列，因此也没有 IV Percentile
- 不做全市场扫描器
- 不改选档主规则（仍是 Delta 带内最近 + NBBO 优先）
- 不加铁鹰 / Collar / 持仓管理

IV 体制用 **当前 ATM IV / 20 日已实现波动**。没有历史分位数之前，这是当天就能用、也不会假装「IVP=72」的做法。

### 公式与规则

**Expected Move（1σ）**

```text
EM% = IV × √(DTE / 365)
EM$ = spot × EM%
cushion% = |strike − spot| / spot   （Put 在现价下方，Call 在上方）
inside EM = cushion% < EM%
```

用该合约自己的 IV 和 DTE，不用历史期权库。ATM 合约的 EM 挂在 snapshot 上，给刻度尺用。

**已实现波动**

对数收益、样本标准差、×√252。窗口 20 / 60 / 120。样本不足 10 个交易日则该项为空。

**IV 体制（相对 HV20）**

| IV / HV20 | 标签 |
| ---: | --- |
| < 0.85 | `low` |
| < 1.15 | `normal` |
| < 1.50 | `high` |
| ≥ 1.50 | `rich` |

卖权利金时 `low` 表示期权相对近期股价波动偏便宜，启发式改走保守档；`high` / `rich` 不作为无视日历或事件的理由。

**市场体制（每轮一次，不是每只股票一次）**

输入：VIX、VIX3M/VIX 期限结构、SPY 相对 20/50 日均。

| 条件 | 标签 |
| --- | --- |
| VIX ≥ 30，或 VIX ≥ 25 且 SPY 低于 50 日均 | `risk_off` |
| VIX ≥ 22，或 SPY 低于 50 日均 | `caution` |
| VIX < 14 且 SPY 高于 20 与 50 日均 | `risk_on` |
| 其余 | `neutral` |

VIX 期限倒挂（VIX3M/VIX < 0.95）上调一档。`caution` / `risk_off` 只是 **reduce**（偏向保守档），单独不会 SKIP。Yahoo 拉失败则这一层缺席，流水线继续。

**合约评分 0–100**

给两档候选排序参考，不是下单指令。权重：Delta 贴合 25、IV 相对 HV 20、权利金/占用资金 20、价差 15、相对 EM 的安全垫 10、流动性 10。缺 IV 时去掉该片并按剩余权重归一。Last print 价差分为 0。选档函数 `select_bucket()` 不变，分数事后挂上。

启发式额外：标准档在 EM 内、保守档在 EM 外 → 改用保守档。

### 接到哪

- `TickerSnapshot.iv_context`、`BucketCandidate.score`、`DeskRun.market`
- 流水线在筛链前先发 `regime_started` / `regime_done`
- LLM 系统提示和 snapshot 正文带上 IV/EM/score/市场；启发式无 LLM 时走同一套 reduce
- Web：市场体制卡片、IV 网格、EM 刻度尺、评分列；移动端网格两列、刻度尺全宽、表继续横向滑
- CLI / markdown 报告同步这些字段
- 中英：`option_desk/i18n.py` 与 `web/src/i18n.ts`

### 文件

| 路径 | 作用 |
| --- | --- |
| `option_desk/chain/quality.py` | 纯计算：EM、HV、IV 体制、市场规则、评分 |
| `option_desk/chain/market.py` | yfinance 拉收盘价；失败则空 |
| `option_desk/chain/screener.py` | 筛完后挂 IV 上下文和分数 |
| `option_desk/pipeline.py` | 每轮一次市场体制 |
| `option_desk/agents/desk.py` | 提示词 + 启发式 reduce |
| `option_desk/schemas.py` | `IvContext` / `ContractScore` / `MarketRegime` |
| `web/src/QualityPanel.tsx` | IV 网格、EM 尺、市场卡片 |
| `tests/test_quality.py` | 公式与体制规则 |
| `tests/test_desk.py` | risk_off / 低 IV / 标准档在 EM 内 → 保守档 |

### 已知边界

- `--as-of` 仍然只改日历窗口；IV/HV/EM 用的是当前 yfinance 快照
- HV 每个标的多一次历史行情请求，市场体制每轮四次（VIX、VIX3M、SPY、QQQ）；失败不阻断分析
- 评分是排序辅助。终审仍只能从已有档位里挑 `contract_id`
