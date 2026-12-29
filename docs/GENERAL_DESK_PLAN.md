# 通用期权决策台改造方案

> 状态：阶段 0 已完成（2026-11-22）；阶段 1 的详细开发计划见 [GENERAL_DESK_PHASE1.md](GENERAL_DESK_PHASE1.md)，参数以那份文档为准。进度和验证方法见 [GENERAL_DESK_LOG.md](GENERAL_DESK_LOG.md)。方案起点为 `91277a0`。第 12 节的问题已于 2026-11-19 确认。

## 1. 目标与边界

**目标**：用户给出标的和观点（方向、波动、风险预算），决策台在全策略范围内挑出合适的结构，说明理由，给出盈亏图和风险数字；网站与 Finch 同步支持。

**保留的原则**（这是现有决策台可靠的原因，不能丢）：

- 模型只在系统预先算好的候选里挑选，不能自己编行权价、到期日或腿。
- 规则层最后兜底：候选是否存在、风险预算、资金、日历硬门槛，由代码校验，不靠模型自觉。
- 降风险信号只会改选更保守的候选，不能单独导致 SKIP；SKIP 必须写明触发的规则。
- 盈亏、最大亏损、盈亏平衡点由代码计算，模型不算数。

**第一版不做**：

- 无限风险结构（裸卖 Call、卖跨式、卖宽跨式、比例价差）。
- 自动下单、券商账户接入。
- 美股以外的市场。

## 2. 现状：哪些地方写死在 Wheel 上

| 模块 | 现状 | 改造 | 工作量 |
| --- | --- | --- | --- |
| `schemas.py` | `Structure` 只有 CSP、BULL_PUT_SPREAD、COVERED_CALL；`DeskMode` 只有 put、call；`BucketCandidate` 是一条卖出腿加一条可选保护腿；`ContractQuote` 没有 Call/Put 字段 | 新增多腿模型（见第 3 节），旧结构保留为兼容层 | 中 |
| `chain/screener.py` | 按目标 Delta 选一条卖出腿，`find_long_put` 配保护腿；只拉 3～9 天到期 | 拆成"拉链"和"按策略模板生成候选"两层；支持多个到期日 | 大 |
| `chain/greeks.py` | 只有 Delta 和隐含波动率反推 | 补 Gamma、Theta、Vega，以及按 BS 给任意日期估值（日历价差要用） | 小 |
| `chain/quality.py` | 评分围绕"一条卖出腿"：Delta、IV、权利金、1σ、击穿率 | 新增策略级评分；单腿信号继续用于每条卖出腿 | 中 |
| `payoff.py` | 两个专用公式，乘数写死 100 | 改成"各腿相加"的通用到期盈亏，加 T+0 曲线和多个盈亏平衡点 | 中 |
| `agents/desk.py` | 958 行，put/call 两套提示词、启发式和规则校验 | 改成"策略目录 + 通用校验 + 每种策略的少量专属规则"；提示词按观点和候选动态拼装 | 大 |
| `calendar/gates.py` | 财报和 FOMC 一律硬 SKIP | 按策略区分：卖方仍硬 SKIP；买波动率结构把财报视为交易理由；买方方向性结构给出 IV 回落警告 | 小 |
| `positions/` | 持仓是单腿（strategy、option_type、strike）；展期只针对单条卖出腿 | 持仓改为多腿；管理规则按策略分；展期第一版只保留给 CSP 和备兑 | 中 |
| `finch/parse.py` | 正则只识别 sells put / covered call、现金、股数、Delta | 加观点解析（看涨、看跌、震荡、赌波动、保护持仓），用 LLM 结构化解析，正则兜底 | 中 |
| `finch/render.py` | 单腿文本 | 多腿文本：各腿、净收付、最大盈亏、盈亏平衡点 | 小 |
| `replay.py` | 三个 Wheel 场景 | 保留旧场景，加通用场景 | 小 |
| `web/src/Desk.tsx` 等 | 档位行（BucketRow）、单腿盈亏图、put/call 表单 | 观点输入、策略卡片、通用盈亏图、多腿持仓表单 | 大 |

可直接复用、基本不动的部分：流水线骨架和 SSE（`pipeline.py`、`stream.py`）、市场环境（`chain/market.py`）、IV 和趋势上下文、新闻侦察和当日缓存（`events/`）、结构化 LLM 调用（`agents/structured.py`）、i18n 框架、Finch 运行时（签名、存储、服务）、网站认证和 SEO。

## 3. 核心数据模型

```python
class OptionRight(str, Enum):
    CALL = "C"
    PUT = "P"

class LegSide(str, Enum):
    LONG = "long"
    SHORT = "short"

class OptionLeg(BaseModel):
    side: LegSide
    quote: ContractQuote          # ContractQuote 新增 right: OptionRight
    ratio: int = 1

class StockLeg(BaseModel):
    shares: float
    cost_basis: float | None = None

class StrategyKind(str, Enum):
    CSP = "CSP"
    COVERED_CALL = "COVERED_CALL"
    BULL_PUT_SPREAD = "BULL_PUT_SPREAD"
    BEAR_CALL_SPREAD = "BEAR_CALL_SPREAD"
    BULL_CALL_SPREAD = "BULL_CALL_SPREAD"
    BEAR_PUT_SPREAD = "BEAR_PUT_SPREAD"
    LONG_CALL = "LONG_CALL"
    LONG_PUT = "LONG_PUT"
    IRON_CONDOR = "IRON_CONDOR"
    IRON_BUTTERFLY = "IRON_BUTTERFLY"
    LONG_STRADDLE = "LONG_STRADDLE"
    LONG_STRANGLE = "LONG_STRANGLE"
    CALENDAR = "CALENDAR"
    DIAGONAL = "DIAGONAL"
    PROTECTIVE_PUT = "PROTECTIVE_PUT"
    COLLAR = "COLLAR"

class Variant(str, Enum):         # 取代 DeltaBucket，含义从"Delta 档"扩展为"同一策略的松紧版本"
    CONSERVATIVE = "conservative"
    STANDARD = "standard"
    AGGRESSIVE = "aggressive"

class StrategyCandidate(BaseModel):
    candidate_id: str             # 例：NVDA-IC-standard-20261127，模型只能引用它
    kind: StrategyKind
    variant: Variant
    legs: list[OptionLeg]
    stock: StockLeg | None = None
    contracts: int
    net_premium: float            # 每股，正数为收入，负数为支出
    max_profit: float | None      # None 表示理论无上限（如买 Call）
    max_loss: float | None        # 第一版不允许 None
    breakevens: list[float]
    capital_required: float       # 现金担保、价差最大亏损、买方支出或持股
    pop: float | None             # 基于 IV 对数正态的到期盈利概率
    greeks: PositionGreeks        # 组合 Delta、Gamma、Theta、Vega
    score: StrategyScore | None
    notes: list[str] = []

class TradeView(BaseModel):
    direction: Literal["bullish", "bearish", "neutral", "volatile", "hedge", "unsure"]
    target_price: float | None = None
    min_dte: int = 3
    max_dte: int = 45
    vol_view: Literal["up", "down", "none"] = "none"
    max_loss: float | None = None  # 本次总风险预算
    cash: float = 0
    shares: float = 0
    cost_basis: float | None = None
```

模型输出从 `structure + delta_bucket + contract_id` 改为 `action + candidate_id + why`。规则层用 `candidate_id` 反查候选，所有数字以候选为准。

**兼容层**：现有 put/call 两种模式变成两个"预设观点"：

- 卖 Put：方向看涨、愿意接股，策略限定为 CSP 和牛市看跌价差。
- 备兑 Call：持股，策略限定为备兑 Call。

旧的 API 字段（`structure`、`delta_bucket`、`contract_id`、`buckets`）在过渡期内由新结构派生出来，网站旧页面、Finch 历史任务和浏览器里的运行缓存都还能读。

## 4. 决策流程

在现有流水线上替换中间三步（加粗为新增或改造）：

1. 市场环境（不变）
2. **观点解析**：网站表单直接给出，方向必填；Finch（晚一期）由 LLM 结构化解析，正则兜底，解析不出方向时请用户补充，不猜
3. **拉链**：每种策略按自己常用的期限选到期日（例如 LEAPS Call 270–800 天、目标 450 天，贷方价差约 35 天），用户不填 DTE；同一到期日只拉一次
4. **策略筛选（确定性规则，不用模型）**：观点 × IV 水平 × 日历事件 → 可选策略族，见第 5 节
5. **候选生成**：每个可选策略按模板生成 1～2 个版本，每个标的总候选数上限 6 个，控制提示词长度和一致性
6. **策略评分**（见第 6 节）
7. 日历门槛（按策略区分）
8. 新闻侦察（不变，继续用当日缓存）
9. **终审**：模型从候选里选一个或 SKIP，写理由；规则层校验
10. 盈亏图（改为通用）

## 5. 策略筛选矩阵

第 4 步用到的规则表。IV 水平沿用现有的 `iv_regime`（期权 IV 与 20 日实际波动率之比）。

| 观点 | IV 便宜 | IV 正常 | IV 偏贵或很贵 |
| --- | --- | --- | --- |
| 看涨 | 买 Call、牛市看涨价差、LEAPS Call | 牛市看涨价差、牛市看跌价差、LEAPS Call | 牛市看跌价差、牛市看涨价差 |
| 看跌 | 买 Put、熊市看跌价差 | 熊市看跌价差、熊市看涨价差 | 熊市看涨价差、熊市看跌价差 |
| 震荡（默认） | 跳过，阶段 3 可单独指定日历价差 | 铁鹰 | 铁鹰、铁蝶 |
| 赌大波动（阶段 2） | 买跨式、买宽跨式 | 买宽跨式 | 不推荐，给出"波动已贵"说明 |
| 持股保护（阶段 3） | 保护性 Put | 领口 | 领口，备兑 Call 保留在 Wheel |
| 指定跨月（阶段 3） | 震荡选日历，看涨或看跌选对角 | 同左 | 同左 |

方向必须由用户给出，没有"不确定"一行。IV 未知时按正常档的策略范围筛选，并保留未知标记。点名策略只能在适用范围内选择，不允许自动替换。卖 Put 和备兑继续由 Wheel 决策台负责，通用模式不重复提供。

日历事件按策略区分，检查窗口是每个候选自己的到期日，而不是整只标的：

- **Wheel（CSP、备兑）**：持有期内有财报或 FOMC，硬 SKIP，和现在一致，不改。
- **贷方价差、铁鹰、铁蝶**：窗口内有财报，阻止该候选；FOMC 作为降风险信号。
- **买波动率结构**（买跨式、买宽跨式）：要求覆盖财报时，逐票核实下次财报区间，只选严格晚于区间末日的合格到期日。覆盖财报的开仓理由要说明财报后 IV 可能回落。
- **买方方向性结构**（买 Call、买 Put、借方价差）：允许开仓，但强制提示 IV 回落风险，并优先选价差。
- **LEAPS Call**：持有期必然覆盖多次财报，不阻止，只提示。
- **日历价差**：近月腿跨财报时 SKIP。

## 6. 评分与质量信号

现有信号按"每条卖出腿"复用：

- Delta、击穿率、在不在 1σ 区间内、20 日区间。
- 趋势和市场环境：与用户观点冲突时（比如看涨但趋势 DOWN），只提示、改选保守版本，不推翻观点。

新增策略级指标：

| 指标 | 含义 | 主要用于 |
| --- | --- | --- |
| 风险回报比 | 最大盈利 / 最大亏损 | 价差、铁鹰 |
| 盈利概率 | 到期落在盈利区的概率（按 IV） | 全部 |
| 所需波动倍数 | 到盈亏平衡点需要的涨跌幅 / 1σ | 买方、跨式 |
| IV 匹配度 | 收权利金时 IV 偏贵加分，付权利金时 IV 便宜加分 | 全部 |
| Theta 和 Vega 方向 | 与观点是否一致（例如赌波动应为正 Vega） | 全部 |
| 流动性 | 取最差一条腿的买卖价差和持仓量 | 全部 |
| 期限结构 | 近月 IV 与远月 IV 之比 | 日历、对角 |

买方结构胜率低、赔率高，不能用卖方的胜率标准去评。所以评分按策略族分开归一化，只在同族内比较，跨族的取舍交给观点和筛选矩阵。

## 7. 规则层（通用校验）

所有策略共用：

- `candidate_id` 必须存在于该标的的候选里。
- 硬门槛：按第 5 节的策略区分规则。
- 新闻判为 skip 的标的：SKIP。判为 spread_only 时，通用模式只允许垂直价差、铁鹰和铁蝶。
- 资金：所有开仓候选的 `capital_required` 之和不超过可用现金（持股类按持股数检查）。
- 风险预算：所有开仓候选的 `max_loss` 之和不超过 `TradeView.risk_budget`。风险预算按原始有效标的数等分，不重分跳过的份额。
- 第一版拒绝任何 `max_loss is None` 的候选。
- 结构必须在当前观点的可选策略族里，防止模型给看跌观点开牛市价差。
- SKIP 规则沿用现在的收紧版本：降风险信号只改选保守版本。

每种策略的专属规则以小函数登记在策略目录里，例如：

- 备兑 Call：行权价加收入低于成本时，`assignment_ok=false`。
- 日历价差：近月到期前必须平仓的提示。
- 买跨式：必须说明财报后 IV 回落的影响。

## 8. 盈亏与风险计算

- 到期盈亏：各腿内在价值与权利金相加，再乘合约乘数（乘数改为配置项，默认 100）。
- T+0 和任意日期曲线：用 BS 加各腿当前 IV 估值。日历和对角价差在近月到期时的曲线必须这样算，因为远月腿还没到期。
- 盈亏平衡点：在价格网格上数值求根，支持多个。
- 组合 Greeks：各腿 Greeks 乘以方向、比例和合约数后相加。
- 盈利概率：对数正态分布，IV 取各腿 IV 加权，并标注"基于当前隐含波动率，不是预测"。

## 9. 界面与 Finch

**网站**：

- 输入区：标的、观点（方向必填、阶段 1 仅单标的可填目标价、后续支持波动观点）、风险预算、现金或持股。不填 DTE，由策略模板决定。
- 结果区：每个标的一张策略卡片，列出各腿、净收付、最大盈亏、盈亏平衡点、盈利概率、组合 Greeks、评分明细；没选中的候选折叠显示。
- 盈亏图：到期曲线加 T+0 曲线，支持多个盈亏平衡点。
- 持仓页：多腿录入，按策略显示管理建议。
- 现有 Wheel 页面保留为"卖 Put / 备兑"预设入口。

**Finch**（比网站晚一期，阶段 2 接入）：

- 解析「看涨 NVDA，风险 2000 美元以内」「TSLA 财报赌波动」。现金和风险预算分别确认，缺项追问。阶段 3 持股保护按标的补充整百股数及每股成本。
- 旧指令（sells put、covered call）走兼容预设，结果不变。
- 渲染：多腿文本模板，中英双语。

## 10. 分期计划

工作量按一个人加 AI 辅助粗估。通用模式默认关闭。Web beta 使用 `OPTION_DESK_GENERAL=on`，Finch 进程必须同时启用 `OPTION_DESK_GENERAL` 和 `FINCH_GENERAL`。发布需单独授权。

| 阶段 | 内容 | 验收 | 工作量 |
| --- | --- | --- | --- |
| 0. 多腿内核重构 | 第 3 节模型；BucketCandidate 和 StrategyCandidate 互转；通用盈亏；完整 Greeks；规则层改为按 `candidate_id` 校验 | 现有 217 个测试全过；网站和 Finch 输出与重构前逐字段一致 | 1 周 |
| 1. 方向性有限风险策略（网站 beta） | 四种垂直价差、买 Call、买 Put、LEAPS Call；按策略的期限；观点输入；筛选矩阵；按候选的日历门槛；策略评分；通用提示词；网站 `/general` 页面和通用盈亏图。详见 [GENERAL_DESK_PHASE1.md](GENERAL_DESK_PHASE1.md) | 固定行情快照 × 各观点的期望策略测试；同一请求重复 4 次结论一致；Wheel 基线不变 | 3 周 |
| 2. 中性与波动率策略，Finch 接入 | 铁鹰、铁蝶、买跨式、买宽跨式；Finch 观点解析和多腿回复。详见 [阶段 2 手册](GENERAL_DESK_PHASE2.md)，P00–P19 离线通过，[G1 实测未通过](GENERAL_DESK_LOG.md#g1-live) | 财报场景：卖方 SKIP；明确要求覆盖时，只评估可靠财报日期之后到期的合格组合，开仓需提示 IV 回落。现金或风险预算缺项须追问，点名策略不替换；Finch 旧指令输出与 BASE2 一致 | 2～3 周 |
| 3. 多到期日策略和持股保护 | [阶段 3 开发与离线验收](GENERAL_DESK_PHASE3.md) · P00–P08 离线通过， 日历价差、对角价差、保护性 Put、领口、多到期日拉链和缓存、T+0 估值、期限结构信号 | 日历价差盈亏曲线与独立 BS 计算一致 | 2 周 |
| [4. 持仓管理多腿化](GENERAL_DESK_PHASE4.md) | 多腿持仓存储、导入导出、按策略管理规则；回放场景补齐 | 旧持仓数据可迁移 | 2 周 |
| 5. 可选 | 数据源抽象（Tradier、Polygon、IBKR）；无限风险策略和保证金估算；其他市场 | 另定 | 另定 |

阶段 0 到 4 合计约 2.5 个月。阶段 0 不改行为，直接在 main 上做；之后每期一个短分支，合入 main 时功能默认关闭。

## 11. 主要风险

- **一致性下降**：候选和策略越多，模型摇摆越大，NVDA 那次 OPEN 和 SKIP 不一致的问题会放大。对策：筛选矩阵确定性化，候选上限 6 个，温度 0，新闻当日缓存，终审结果按"标的 + 观点 + 行情时间"做短时缓存。
- **数据源**：yfinance 有延迟、限流，多到期日拉链明显变慢。对策：链缓存，限制到期日数量，阶段 5 再考虑付费数据。
- **没有历史期权链**：yfinance 拿不到历史期权报价，无法做真实回测。只能用历史收盘价加 BS 做模拟评估，结论要标注局限。
- **买方信号不足**：现有信号大多为卖方设计，买方需要新的"所需波动倍数"等指标（第 6 节），第一版质量会弱于卖方。
- **合规表述**：通用建议更接近投资建议，免责声明、"不是预测"的措辞要在界面和 Finch 回复里统一加强。

## 12. 已确认的问题（2026-11-19）

1. 用户是否必须给出方向？**必须给**，没有"不确定"选项。
2. DTE 范围：**每种策略用它常用的期限**，例如 LEAPS Call 270–800 天、目标 450 天；具体参数见阶段 1 文档 2.1 节。
3. Wheel 是否继续作为网站默认入口？**暂时保留**，通用模式作为新入口。
4. Finch 与网站同步上线？**晚一期**，阶段 2 接入。
5. 第一版是否需要无限风险结构？**不需要**。
