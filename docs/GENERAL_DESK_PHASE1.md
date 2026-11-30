# 阶段 1 开发计划：方向性有限风险策略（网站 beta）

> 写给执行开发的模型或开发者。**按步骤顺序做，一步一提交**，每一步都有"改哪些文件、写什么、怎么测、坑在哪"。
> 背景：[GENERAL_DESK_PLAN.md](GENERAL_DESK_PLAN.md)（整体方案）、[GENERAL_DESK_LOG.md](GENERAL_DESK_LOG.md)（阶段 0 做了什么）。
> 起点提交：`git log --grep "general desk phase 0"`。

---

## 0. 先读：工作规则

### 0.1 每一步的固定流程

1. 读本节和这一步的说明，以及这一步提到的现有文件。
2. 只改这一步列出的文件。需要改别的文件时，先在日志里写明原因。
3. 写测试，跑下面三条检查：

   ```powershell
   cd d:\Work\OptionTradingAgent
   .venv\Scripts\python.exe -m pytest -q
   .venv\Scripts\python.exe -m tests.wheel_baseline
   cd web; npx tsc --noEmit -p .; cd ..
   ```

   三条都必须通过。第二条必须输出 `baseline matches`。
4. 更新本文件末尾的"步骤进度"表，并在 `docs/GENERAL_DESK_LOG.md` 里写这一步做了什么、偏离了计划的地方。
5. 提交（见 0.3）。

### 0.2 禁区（任何一步都不许做）

| 禁止 | 原因 |
| --- | --- |
| 改 `option_desk/agents/desk.py` 里的 `SYSTEM`、`CALL_SYSTEM`、`snapshot_prompt`、`heuristic_desk`、`heuristic_call_desk`、`enforce_desk_rules`、`enforce_call_rules` | 这是 Wheel 现有行为，基线会报错，线上用户结论会变 |
| 改 `DeskLLMDecision`、`DeskLLMResult` 的字段 | 它们是给模型的结构化输出 schema，改了 Wheel 的模型输出也会变 |
| 改 `option_desk/payoff.py` 的 `build_payoff`，改 `rewrite.py` 的 `_FIELDS` 默认值 | 同上；`_FIELDS` 一改，基线里 changes 的行数就变了 |
| 改 `option_desk/events/scout.py` 的 `SYSTEM` 和查询模板 | Wheel 的新闻分类和缓存键会变 |
| 改 `option_desk/finch/` 下任何文件 | Finch 晚一期再接（已确认） |
| 运行 `python -m tests.wheel_baseline --write` 重录基线 | 只有用户同意改变 Wheel 行为时才能重录 |
| 测试里访问网络（yfinance、Tavily、LLM） | 测试必须离线、可重复；用 monkeypatch 和本文的合成期权链 |
| 在服务器上打开 `OPTION_DESK_GENERAL` | 上线由用户决定 |
| 在报价、行权价、到期日、Delta 上让模型"自己算"或"自己挑" | 模型只能从候选里选 `candidate_id` |

### 0.3 提交方法（这台机器上直接 `git commit` 会失败）

本机 git 是 2.30，Cursor 会自动注入 `--trailer` 参数，导致 `git commit` 报 `unknown option trailer`。用下面的脚本提交：

```python
# 保存为 %TEMP%\commit.py，用 .venv\Scripts\python.exe %TEMP%\commit.py "标题" 运行
import subprocess, sys, tempfile
title = sys.argv[1]
msg = f"{title}\n\nCo-authored-by: Cursor <cursoragent@cursor.com>\n"
subprocess.run(["git", "add", "-A"], check=True)
with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8", newline="\n") as fh:
    fh.write(msg)
subprocess.run(["git", "commit", "-F", fh.name], check=True)
```

提交标题统一用 `feat(general): S<编号> <内容>`，例如 `feat(general): S4 strategy templates`。

### 0.4 分支

阶段 1 全部在分支 `general-phase1` 上做（`git checkout -b general-phase1`）。S14 验收通过、用户同意后再合入 main。

### 0.5 什么时候停下来问人

- 基线比对失败，而且差异不是白名单里的新增键。
- 计划里的函数名、字段名和代码实际情况对不上，又不确定怎么改。
- 同一个问题试了两次都没解决。
- 真实行情里某类候选一直生成不出来（例如 LEAPS 没有报价）。

停下来时，在 `GENERAL_DESK_LOG.md` 的当前步骤下写清现象、已经试过什么、你的猜测。

### 0.6 PowerShell 和 Windows 的坑

- PowerShell 会吞掉命令里的双引号，所以复杂的 `python -c "..."` 不要写在命令行上，写成临时 `.py` 文件再运行。
- 在 PowerShell 里写 Python 的格式化字符串（`f"{x['a']}"`）会报语法错，同样写成文件。
- 输出中文时，脚本开头加上 `sys.stdout.reconfigure(encoding="utf-8")`。

---

## 1. 已确认的决策

| 问题 | 结论 | 对阶段 1 的影响 |
| --- | --- | --- |
| 用户必须给方向吗 | **必须给** | 表单里的方向是必填项，没有默认值。接口缺方向返回 422。没有"不确定"选项 |
| DTE 范围 | **每种策略用它常用的期限** | 每个策略模板自带 DTE 窗口和目标 DTE（见 2.1），LEAPS Call 允许 270–800 天、目标 450 天；显示实际 DTE，不保证剩余满一年。用户不填 DTE |
| Wheel 入口 | **保留为默认**，通用模式作为新入口 | 新页面 `/general`，首页加第三张卡片（开关打开时才显示） |
| Finch | **晚一期** | 阶段 1 不碰 `option_desk/finch/` |
| 无限风险结构 | **不需要** | 候选生成阶段就排除；规则层再拒绝一次 `max_loss is None` |

计划里另外替用户定了几条默认值，**都标了"默认"字样，S14 验收时要请用户确认**：

- 日历门槛按策略区分（2.4），其中 FOMC 对贷方价差只作为降风险信号，不硬性 SKIP。
- 每次运行最多 3 个标的。
- 风险预算是整次运行的总额，生成候选时平均分到每个标的。

---

## 2. 参数表（S2 写成代码常量，其他步骤都从这里取）

### 2.1 策略模板与期限

| 策略（`StrategyKind`） | 方向 | DTE 窗口 | 目标 DTE | standard 版 | conservative 版 | 腿 |
| --- | --- | --- | --- | --- | --- | --- |
| `BULL_PUT_SPREAD` 牛市看跌价差（收权利金） | 看涨 | 21–60 | 35 | 卖出腿 Δ0.25 | 卖出腿 Δ0.16 | 卖 Put + 买更低行权价的 Put |
| `BEAR_CALL_SPREAD` 熊市看涨价差（收权利金） | 看跌 | 21–60 | 35 | 卖出腿 Δ0.25 | 卖出腿 Δ0.16 | 卖 Call + 买更高行权价的 Call |
| `BULL_CALL_SPREAD` 牛市看涨价差（付权利金） | 看涨 | 30–90 | 45 | 买 Δ0.50 / 卖 Δ0.25 | 买 Δ0.65 / 卖 Δ0.35 | 买 Call + 卖更高行权价的 Call |
| `BEAR_PUT_SPREAD` 熊市看跌价差（付权利金） | 看跌 | 30–90 | 45 | 买 Δ0.50 / 卖 Δ0.25 | 买 Δ0.65 / 卖 Δ0.35 | 买 Put + 卖更低行权价的 Put |
| `LONG_CALL` 买 Call | 看涨 | 30–120 | 60 | Δ0.50 | Δ0.65 | 买 Call |
| `LONG_PUT` 买 Put | 看跌 | 30–120 | 60 | Δ0.50 | Δ0.65 | 买 Put |
| `LEAPS_CALL` 长期 Call（新增枚举） | 看涨 | 270–800 | 450 | Δ0.70 | Δ0.80 | 买 Call |

补充说明：

- **Delta 都用绝对值。** `ContractQuote.delta` 对 Put 存的是绝对值（正数），见 `option_desk/chain/greeks.py` 的 `abs_put_delta`；Call 用同文件的 `call_delta`。
- **Delta 选档带宽**：贷方价差卖出腿 ±0.06；其他腿 ±0.08。复用 `screener.select_bucket(quotes, target, band)`，传入前先按到期日和 Call/Put 过滤。
- **买方的 conservative 是更深的价内**（Δ0.65、Δ0.80），不是更远的价外。价内期权的时间价值少，到期前回本所需的涨幅小。不要按卖方"越远越保守"的直觉去写。
- **贷方价差的保护腿**：行权价离卖出腿约 `spot × 5%`，在同一到期日里找最接近 `卖出行权价 ∓ 宽度` 的行权价，且必须严格在卖出腿外侧（Put 更低，Call 更高）。找不到就不生成该候选。
- **借方价差的卖出腿**：用户给了目标价时，卖出腿取最接近目标价的行权价；但它必须在买入腿外侧至少一档，否则退回按 Delta 选。
- **到期日选择**：从 `yf.Ticker(t).options` 列出的到期日里，选 DTE 落在窗口内、离目标 DTE 最近的一个；距离相同时取较早的。窗口内没有到期日，这个策略就不生成。

### 2.2 张数与资金

- **单张最大亏损**：用 `engine.build_candidate(..., contracts=1)` 先算一张，取 `max_loss`。
- **每个标的的预算**：`per_ticker_budget = view.risk_budget / 标的数`。
- **单张占用资金**：贷方价差等于单张最大亏损（即保证金）；借方价差和买方等于 `净支出 × 100`。
- **张数**：`contracts = min(floor(per_ticker_budget / 单张最大亏损), floor(view.cash / 单张占用资金), 50)`。
- 张数为 0 时，**不生成这个候选**，并在 `snapshot.notes` 里写一句"预算 $X 不足以开 1 张 Y（单张最多亏 $Z）"，中英两种语言都要写。

候选无效、直接丢弃的情况：

- 贷方价差净收入 ≤ 0，或净收入 ≥ 宽度（报价有问题）。
- 借方价差净支出 ≥ 宽度（不可能盈利）。
- 任何一条腿是 `QuoteSource.LAST`：多腿组合用成交价拼净收付不可靠，通用模式只用 NBBO。
- 卖出腿或主买入腿的 `spread_pct > 0.20`；贷方价差保护腿的 `spread_pct > 0.35`。

### 2.3 策略筛选矩阵（`eligible_kinds`）

IV 水平取 `snapshot.iv_context.regime`。`UNKNOWN` 按 `NORMAL` 处理。列表顺序就是偏好顺序，启发式按这个顺序挑。

| 方向 | `LOW` 便宜 | `NORMAL` 正常 | `HIGH` 偏贵 | `RICH` 很贵 |
| --- | --- | --- | --- | --- |
| 看涨 `bullish` | LONG_CALL, BULL_CALL_SPREAD, LEAPS_CALL | BULL_CALL_SPREAD, BULL_PUT_SPREAD, LEAPS_CALL | BULL_PUT_SPREAD, BULL_CALL_SPREAD | BULL_PUT_SPREAD, BULL_CALL_SPREAD |
| 看跌 `bearish` | LONG_PUT, BEAR_PUT_SPREAD | BEAR_PUT_SPREAD, BEAR_CALL_SPREAD | BEAR_CALL_SPREAD, BEAR_PUT_SPREAD | BEAR_CALL_SPREAD, BEAR_PUT_SPREAD |

- 每个标的最多 3 种策略 × 2 个版本，共 6 个候选，正好是上限。
- `neutral`、`volatile`、`hedge` 三个方向在 `ViewDirection` 枚举里先定义好，但阶段 1 的接口直接返回 422："第一期只支持看涨和看跌"。

### 2.4 日历门槛（按候选，不按标的）（默认）

| 策略族 | 到期前有财报 | 到期前有 FOMC | CPI、NFP、PCE |
| --- | --- | --- | --- |
| 贷方价差（BULL_PUT、BEAR_CALL） | **阻止**：候选 `blocked_reasons` 加一条 | 降风险信号 + 提示 | 降风险信号 |
| 借方价差（BULL_CALL、BEAR_PUT） | 允许，提示"财报后 IV 回落" | 仅提示 | 仅提示 |
| 买 Call、买 Put | 允许，提示 IV 回落，并作为降风险信号（启发式改为优先借方价差） | 仅提示 | 仅提示 |
| LEAPS Call | 不阻止，提示"持有期覆盖约 N 次财报" | 不提示 | 不提示 |

"窗口"指 `[as_of, 该候选的到期日]`，不是整只标的的持有期。

### 2.5 策略评分（`StrategyScore`，0–100）

| 分项 | 权重 | 计算 |
| --- | --- | --- |
| `pop` | 25 | `clamp(candidate.pop × 100)` |
| `reward_risk` | 25 | 贷方：`rr = max_profit / max_loss`，`clamp((rr − 0.15) / 0.35 × 100)`。借方、买方、LEAPS：有上限的 `rr = max_profit / max_loss`；无上限的 `rr = 到期时现价朝看对方向走 1σ 的盈亏 / 最大亏损`；都用 `clamp((rr − 0.5) / 1.5 × 100)` |
| `move` | 20 | 1σ 取到期涨跌幅 `em = 各腿平均 IV × √(DTE/365)`。贷方：`coverage = 现价到平衡点的距离 / 现价 / em`，`clamp((coverage − 0.5) × 100)`。借方、买方：`needed = 往看对方向走到平衡点所需幅度 / 现价 / em`，`needed ≤ 0` 时得 100，否则 `clamp(100 − needed × 50)` |
| `iv_fit` | 15 | `ratio = iv_context.iv_hv_ratio`。贷方 `clamp(50 + (ratio − 1) × 100)`；买方、LEAPS `clamp(50 − (ratio − 1) × 100)`；借方价差 `clamp(50 − (ratio − 1) × 50)`；`ratio` 为空时该项为 None |
| `liquidity` | 15 | 对每条腿算 `0.5 × _spread_score + 0.5 × _liq_score`（`chain/quality.py`），取最差的一条 |

- 某项为 None 时，去掉它的权重，剩下的按比例放大，与 `chain/quality.py` 的 `score_contract` 一致。
- `total` 只在同一策略族（贷方、借方、买方）内部比较，跨族的取舍交给筛选矩阵和观点。

### 2.6 降风险信号（只会改选 conservative 版本，或把借方价差排到买方前面；不会单独导致 SKIP）

- 趋势与观点相反：看涨遇到 `TrendLabel.DOWN`，看跌遇到 `TrendLabel.UP`。
- 看涨时，市场环境是 `CAUTION` 或 `RISK_OFF`。看跌时这一条不算。
- 新闻判为 `reduce`。
- 候选窗口内有 CPI、NFP、PCE；贷方价差窗口内有 FOMC。
- 贷方价差卖出腿的击穿率偏高：`breach_exceeds_delta(rate, delta)` 为真。
- 买方结构的窗口内有财报。

---

## 3. 新增和修改的文件一览

新增（全部放在 `option_desk/general/`，**不要往 `agents/desk.py` 里加代码**）：

| 文件 | 内容 | 步骤 |
| --- | --- | --- |
| `option_desk/general/__init__.py` | 一行 docstring | S2 |
| `option_desk/general/profiles.py` | 2.1 的模板参数、2.2 的常量 | S2 |
| `option_desk/general/eligibility.py` | `eligible_kinds`、`candidate_gate`、`family_of` | S2 |
| `option_desk/general/chain.py` | 到期日选择、一次拉取 Call 和 Put 两侧 | S3 |
| `option_desk/general/templates.py` | 7 种策略的候选生成 | S4 |
| `option_desk/general/score.py` | `score_strategy` | S6 |
| `option_desk/general/screen.py` | `screen_general`，组装 `TickerSnapshot` | S7 |
| `option_desk/general/desk.py` | 降风险判断、启发式、规则层、盈亏挂载、提示词、LLM 终审 | S8、S9 |
| `option_desk/general/pipeline.py` | `iter_general_desk` | S10 |
| `tests/general_fixtures.py` | BS 定价的合成期权链，以及快照构造函数 | S3 |
| `tests/test_general_*.py` | 每步对应的测试 | 各步 |
| `web/src/GeneralDesk.tsx` | 通用决策台页面 | S13 |
| `web/src/CandidateTable.tsx` | 候选表、腿表 | S13 |

修改：

| 文件 | 改什么 | 步骤 |
| --- | --- | --- |
| `option_desk/schemas.py` | 新枚举、新模型、新可选字段 | S1 |
| `option_desk/config.py` | 开关、模式、`trade_view` | S1 |
| `tests/wheel_baseline.py` | `ALLOWED_NEW_KEYS` 加新键 | S1 |
| `option_desk/payoff.py` | `expiration_payoff` 支持全部单到期日结构（`build_payoff` 不动） | S5 |
| `option_desk/rewrite.py` | `decision_changes` 加可选参数 `fields`，默认值不变 | S9 |
| `option_desk/pipeline.py` | `iter_desk` 开头按模式分流 | S10 |
| `option_desk/web/app.py`、`option_desk/web/seo.py`、`option_desk/i18n.py` | 接口、页面元信息、文案 | S11 |
| `option_desk/calendar/macro_dates.yaml` | 补 2027 年日期 | S2 |
| `web/src/types.ts`、`web/src/api.ts`、`web/src/runCache.ts`、`web/src/App.tsx`、`web/src/Home.tsx`、`web/src/i18n.ts`、`web/src/PayoffChart.tsx`、`web/src/Desk.tsx`（只加不改） | 前端 | S12、S13 |

---

## 4. 步骤

### S1 数据模型与配置（不改任何行为）

**`option_desk/schemas.py`**

```python
class DeskMode(str, Enum):
    PUT = "put"
    CALL = "call"
    GENERAL = "general"          # 新增

class StrategyKind(str, Enum):
    ...                           # 保留原有 16 个
    LEAPS_CALL = "LEAPS_CALL"     # 新增，放在最后

class ViewDirection(str, Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"           # 阶段 2
    VOLATILE = "volatile"         # 阶段 2
    HEDGE = "hedge"               # 阶段 3

class TradeView(BaseModel):
    direction: ViewDirection
    risk_budget: float            # 整次运行的最大总亏损（美元）
    cash: float
    target_price: float | None = None

class StrategyScore(BaseModel):
    total: int
    pop: int | None = None
    reward_risk: int | None = None
    move: int | None = None
    iv_fit: int | None = None
    liquidity: int
    reward_risk_ratio: float | None = None
    move_ratio: float | None = None
    hist_breach_rate: float | None = None
    hist_breach_samples: int = 0
```

增量字段，全部可选、带默认值：

- `StrategyCandidate`：`strategy_score: StrategyScore | None = None`、`blocked_reasons: list[str] = []`、`warnings: list[str] = []`。
  - **坑**：不要把现有的 `score: ContractScore | None` 改成 `ContractScore | StrategyScore` 联合类型。Pydantic 反序列化联合类型时可能挑错模型，所以单独加一个字段。
- `TickerSnapshot`：`candidates: list[StrategyCandidate] = Field(default_factory=list)`。
- `DeskRun`：`view: TradeView | None = None`。
- `ExpirationPayoff`：
  - `structure` 改为 `Structure | None = None`。
  - 新增 `kind: StrategyKind | None = None`、`breakevens: list[float] = Field(default_factory=list)`、`max_profit_unbounded: bool = False`。

**`option_desk/config.py`**

- `Settings` 新增：

  ```python
  general_enabled: bool = Field(default=False, validation_alias=AliasChoices("OPTION_DESK_GENERAL", "general_enabled"))
  trade_view: TradeView | None = None
  ```

  pydantic v2 的布尔解析接受 `on`、`off`、`true`、`1`。`config.py` 可以直接 import `option_desk.schemas`，不会循环导入，因为 `schemas.py` 不依赖 `config`。
- `_normalize_desk_mode` 允许 `general`；`apply_run_overrides` 也允许 `general`，并新增参数 `trade_view: TradeView | None = None`，传入时写到 `updates["trade_view"]`。

**`tests/wheel_baseline.py`**

- `ALLOWED_NEW_KEYS` 加上 `"candidates"`、`"view"`、`"kind"`、`"breakevens"`、`"max_profit_unbounded"`、`"strategy_score"`、`"blocked_reasons"`、`"warnings"`。
  - **坑**：`warnings` 在 `DeskRun` 上本来就有（基线里也有），白名单只放行"基线里没有的键"，不影响对它的比对，可以放心加。

**测试** `tests/test_general_schema.py`：

- `TradeView` 能从 JSON 读回。
- `Settings(desk_mode="general")` 合法，`Settings(desk_mode="xx")` 报错。
- `apply_run_overrides(..., desk_mode="general", trade_view=...)` 生效。
- `OPTION_DESK_GENERAL=on`（monkeypatch 环境变量后新建 `Settings()`）得到 `True`。

**坑**

- `DeskMode` 加了 `GENERAL` 以后，代码里所有"不是 CALL 就当 PUT"的判断都会把 general 当成 put。用 `rg "DeskMode.CALL|== \"call\"|desk_mode" option_desk` 能列出约 50 处，分布在 screener、desk、payoff、pipeline、report、finch、quality 里。**S1 不改它们**。规则是：general 快照永远不能传进 Wheel 函数；general 流程在 S10 里于 `iter_desk` 开头分流，从此只走 `option_desk/general/`。
- 前端 `types.ts` 的 `DeskMode` 类型在 S12 再改；S1 只改 Python。

---

### S2 参数、筛选矩阵、日历门槛（纯函数）

**`option_desk/general/profiles.py`**

```python
@dataclass(frozen=True)
class LegTarget:
    delta: float
    band: float

@dataclass(frozen=True)
class TemplateProfile:
    kind: StrategyKind
    family: Literal["credit", "debit", "long"]
    direction: ViewDirection
    right: OptionRight              # 主腿（卖出腿或买入腿）的 Call/Put
    min_dte: int
    max_dte: int
    target_dte: int
    primary: dict[Variant, LegTarget]          # 贷方是卖出腿，其他是买入腿
    secondary: dict[Variant, LegTarget] | None # 借方价差的卖出腿；贷方用宽度，不在这里

PROFILES: dict[StrategyKind, TemplateProfile] = {...}   # 照 2.1 表逐行填
CREDIT_WING_PCT = 0.05
MAX_LEG_SPREAD_PCT = 0.20
MAX_WING_SPREAD_PCT = 0.35
MAX_CONTRACTS = 50
MAX_CANDIDATES_PER_TICKER = 6
MAX_GENERAL_TICKERS = 3
```

**`option_desk/general/eligibility.py`**

```python
def family_of(kind: StrategyKind) -> Literal["credit", "debit", "long"]: ...
def eligible_kinds(direction: ViewDirection, regime: IvRegime) -> tuple[StrategyKind, ...]: ...  # 2.3 表
def candidate_gate(
    kind: StrategyKind,
    as_of: date,
    expiry: date,
    calendar: CalendarGate,
    lang: str,
) -> tuple[list[str], list[str], bool]:
    """返回 (blocked_reasons, warnings, reduce)，规则见 2.4。"""
```

- `candidate_gate` 只读 `calendar.earnings_dates`、`calendar.fomc_dates`、`calendar.soft_macros`，**不读 `calendar.hard_skip`**。
- 文案中英各写一份，沿用 `agents/desk.py` 里 `_L(lang, en, zh)` 的写法，可以在本文件里复制一个同样的小函数。

**`option_desk/calendar/macro_dates.yaml`**：补 2027 年的 FOMC、CPI、NFP、PCE。

- **坑（严重）**：现有文件只录到 2026-12。日期必须来自官方日程：FOMC 看 federalreserve.gov 的 FOMC calendars 页，CPI 和 NFP 看 bls.gov 的发布日程，PCE 看 bea.gov。**不许凭记忆或推算填写。** 查不到官方日期就停下来问人，并在日志里写明。没补之前，任何跨进 2027 年的窗口都会静默漏掉 FOMC。
- 加一个测试：yaml 里 FOMC 的最后一个日期 ≥ 今天 + 60 天，否则测试失败并提示"请更新 macro_dates.yaml"。这条测试同样保护 Wheel。

**测试** `tests/test_general_eligibility.py`：

- 2.3 表逐格断言，用 `pytest.mark.parametrize` 写 10 格（`UNKNOWN` 按 `NORMAL`）。
- 2.4 表逐格断言：
  - 贷方价差遇到窗口内财报会被阻止；
  - 同一个财报日在到期日之后时，不阻止；
  - LEAPS 遇到财报不阻止，但有提示；
  - 贷方价差遇到 FOMC，`reduce=True`。
- `eligible_kinds` 的结果永远不包含 `max_loss` 可能为 None 的结构。

---

### S3 拉链：一次拿到 Call 和 Put 两侧

**`option_desk/general/chain.py`**

```python
def list_expiries(ticker: str) -> list[date]: ...          # yf.Ticker(t).options，带重试
def pick_expiry(expiries: list[date], as_of: date, profile: TemplateProfile) -> date | None: ...
def load_both_sides(
    ticker: str,
    expiry: date,
    spot: float,
    as_of: date,
    settings: Settings,
) -> list[ContractQuote]: ...
```

- `load_both_sides` 对一个到期日**只调一次** `instrument.option_chain(expiry_str)`，分别遍历 `chain.calls` 和 `chain.puts`，用 `screener._row_quote(..., right="C" / "P")` 转成报价。
- 过滤参数用 `settings.model_copy(update={"max_spread_pct": MAX_WING_SPREAD_PCT})`，因为保护腿允许更宽的价差；卖出腿和主买入腿的 0.20 限制在 S4 模板里再查。
- `_row_quote` 是私有函数，直接 import 即可，不要复制一份。
- **不要用** `positions/quotes.py` 里同名的 `load_expiry_quotes`，那是持仓模块的，签名不同。

**坑**

- `instrument.options` 偶尔会返回空元组，要像 `screener._with_retry` 一样重试。
- 同一次运行里，多个策略可能选中同一个到期日。在 `screen_general` 里用一个字典 `{expiry: quotes}` 记住已经拉过的到期日，不要重复请求。
- LEAPS 到期日的行权价间距较大（常见 5 或 10），找保护腿和目标价对应的行权价时，不要假设间距是 1 或 2.5。
- `_row_quote` 会丢掉持仓量和成交量都低于 `min_open_interest` 的合约。LEAPS 的远价外合约常被丢掉，这是预期行为。
- 一个标的大约要拉 3～4 个到期日，每个 0.5～1.5 秒。整次运行最多 3 个标的。

**`tests/general_fixtures.py`（这一步建，后面所有测试都用它）**

```python
def synthetic_chain(spot=100.0, iv=0.40, as_of=date(2026, 12, 1), dtes=(7, 35, 49, 63, 400),
                    step=2.5, leaps_step=5.0, oi=500, volume=100) -> dict[date, list[ContractQuote]]:
    """每个到期日、每个行权价都生成 C 和 P。mid 用 chain.greeks.option_price，
    bid/ask = mid ∓ max(0.02, mid*0.03)，delta 用 chain.greeks 的 call_delta / abs_put_delta，right 必填。"""
```

- 行权价范围取 `spot × 0.5` 到 `spot × 1.5`。`dte ≥ 270` 时用 `leaps_step`。
- **坑**：日期一律用 `as_of + timedelta(days=dte)`，不要写 `date(2026, 9, 4 + dte)`，阶段 0 就在这里踩过跨月的坑。

**测试** `tests/test_general_chain.py`：

- 用 monkeypatch 把 `option_desk.general.chain.yf.Ticker` 替换成假对象：`options` 返回字符串元组；`option_chain(exp)` 返回带 `calls` 和 `puts` 两个 DataFrame 的对象。
- 断言：每个到期日只调用一次 `option_chain`；两侧都有报价；`pick_expiry` 选最接近目标 DTE 的到期日，距离相同时选较早的，窗口外的到期日不选。

---

### S4 策略模板

**`option_desk/general/templates.py`**

```python
def build_template_candidates(
    *,
    ticker: str,
    spot: float,
    view: TradeView,
    kind: StrategyKind,
    quotes: list[ContractQuote],      # 只含该 kind 选中的那个到期日的两侧报价
    per_ticker_budget: float,
    settings: Settings,
) -> tuple[list[StrategyCandidate], list[str]]:
    """返回 (候选列表, notes)。按 [STANDARD, CONSERVATIVE] 顺序生成，最多 2 个。"""
```

每种策略的算法：

1. 按 `profile.right` 和到期日过滤出可用报价。主腿用 `select_bucket(pool, target.delta, target.band)` 选。
2. 生成另一条腿：
   - **贷方价差**：宽度 `w = spot × CREDIT_WING_PCT`；目标行权价 `K_short − w`（Put）或 `K_short + w`（Call）。在同一到期日、同一 Call/Put 方向、严格位于卖出腿外侧的报价里，取行权价最接近目标的一个。
   - **借方价差**：卖出腿用 `profile.secondary[variant]` 按 Delta 选，必须严格位于买入腿外侧（Call 更高，Put 更低）。用户给了 `target_price` 时，改为取外侧行权价里最接近目标价的一个。
   - **买方和 LEAPS**：只有一条腿。
3. 检查报价：所有腿都是 `QuoteSource.NBBO`；卖出腿和主买入腿 `spread_pct ≤ 0.20`；保护腿 `spread_pct ≤ 0.35`。
4. 用 `contracts=1` 调一次 `engine.build_candidate`，按 2.2 算出张数，再用真实张数调一次。张数为 0 时写入 notes，不生成候选。
5. `capital_required`：贷方等于 `max_loss`；借方和买方等于 `−net_premium × 100 × 张数`。注意借方的 `net_premium` 是负数。
6. `r` 和 `q` 取 `settings.risk_free_rate` 和 `settings.dividend_yield`，传给 `build_candidate`。
7. 两个版本选中完全相同的腿时（同样的行权价），只保留 standard。

**坑**

- `select_bucket` 会优先选 NBBO 报价，但不会过滤掉 LAST，第 3 步必须自己检查。
- `engine.build_candidate` 的 `candidate_id` 由策略、版本和近月到期日组成。同一个标的的同一个策略只会有一个到期日，所以编号唯一。
- `variant` 是 `Variant` 枚举，不是 `DeltaBucket`。不要把 `DeltaBucket` 混进 general 代码。
- 借方价差的 `max_profit` 是有限值；买 Call 和 LEAPS 的 `max_profit` 为 None（无上限），这是正常的。
- 贷方价差必须验证 `max_loss` 为正，且 `max_profit` 为正。

**测试** `tests/test_general_templates.py`（用合成期权链）：

- 7 种策略都能生成 standard 和 conservative 两个版本，腿的方向、Call/Put 和行权价相对位置都正确。
- 张数随预算缩放；预算太小时没有候选，notes 里有说明。
- 有一条腿换成 LAST 报价时，不生成候选。
- 保护腿价差在 0.20 到 0.35 之间时仍然生成，超过 0.35 不生成。
- 借方价差给了 `target_price` 时，卖出腿行权价最接近目标价，并且位于买入腿外侧。
- 所有候选都满足 `max_loss is not None` 和 `capital_required > 0`。

---

### S5 盈亏图支持全部单到期日结构

**`option_desk/payoff.py` 的 `expiration_payoff`（`build_payoff` 不动）**

- 不再因为 `structure_for(kind)` 返回 None 就直接返回 None。改为：所有腿到期日相同就正常计算；腿的到期日不同时返回 None，日历价差和对角价差留到阶段 3。
- 填写新字段：`kind=candidate.kind`；`breakevens=[round(x, 4) for x in 真实平衡点]`；`max_profit_unbounded = 右端斜率 > 0`。
- **`loss_limited` 改成 `left <= 0 and right >= 0`**（原来是 `left == 0`）。
  - 原因：买 Put 的左端斜率是 −1（股价越低越赚），按原写法会被判成"亏损一直到股价归零"，界面文案就错了。
  - 对 Wheel 的影响：CSP 和备兑的左端斜率是 +1，牛市看跌价差是 0，新旧写法结果相同，基线不变。
- 买方结构没有卖出腿时，`short_strike` 取第一条腿的行权价。字段名不改，界面在 S13 用腿表展示。

**测试** `tests/test_general_payoff.py`：

- 买 Call：`max_profit_unbounded` 为真，`loss_limited` 为真，`max_loss` 等于净支出。
- 买 Put：`loss_limited` 为真。
- 熊市看涨价差：有两个有限值，`breakevens` 只有一个。
- 到期日不同的两条腿：返回 None。
- 跑基线：Wheel 盈亏图的数值不变，只多出白名单里的键。

---

### S6 策略评分

**`option_desk/general/score.py`**

```python
def score_strategy(
    candidate: StrategyCandidate,
    *,
    spot: float,
    direction: ViewDirection,
    iv_hv_ratio: float | None,
    closes: list[float],
) -> StrategyScore: ...
```

- 公式见 2.5，用 `chain/quality.py` 的 `clamp`、`_spread_score`、`_liq_score`。
- **贷方价差卖出腿的击穿率**：
  - `historical_breach_rate(closes, cushion, trading_days(dte), mode)`，`mode` 对 Put 卖出腿传 `DeskMode.PUT`，Call 卖出腿传 `DeskMode.CALL`；`cushion` 用 `quality.cushion_pct(spot, strike, mode)`。
  - 这里按"腿的 Call/Put"选 `mode`，不是按决策台模式。这是 general 代码里唯一允许出现 `DeskMode.PUT` 和 `DeskMode.CALL` 的地方。
- 无上限的 `reward_risk`：用 `engine.expiration_pnl` 在 `spot × (1 ± em)` 处计算。看涨用 `+`，看跌用 `−`。

**坑**

- `closes` 只有约 8 个月（`fetch_closes` 默认 `8mo`）。60 天以上的窗口样本会不足 40 个（`MIN_BREACH_SAMPLES`），函数返回 None，这是正常的，不要为此去改样本门槛。
- `em` 里的 DTE 用候选自己的 DTE，不要用 `iv_context.expected_move_dte`。

**测试**：

- 手算一个牛市看跌价差和一个买 Call 的各项分数，并与函数结果比对，用 `pytest.approx`。
- 缺少 IV/HV 比值时 `iv_fit` 为 None，`total` 按剩余权重归一。
- 流动性取最差的那条腿。

---

### S7 组装 general 快照

**`option_desk/general/screen.py`**

```python
def assemble_general_snapshot(
    *,
    ticker: str,
    spot: float,
    as_of: date,
    view: TradeView,
    quotes_by_expiry: dict[date, list[ContractQuote]],
    closes: list[float],
    calendar: CalendarGate,
    settings: Settings,
    n_tickers: int,
) -> TickerSnapshot:
    """纯函数，不联网。测试直接调它。"""

def screen_general(ticker: str, as_of: date, settings: Settings, view: TradeView, n_tickers: int) -> TickerSnapshot:
    """联网版：取现价、列到期日、按 profile 选到期日并拉链、取收盘价、取日历，然后调 assemble_general_snapshot。"""
```

`assemble_general_snapshot` 的步骤：

1. **IV 上下文**：只用离 35 天最近、且 DTE ≥ 21 的那个到期日的报价调 `build_iv_context`。
   - **坑**：不能把所有到期日的报价混在一起传进去。`pick_atm` 会在所有报价里找最接近现价的行权价，可能选中 LEAPS，IV 和 1σ 就都错了。
2. **趋势**：`build_trend_context(spot, closes)`。
3. **筛选**：`eligible_kinds(view.direction, iv_context.regime 或 UNKNOWN)`。
4. **生成候选**：对每个可选策略，用 `quotes_by_expiry[pick_expiry(...)]` 调 `build_template_candidates`，每个标的的预算用 `view.risk_budget / n_tickers`。
5. **日历门槛**：对每个候选调 `candidate_gate`，把结果写进 `blocked_reasons` 和 `warnings`。
6. **评分**：对每个候选调 `score_strategy`，写进 `strategy_score`。
7. **截断**：总数超过 6 个时，按筛选矩阵顺序截断，standard 在前。
8. **生成快照**：`TickerSnapshot(mode=DeskMode.GENERAL, buckets={}, candidates=..., calendar=...)`。
   - **坑（严重）**：`calendar.hard_skip` 必须设为 `False`，`hard_reasons` 必须为空，只保留各类日期。`evaluate_calendar` 用的持有期结束日是所有候选里最晚的到期日，LEAPS 能到两年后。如果保留 `hard_skip=True`，前端和任何误用它的代码都会把整只标的判成 SKIP。

`screen_general` 的日历：调 `evaluate_calendar(ticker, as_of, 最晚到期日, settings)`，再按上面第 8 步改掉 `hard_skip` 和 `hard_reasons`。

**测试** `tests/test_general_screen.py`（合成期权链，不联网）：

- 看涨、IV 便宜时，候选种类和顺序与 2.3 表一致，总数不超过 6 个。
- 财报日落在 35 天到期日之前时，贷方价差候选带 `blocked_reasons`，LEAPS 不受影响。
- `calendar.hard_skip` 为 False。
- IV 上下文来自约 35 天的到期日：在合成期权链里给 LEAPS 设一个不同的 IV，断言 `iv_context.atm_iv` 不等于 LEAPS 的 IV。

---

### S8 降风险判断、启发式、规则层、盈亏挂载

**`option_desk/general/desk.py`（第一部分）**

```python
def general_reduce(snap, candidate, market, view, events) -> list[str]: ...   # 2.6，返回原因列表，空列表表示没有
def heuristic_general_desk(snapshots, events, view, lang, market) -> DeskOutput: ...
def enforce_general_rules(output, snapshots, events, view, lang) -> DeskOutput: ...
def attach_general_payoffs(output, snapshots) -> DeskOutput: ...
```

**启发式**（每个标的）：

- 按 `eligible_kinds` 的顺序遍历。如果是买方结构，且窗口内有财报，就把同方向的借方价差排到它前面。
- 对每个策略：
  - 存在降风险信号时，按 conservative、standard 的顺序找；否则按 standard、conservative 的顺序找。
  - 跳过带 `blocked_reasons` 的候选，也跳过放进去会超出剩余预算或剩余现金的候选。
  - 第一个满足条件的候选就是 OPEN。
- 都不满足时 SKIP，理由写清是"全部被财报阻止"、"预算不足"还是"没有候选"。
- `why` 的写法参考 `agents/desk.py` 的 `heuristic_desk`：先写选了什么，再写降风险原因，中英两份。

**规则层**（逐条检查，顺序不能变）：

1. 标的不在快照里，或者重复出现：丢弃这条决策。
2. `CLOSE_EARLY`：改为 SKIP，理由是"这里没有持仓数据"。
3. 模型给的是 SKIP：保留，清空 `candidate_id`、`structure`、`contract_id`。
4. 找候选：先用 `candidate_id` 精确匹配；不行就去掉首尾空格、忽略大小写再匹配；还找不到就 SKIP，理由是"候选不存在"。
5. 候选有 `blocked_reasons`：SKIP，理由就是这些原因。
6. 候选策略不在 `eligible_kinds(view.direction, regime)` 里：SKIP。必须现场重新计算，不能相信快照或模型给的值。
7. 该标的有新闻判为 `skip`：SKIP。判为 `spread_only` 且候选是买方或 LEAPS：SKIP。
8. `contracts < 1`，或者 `max_loss` 为 None：SKIP。
9. 累计的 `capital_required` 超过 `view.cash`，或者累计的 `max_loss` 超过 `view.risk_budget`：SKIP。按决策顺序累加。
10. 放行：
    - `structure = structure_for(kind)`，新策略会是 None；
    - `contract_id` 取第一条卖出腿，没有卖出腿就取第一条腿；
    - `candidate_id` 用规范化后的编号；
    - `delta_bucket = None`。
11. 模型漏掉的标的补一条 SKIP。

**盈亏挂载**：按 `candidate_id` 找到候选，调 S5 的 `expiration_payoff(candidate, snap.spot)`。

**坑**

- 不要调用 `payoff.attach_payoffs` 和 `build_payoff`，那是 Wheel 的，它们靠 `delta_bucket` 找档位，general 决策没有档位。
- `TickerDecision` 的 `assignment_ok` 默认为 True。general 模式不涉及被指派接股，保持默认，界面上不要显示这一项。
- 理由文案要和 Wheel 的规则层同样直白，例如"已拒绝开仓：这个候选不存在。"

**测试** `tests/test_general_desk.py`：

- 规则层每条拒绝分支各写一个测试，覆盖 11 条中的 1–9。
- 编号大小写不同或带空格时仍然放行。
- 两个标的时，第二个因为预算用完而被拒绝。
- 启发式：降风险时选 conservative；有财报时买 Call 让位给牛市看涨价差；全部被阻止时 SKIP 并写明原因。
- 降风险信号单独出现时，从来不会导致 SKIP。可以做成参数化测试，遍历每一种信号。

---

### S9 模型终审

**`option_desk/general/desk.py`（第二部分）**

```python
class GeneralLLMDecision(BaseModel):
    ticker: str
    action: DeskAction
    candidate_id: str | None = None
    why: str

class GeneralLLMResult(BaseModel):
    decisions: list[GeneralLLMDecision]
    portfolio_note: str = ""

GENERAL_SYSTEM = """..."""     # 见下
def general_prompt(snapshots, events, view, market) -> str: ...
def trace_general_desk(snapshots, events, view, settings, llm, market) -> DeskTrace: ...
```

- `DeskTrace` 从 `option_desk.agents.desk` import，结构相同。
- `trace_general_desk` 照 `agents/desk.py` 的 `trace_desk` 写：
  - `llm is None` 时走启发式；
  - 否则调 `invoke_structured_traced(llm, GeneralLLMResult, messages, provider=settings.llm_endpoint().provider)`；
  - 出错时退回启发式，并在 `portfolio_note` 写明；
  - 最后依次调 `enforce_general_rules` 和 `attach_general_payoffs`。
- 模型的输出转成 `TickerDecision(ticker=..., action=..., candidate_id=..., why=...)`。
- **`option_desk/rewrite.py`**：给 `decision_changes` 加参数 `fields: tuple[str, ...] = _FIELDS`，默认值不变。general 流程调用时传 `("action", "candidate_id")`。

**`GENERAL_SYSTEM` 的草稿（英文，规则要逐条保留）**

```text
You are the portfolio manager of a US equity options desk that trades defined-risk directional structures.

The user has stated a direction and a total risk budget. Universe is only the tickers in the snapshot.
You MUST pick candidate_id from the listed candidates, copied exactly. Never invent a strike, expiry, leg, or quantity.
Every number (premium, max profit, max loss, breakevens, probability) is precomputed; use them, do not recompute.

Hard rules:
- A candidate marked blocked=yes cannot be opened. Pick another candidate for that ticker or SKIP.
- Events labeled skip: SKIP that ticker. Events labeled spread_only: only spreads, never a single long option.
- Total max_loss across OPEN decisions must not exceed the risk budget; total capital must not exceed cash.
- SKIP is allowed only for: every candidate blocked; an event labeled skip; no candidate fits budget or cash; or a stock-specific reason against the user's direction that you must name. Start why with the rule that forced the SKIP.
- Reduce signals never justify SKIP, alone or stacked: trend against the view, market CAUTION/RISK_OFF on a bullish view, soft macro, FOMC in a credit spread window, hist_breach_elevated=yes, events labeled reduce, earnings in a long option window. Handle them by choosing the conservative variant, or a debit spread instead of a single long option.
- iv_regime is this ticker's option IV versus its 20-day realized vol. LOW favors buying premium; HIGH/RICH favors selling premium. The listed candidates already respect this.
- score is a 0-100 ranking aid within one family (credit, debit, long). Do not compare scores across families.
- pop is the probability of finishing with any profit under a driftless lognormal at current IV. It is not a forecast.
- LEAPS_CALL is a long-dated stock substitute; say so, and mention it holds through several earnings reports.
- Long options and debit spreads lose value if IV falls after earnings; say so when earnings are in the window.
- In why, name the structure, strikes, expiry, max loss, and the main reason in plain language.
```

**`general_prompt` 每个候选的写法**（每个候选占一段）：

```text
NVDA spot=125.53 iv_regime=normal trend=down market=caution
  view: bullish; risk budget $2,000 total; cash $50,000; target price none
  candidates:
  [NVDA-BULL_PUT_SPREAD-standard-20261225] family=credit exp=2026-12-25 dte=33 contracts=2
    legs: short P115 mid=2.10 delta=0.25 iv=0.42 | long P110 mid=1.20 delta=0.17 iv=0.45
    net=+0.900/sh max_profit=$180 max_loss=$820 breakevens=114.10 pop=0.71 capital=$820
    score=72 (pop 71, rr 55, move 80, iv 60, liq 90) hist_breach=0.120 ratio_to_delta=0.48 hist_breach_elevated=no
    blocked=no warnings=FOMC 2026-12-09 in window
  events:
    reduce/gap ...
```

**坑**

- 编号要原样抄写。DeepSeek 偶尔会改大小写或漏掉日期，所以规则层的第 4 条做了宽松匹配。**不要**为了省 token 改用 `[A]`、`[B]` 这类别名，模型会把别名本身当编号输出。
- `invoke_structured_traced` 在 DeepSeek 上走 `json_mode`，提示词里必须出现小写的 `json` 一词。现有代码会追加 `JSON_HINT`，确认没被去掉即可。
- `GeneralLLMResult` 要保持扁平，不要嵌套腿或数字，否则 json_mode 的解析失败率会上升。
- 系统提示词末尾要拼上 `language_instruction(lang)`，和 Wheel 一样，否则中文用户会收到英文理由。
- 测试里用假的 LLM，可以照抄 `tests/test_trace.py` 里的写法，不要调用真实模型。

**测试** `tests/test_general_trace.py`：

- 假 LLM 返回合法编号：放行，`changes` 里只有 `action` 和 `candidate_id` 两个字段。
- 假 LLM 返回编造的编号：SKIP。
- 假 LLM 抛异常：退回启发式，`portfolio_note` 里写明了失败。
- 提示词快照测试：用固定的合成快照生成提示词，断言其中包含编号、`blocked=` 和 `hist_breach_elevated=`。

---

### S10 流水线

**`option_desk/general/pipeline.py`**

```python
def iter_general_desk(tickers, as_of, settings) -> Iterator[StreamEvent]: ...
```

- 事件类型和顺序与 `option_desk/pipeline.py` 的 `iter_desk` 完全一致：`run_started`、`regime_started`、`regime_done`、`screen_started`、`screen_done`、`calendar_started`、`calendar_done`、`scout_*`、`desk_started`、`desk_done`、`run_finished`。前端的 `applyEvent` 靠这些类型拼时间线。
- `run_started` 额外带 `mode="general"` 和 `view=view.model_dump(mode="json")`。
- `screen_done` 里的快照已经包含日历门槛（S7 在拉链后直接取了日历）。`calendar_done` 仍然要发出，带上 `calendar`，消息写"已按每个候选的到期日检查财报和 FOMC"。
- **新闻侦察**：复用 `scout_queries`、`search_web`、`classify_scout_hits`，传入的 settings 改为 `settings.model_copy(update={"min_dte": 21, "max_dte": 60})`。这样缓存键和 Wheel 分开，提示词里的持有期也更接近贷方价差。
  - **已知限制**：新闻分类提示词里仍写着"3-9 DTE cash-secured put desk"。阶段 1 不改，见禁区。
- `run_finished` 里的 `DeskRun`：`mode=DeskMode.GENERAL`，`cash=view.cash`，`view=view`，`shares=None`，`cost_basis=None`。

**`option_desk/pipeline.py`**：在 `iter_desk` 的 `try` 块里、算出 `settings` 和 `lang` 之后，立刻分流：

```python
if settings.desk_mode == "general":
    yield from iter_general_desk(tickers, as_of, settings)
    return
```

- **坑**：这段必须放在 `try` 里面，否则 general 出错时不会发 `run_error`。
- **坑**：`settings.trade_view` 为 None 时，直接发 `run_error`，消息是"缺少观点"。

**测试** `tests/test_general_pipeline.py`：照 `tests/test_pipeline_events.py` 的写法，monkeypatch 掉 `screen_general`、`fetch_market_regime`、`search_web`、`classify_scout_hits`、`make_llm`。断言事件顺序、`run_finished` 里 `run.mode == "general"`、决策带 `candidate_id`。

---

### S11 接口

**`option_desk/web/app.py`**

- `RunBody`：
  - `mode` 改为 `Literal["put", "call", "general"]`；
  - 新增 `direction: Literal["bullish", "bearish", "neutral", "volatile", "hedge"] | None = None`、`risk_budget: float | None = None`、`target_price: float | None = None`。
- 新函数 `_validate_general(body, lang) -> tuple[list[str], TradeView]`，检查顺序：
  1. `get_settings().general_enabled` 为假：返回 404，`detail=t(lang, "web_general_disabled")`；
  2. 标的数量 ≤ `MAX_GENERAL_TICKERS`（3）；
  3. `direction` 为空：422，`web_direction_required`；
  4. 方向不是 bullish 或 bearish：422，`web_direction_unsupported`；
  5. `cash` 在 1000 到 10,000,000 之间；
  6. `risk_budget` 在 100 到 `cash` 之间：`web_budget_range`；
  7. `target_price` 仅限单标的；为空或为正的有限美元金额。多标的传目标价返回 422。
- `create_run`：`body.mode == "general"` 时走 `_validate_general`，再调 `_iter_sse(..., mode="general", view=view)`；其他模式完全不变。
- `_iter_sse` 新增参数 `view: TradeView | None = None`。general 模式下调 `apply_run_overrides(get_settings(), tickers=..., cash=view.cash, language=..., desk_mode="general", trade_view=view)`，不传 `delta`。
- `/api/me` 的返回里加 `"general": settings.general_enabled`，在 `_defaults` 里加。

**`option_desk/i18n.py`**：中英两边都加上面用到的 `web_*` 键。`tests/test_i18n.py` 会检查两边的键完全一致。

**`option_desk/web/seo.py`**：`_PAGES` 加 `/general` 的中英标题和描述。**不要加进 `_SITEMAP_PATHS`**，beta 期间不让搜索引擎收录。`tests/test_seo.py` 会遍历 `sitemap_paths()`，不加就不影响它。

**测试** `tests/test_general_api.py`（FastAPI `TestClient`，monkeypatch `iter_general_desk`）：

- 开关关闭时返回 404。
- 缺方向、方向是 neutral、预算超过现金、4 个标的时都返回 422，且中英文提示都正确。
- 合法请求返回 SSE 流。
- `put` 和 `call` 两种模式的请求行为不变（现有测试覆盖）。

---

### S12 前端基础设施

- **`web/src/types.ts`**：
  - `DeskMode` 加 `"general"`；
  - 新类型 `TradeView`、`StrategyScore`、`OptionLeg`、`StrategyCandidate`；
  - `TickerSnapshot.candidates?: StrategyCandidate[]`；`DeskRun.view?: TradeView | null`；
  - `ExpirationPayoff` 的 `structure: string | null`，新增 `kind?`、`breakevens?`、`max_profit_unbounded?`；
  - `Defaults.general?: boolean`；`DecisionChange["field"]` 加 `"candidate_id"`。
  - **坑**：`structure` 变成可空后，`PayoffChart.tsx` 和 `Desk.tsx` 里 `payoff.structure === "..."` 的写法仍然能编译。但凡是把它当字符串用的地方（例如 `.toLowerCase()`），`tsc` 都会报错，要逐个处理。
- **`web/src/api.ts`**：`startRun` 的 body 类型加 `mode: "general"`、`direction`、`risk_budget`、`target_price`。
- **`web/src/runCache.ts`**：
  - `CachedRun.mode` 加 `"general"`，新增可选字段 `direction`、`riskBudget`、`targetPrice`；
  - `parse` 里放行 `general`，并且 general 必须带合法的 `direction`；
  - **不要改 `VERSION`**，改了会让 put 和 call 用户已有的缓存全部失效。
- **`web/src/App.tsx`**：
  - 已知路径加 `/general`；标题加 `app.titleGeneral`；
  - `/general` 渲染 `<GeneralDesk key={...} defaults={defaults} />`；
  - `defaults.general` 为假时，把 `/general` 重定向到 `/`。
- **`web/src/Home.tsx`**：`defaults.general` 为真时，显示第三张卡片"通用期权决策台（Beta）"。
- **`web/src/i18n.ts`**：
  - 新增 `general.*` 命名空间（标题、说明、方向、看涨、看跌、风险预算及说明、现金、目标价及说明、开始、Beta 标记、无候选、被阻止、提示）；
  - 新增 `kind.*`，覆盖 7 种策略的中英名称；
  - 新增 `desk.changeCandidate`；`home.generalTitle`、`home.generalBody`、`home.generalAction`；`app.titleGeneral`。
  - **坑**：`en` 的类型是 `NestedStrings<typeof zh>`，`zh` 加了键而 `en` 没加，`tsc` 会报错，这是好事，不要用 `as any` 绕过。
- **`web/src/Desk.tsx`**：只做两处增量：`CHANGE_FIELD` 加 `candidate_id: "desk.changeCandidate"`；`StepCard` 的 `mode` 类型放宽到 `"put" | "call" | "general"`。
  - 在 `StepCard` 里，`mode === "general"` 且快照有 `candidates` 时，渲染 `<CandidateTable snapshot={...} />` 代替 `<Buckets>`。其他分支一行都不改。

---

### S13 通用决策台页面

**`web/src/GeneralDesk.tsx`**：结构照抄 `Desk.tsx` 的 `Desk` 组件，包括表单、时间线、缓存和中止。不同之处：

- **表单**：
  - 标的：复用 `TickerCombobox`；
  - **方向**：两个按钮"看涨"和"看跌"，**默认都不选**，没选时开始按钮不可用；
  - 风险预算：必填，默认空，输入框下写"整次运行最多愿意亏多少"；
  - 现金：默认取 `defaults.cash`；
  - 目标价：仅单标的可选；切换到多标的时清空并禁用。
  - 不要 Delta 输入框。
- **用户气泡文案**，例如："看涨 NVDA · 风险预算 $2,000 · 现金 $50,000"。
- **时间线**：复用 `StepCard`，传 `mode="general"`。
- **结论卡片**（新组件，不要复用 `VerdictCard`，它和 Wheel 绑得很紧）：
  - 内容：标的、OPEN 或 SKIP、策略名（`kind.*`）、到期日、腿表、净收入或净支出、最大盈利（无上限时显示"无上限"）、最大亏损、平衡点（可能有多个）、盈利概率、占用资金、组合 Greeks、`why`；
  - 下面放 `PayoffChart`。
  - **不要放"记入持仓"按钮**，持仓多腿化在阶段 4。现有的 `positions/fromDesk.ts` 只认 CSP 和备兑，传进去会存出错误数据。

**`web/src/CandidateTable.tsx`**：

- 每个候选一行，包括策略、版本、到期日（DTE）、腿摘要（例如"卖 P115 / 买 P110"）、净收付、最大亏损、盈利概率和评分；
- 被阻止的候选整行置灰，并显示原因；有提示时显示一个小标记。
- 上方复用 `QualityPanel`。它的 `mode` 参数只决定趋势警示的方向：看涨传 `"put"`，看跌传 `"call"`，这样"趋势与观点相反"的高亮才正确。在调用处写一行注释说明这层映射。

**`web/src/PayoffChart.tsx`**：

- 新增可选 props `strikes?: number[]`；
- 有 `payoff.breakevens` 时画全部平衡点，没有就只画 `payoff.breakeven`；
- 有 `strikes` 时按它画行权价刻度；
- `max_profit_unbounded` 为真时，最大盈利显示"无上限"；
- 策略名按 `payoff.kind` 映射到 `kind.*`，没有 `kind` 时沿用原来的三种结构判断；
- `credit_per_share < 0` 时显示"净支出"；
- Wheel 页面不传这些新 props，显示效果必须不变。

**样式**：沿用 `index.css` 里已有的类（`ticket`、`bucket-table`、`quality-stat`），新类加在文件末尾。移动端宽度下表格横向滚动，和现有的档位表一样。

**验收**：

- 本地 `npm run dev` 并启动后端，环境变量设 `OPTION_DESK_GENERAL=on`。
- 中英文各走一遍看涨和看跌。
- 刷新页面后，缓存的结果能恢复。
- 打开 `/put` 和 `/call`，确认显示和以前完全一样。

---

### S14 真实行情验收、文档、合并

**真实行情脚本**：写成临时 `.py` 文件，不要提交。用真实的 `screen_general` 加 `trace_general_desk`，需要 DeepSeek key，本地 `.env` 里有。

| 场景 | 期望 |
| --- | --- |
| NVDA 看涨，预算 2000，现金 50000 | 4～6 个候选，结论是 OPEN，编号属于看涨策略 |
| NVDA 看跌，同上 | 编号属于看跌策略 |
| 同一请求连跑 4 次（开启新闻缓存） | 4 次的 `candidate_id` 相同 |
| AAPL 看涨，预算 150 | 大部分候选因预算不足不生成，结论 SKIP，理由写明预算 |
| 一只 35 天内有财报的标的，看涨 | 贷方价差被阻止，结论是借方价差或买方 |
| 单标的完整流程耗时（冷、热新闻缓存均计入） | Beta 准入：每次 ≤30 秒；≤25 秒作为日常优化目标，不是硬门槛。 |

**计时口径（2026-11-30 修订）**：用新建的新闻缓存连续跑 NVDA 看涨 4 次、NVDA 看跌 1 次、AAPL 小预算 1 次、两个财报场景各 1 次。每次从启动真实后端流水线计到收到最终结论，包含行情、新闻搜索、分类、风控及终审，不含浏览器传输。按原始耗时逐次判定，分别报告 25 秒和 30 秒的达标数；不只看平均值，也不剔除冷启动。缺行情、未完成或预定用例缺失单列，不作为成功样本。这里的 30 秒不是请求超时；超过时仍应跑完风控并记录。

**文档**：

- `docs/GENERAL_DESK_LOG.md`：加"阶段 1"小节，内容包括做了什么、偏离计划的地方、验收结果、已知限制、阶段 2 的入口，并更新总进度表。
- `docs/PROGRESS.md`：加一条记录。
- `.env.example`：加上 `OPTION_DESK_GENERAL=off` 和一行说明。

**合并**：用户确认后，把 `general-phase1` 合并到 main。部署按本地 `线上更新流程.md` 走，**服务器的 `.env` 保持 `OPTION_DESK_GENERAL` 关闭**，等用户决定。

---

## 5. 坑总表（按严重程度）

| 编号 | 坑 | 后果 | 在哪一步处理 |
| --- | --- | --- | --- |
| P1 | `macro_dates.yaml` 只录到 2026-12 | 跨年窗口静默漏掉 FOMC，Wheel 也受影响 | S2，必须用官方日期 |
| P2 | 按标的判断 `hard_skip` | LEAPS 两年窗口使所有策略都被 SKIP | S2、S7：按候选判断，general 快照的 `hard_skip` 恒为 False |
| P3 | 很多地方写的是"不是 call 就当 put" | general 静默落进卖 Put 逻辑 | S10 在入口分流；general 快照不能传给 Wheel 函数 |
| P4 | `build_iv_context` 混用多个到期日 | IV 水平和 1σ 错误，筛选矩阵选错策略 | S7 只用约 35 天的到期日 |
| P5 | 用成交价（LAST）拼多腿净收付 | 净收付和最大亏损失真 | S4 只用 NBBO |
| P6 | 改了 Wheel 的提示词、schema、规则层或 `_FIELDS` | 线上用户的结论变化，基线失败 | 禁区 |
| P7 | 重录基线来让测试通过 | 掩盖 Wheel 行为变化 | 禁区，只改白名单 |
| P8 | 模型改写编号 | 合法决策被拒成 SKIP | S8 宽松匹配；不用别名 |
| P9 | `loss_limited` 对买 Put 判断错 | 界面显示"跌到 0 才亏完" | S5 改成 `left <= 0` |
| P10 | `ContractScore` 和 `StrategyScore` 做成联合类型 | 反序列化挑错模型 | S1 用单独字段 |
| P11 | 把 general 决策存进持仓 | 持仓数据错误 | S13 不放按钮 |
| P12 | 改 `runCache` 的 `VERSION` | 老用户缓存全部失效 | S12 不改版本号 |
| P13 | 买方的 conservative 写成更远的价外 | 与"保守"含义相反 | 2.1 说明 |
| P14 | Put 的 Delta 当成负数处理 | 选错行权价 | 2.1：报价里存的是绝对值 |
| P15 | 同一到期日重复拉链 | 慢、容易被限流 | S3、S7 按到期日缓存 |
| P16 | 测试访问网络 | 测试不稳定 | 用合成期权链和 monkeypatch |
| P17 | 按 `date(…, day + n)` 构造日期 | 跨月报错 | S3 用 `timedelta` |
| P18 | `iter_desk` 的分流写在 `try` 外 | general 出错没有 `run_error` | S10 |
| P19 | 新闻分类提示词仍是 3–9 天 CSP 的口径 | 对长周期策略的事件判断偏保守 | 已知限制，阶段 2 再改 |
| P20 | 美式期权和股息 | BS 是欧式模型，深度价内的 Put 和高股息股的 LEAPS 估值有偏差 | 已知限制，界面写"估算" |
| P21 | `TickerDecision.structure` 对新策略为 None | 旧代码把它当字符串用时会出错 | S12 前端判空；Python 侧不让 general 决策进入 `report.py` |
| P22 | `en` 漏加文案键 | `tsc` 报错 | 正常修复，不用 `as any` |
| P23 | PowerShell 引号和编码 | 命令执行失败或中文乱码 | 0.6 |
| P24 | `git commit` 报 trailer 错误 | 提交失败 | 0.3 |

---

## 6. 阶段 1 不解决的事（写进验收说明里）

- Finch 不支持通用模式（下一期）。
- 中性、波动率、持股保护方向（阶段 2、3）。
- 日历价差和对角价差（阶段 3）。
- 通用决策不能记入持仓（阶段 4）。
- 盈亏图只有到期曲线，没有 T+0 曲线。LEAPS 的中途价值看组合 Greeks。
- CLI 和 Markdown 报告不支持通用模式。

---

## 7. 步骤进度（执行者每做完一步更新这里）

| 步骤 | 内容 | 状态 | 提交 | 备注 |
| --- | --- | --- | --- | --- |
| S1 | 数据模型与配置 | 完成 | `2763e61` | 261 项测试；Wheel、TS 通过 |
| S2 | 参数、筛选矩阵、日历门槛、2027 宏观日期 | 完成 | `bf4423f` | 308 项测试；Wheel、TS 通过 |
| S3 | 拉链与合成期权链 | 完成 | `2671eed` | 319 项测试；Wheel、TS 通过 |
| S4 | 策略模板 | 完成 | `ed5ac27` | 358 项测试；Wheel、TS 通过 |
| S5 | 盈亏图通用化 | 完成 | `1ad510b` | 361 项测试；Wheel、TS 通过 |
| S6 | 策略评分 | 完成 | `bb78ddb` | 364 项测试；Wheel、TS 通过 |
| S7 | 组装 general 快照 | 完成 | `6108356` | 371 项测试；Wheel、TS 通过 |
| S8 | 启发式、规则层、盈亏挂载 | 完成 | `e446cb9` | 418 项测试；Wheel、TS 通过 |
| S9 | 模型终审 | 完成 | `9af47bd` | 431 项测试；Wheel、TS 通过 |
| S10 | 流水线 | 完成 | `d7e2fcc` | 436 项测试；Wheel、TS 通过 |
| S11 | 接口 | 完成 | `6c4c5e7` | 493 项测试；Wheel、TS 通过 |
| S12 | 前端基础设施 | 完成 | `3bc8527` | 493 项测试；Wheel、TS 通过 |
| S13 | 通用决策台页面 | 完成 | `cf91764` | 493 项测试；Wheel、TS 通过 |
| S14 | 真实行情验收、文档、合并 | 功能通过；11/28 完整组 8/8 ≤30 秒，可提合并评审；尚未合并 | `475a14a`（验收版本） | 11/30 盘前未形成可比全流程样本；509 项回归通过。见[实测与后续验证](GENERAL_DESK_LOG.md#s14-acceptance) |
