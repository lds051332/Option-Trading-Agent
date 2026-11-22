# 通用决策台工作日志

> 接手时先读这份。方案见 [GENERAL_DESK_PLAN.md](GENERAL_DESK_PLAN.md)；这里只记录**做到了哪一步、怎么验证、下一步做什么**。按阶段倒序追加。

## 总进度

| 阶段 | 内容 | 状态 | 提交 |
| --- | --- | --- | --- |
| 0 | 多腿内核重构，行为不变 | ✅ 完成（2026-11-22） | `git log --grep "general desk phase 0"` |
| 1 | 方向性有限风险策略 + 观点输入 + 网站 beta | ⏳ 下一步 | |
| 2 | 中性与波动率策略；Finch 同步开启 | 未开始 | |
| 3 | 多到期日策略和持股保护 | 未开始 | |
| 4 | 持仓管理多腿化 | 未开始 | |

## 每次开工前的固定检查

```powershell
.venv\Scripts\python.exe -m pytest -q          # 全量测试
.venv\Scripts\python.exe -m tests.wheel_baseline   # Wheel 基线比对，必须输出 baseline matches
cd web; npx tsc --noEmit -p .                  # 前端类型检查
```

**Wheel 基线**（`tests/golden/wheel_baseline.json`）冻结了现有卖 Put / 备兑 Call 的全部对外输出。改造期间它必须保持一致，这是"现有用户无感"的唯一硬性保证。

- 基线内容：23 种规则层分支的决策与盈亏图、8 组网站运行结果加 Finch 回复和 Markdown 报告、5 组给模型的提示词、3 个回放场景（中英文）的完整事件流。
- 比对规则：基线里的每个字段都必须逐值相等；新输出只允许多出 `tests/wheel_baseline.py` 里 `ALLOWED_NEW_KEYS` 白名单中的键（目前是 `right` 和 `candidate_id`）。
- **只有在有意改变 Wheel 行为时才能重录**：`.venv\Scripts\python.exe -m tests.wheel_baseline --write`，并在本日志里写明改了什么、为什么。
- 新增对外字段时，先把键名加进白名单，不要重录基线。

---

## 阶段 0 · 多腿内核重构（2026-11-22）

### 目标

把"一条卖出腿加一条可选保护腿"换成通用的多腿策略模型，Wheel 的现有行为一字不变，为阶段 1 打底。

### 做了什么

**1. 先录基线，再动代码。** `tests/wheel_baseline.py` 加 `tests/golden/wheel_baseline.json`，由 `tests/test_wheel_baseline.py` 在每次跑测试时比对。

**2. 新数据模型**（`option_desk/schemas.py`）：

| 模型 | 作用 |
| --- | --- |
| `OptionRight`（C/P）、`LegSide`（long/short） | 腿的基本属性 |
| `StrategyKind` | 16 种策略，覆盖方案第 3 节全部结构 |
| `Variant` | conservative / standard / aggressive，取代 `DeltaBucket` 的通用说法 |
| `OptionLeg` | 方向、Call/Put、报价、比例 |
| `StockLeg` | 正股腿，固定为"每张合约对应 multiplier 股"，只记成本价 |
| `PositionGreeks` | 组合 Greeks：Delta、Gamma 以股数计，Theta 为每天美元，Vega 为每 1 个波动率点的美元 |
| `StrategyCandidate` | 定价并定好数量的候选：腿、正股、张数、乘数、净收付、最大盈亏（None 表示无上限）、盈亏平衡点、占用资金、所需股数、被指派现金、盈利概率、Greeks、评分 |

现有模型的两处增量字段（都是可选的，旧数据照常能读）：

- `ContractQuote.right`：筛链时写入。旧数据为 None 时，按决策台模式推断。
- `TickerDecision.candidate_id`：规则层放行 OPEN 时写入。没有加到 `DeskLLMDecision` 上，所以给模型的结构化输出 schema 不变。

**3. 完整 Greeks**（`option_desk/chain/greeks.py`）：

- `option_greeks()`：BS 价格、Delta、Gamma、Theta（每日）、Vega（每 1 个波动率点）。
- `option_price()`：按 C/P 定价。

**4. 通用引擎**（`option_desk/strategy/engine.py`，纯计算，不依赖 Wheel）：

| 函数 | 说明 |
| --- | --- |
| `net_premium` | 各腿 mid 按方向和比例相加，正数为收入 |
| `expiration_pnl` | 到期盈亏，含正股腿；与旧的两个公式逐分相等 |
| `breakevens` | 在分段线性盈亏上精确求根，支持多个 |
| `nominal_breakeven` | 没有真实平衡点时（如成本价高于行权价加权利金的备兑），给出旧代码的名义平衡点，供盈亏图沿用 |
| `tail_slopes`、`payoff_extremes` | 两端斜率；最大盈亏，无上限时为 None |
| `value_pnl` | T+n 估值：每条腿按自己的 IV 用 BS 重新定价，供日历和对角价差使用 |
| `probability_of_profit` | 无漂移对数正态，IV 取各腿均值，不是预测 |
| `position_greeks` | 组合 Greeks |
| `build_candidate` | 由腿算出全部派生字段 |
| `make_candidate_id` | 编号格式为 `{ticker}-{kind}-{variant}-{近月到期日YYYYMMDD}`，例如 `NVDA-CSP-standard-20261125` |

**5. Wheel 适配层**（`option_desk/strategy/wheel.py`）：

- `wheel_candidate(snapshot, bucket, structure)`：把（档位，结构）转成候选；当前决策台开不了的组合返回 None。
- `wheel_candidates(snapshot)`：列出全部候选。卖 Put 每档有 CSP，有可用价差时再加牛市看跌价差；备兑 Call 每档一个。
- `kind_for`、`structure_for`：`Structure` 与 `StrategyKind` 互转。

**6. 接到现有链路**：

- `option_desk/payoff.py`：`build_payoff` 改为先解析出候选，再由通用引擎画图（`expiration_payoff`）。旧的 `expiration_pnl` 和 `expiration_pnl_covered_call` 保留，作为测试里的参照公式。
- `option_desk/agents/desk.py`：两套规则层（`enforce_desk_rules`、`enforce_call_rules`）改为按候选校验。现金扣减用 `capital_required`，放行时写 `candidate_id`。拒绝文案、顺序和判断条件都不变。
- `option_desk/chain/screener.py`：报价写入 `right`。
- `web/src/types.ts`：补上两个可选字段，界面不用它们。

### 唯一有意的行为变化

卖 Put 决策台上，如果模型给出 `structure=COVERED_CALL`，现在会改为 CSP，再按现金规则校验。这和备兑决策台把 CSP 改为 COVERED_CALL 的做法对称。旧代码会原样放行"用 Put 合约开备兑 Call"，属于潜在 bug。基线里没有这条分支，已加测试 `test_put_desk_relabels_covered_call_as_csp`。

### 验证

- 测试从 217 个增加到 256 个，全部通过。新增：`test_strategy_engine.py`（引擎，包括铁鹰、跨式、裸卖 Call、日历价差、盈利概率、Greeks）、`test_strategy_wheel.py`（适配层和规则层）、`test_greeks.py` 的 3 个测试、`test_wheel_baseline.py`。
- Wheel 基线与重构前完全一致。
- 前端 `tsc --noEmit` 通过。
- 用真实 NVDA 期权链做了冒烟测试：卖 Put 生成 4 个候选（两档，每档 CSP 和价差各一个），备兑 Call 生成 2 个，决策都带上了 `candidate_id`。成本价高于现价的备兑走名义平衡点分支，盈亏图与旧版相同。

### 没做、留给后面的

- **候选还没挂到 `TickerSnapshot` 上**，目前是按需计算，不进流式事件和运行结果，所以网站和 Finch 的数据量不变。阶段 1 挂上时，要把 `candidates` 加入基线白名单。
- **`ExpirationPayoff` 仍只认 `Structure` 的三种结构**；新策略种类目前会返回 None，不画图。阶段 1 要给它加 `kind` 和 `breakevens`，前端盈亏图要支持多个平衡点。
- **合约乘数**：候选上有 `multiplier`，但筛链里的张数计算（`_csp_contracts`、`_spread_contracts`、`assignment_cash`）仍写死 100，留到多市场阶段处理。
- **利率和股息**：候选的 Greeks 和盈利概率用默认值 r=0.04、q=0，和 `Settings` 的默认值相同，但没有读取用户配置。阶段 1 生成候选时应改为从 `Settings` 传入。
- **Finch 代码没动**：`render.py` 读的 `structure`、`delta_bucket`、`buckets` 字段都还在。
- **持仓模块没动**，留到阶段 4。
- **没有部署**：阶段 0 对用户无可见变化，可以随下一次更新一起上线。上线后，网站返回的 JSON 只会多出 `right` 和 `candidate_id` 两个字段。

---

## 下一步：阶段 1 任务清单

目标：网站 beta 入口支持"看涨/看跌 + 风险预算"，在四种垂直价差和买 Call、买 Put 里选。Wheel 和 Finch 不变，基线保持一致。

开工前先请用户确认方案第 12 节的问题，至少包括：是否必须给出方向、DTE 默认范围、beta 入口放在哪里。

建议按顺序做，每一步都跑全量测试和基线：

1. **开关与输入**
   - `Settings` 加 `general_mode`，环境变量 `OPTION_DESK_GENERAL=on`，默认关闭。
   - `schemas.py` 加 `TradeView`（方案第 3 节）。
   - 网站运行接口接收观点参数（`web/app.py`、`config.apply_run_overrides`）。
2. **拉链**
   - 通用模式下同一标的同时拉 Put 和 Call（`screener.load_option_quotes` 已支持 `right`）。
   - 按观点的 DTE 范围选一个最接近目标 DTE 的到期日。多到期日留到阶段 3。
3. **策略模板**（新建 `option_desk/strategy/templates.py`）
   - 牛市看跌、熊市看涨两种贷方价差：卖出腿按 Delta 选，宽度可配置。
   - 牛市看涨、熊市看跌两种借方价差：买入腿按 Delta 选，卖出腿按宽度或目标价选。
   - 买 Call、买 Put：按 Delta 选。
   - 每种生成 conservative 和 standard 两个版本，每个标的候选总数不超过 6 个。
   - 全部经 `engine.build_candidate` 计算，r 和 q 从 `Settings` 传入。
4. **策略筛选矩阵**（新建 `option_desk/strategy/eligibility.py`）
   - 实现方案第 5 节的表：观点 × IV 水平（`iv_context.regime`）× 日历事件 → 可选策略族。
   - 纯函数，用表驱动测试逐格覆盖。
5. **策略评分**（新建 `option_desk/strategy/score.py`）
   - 风险回报比、盈利概率、所需波动倍数（到平衡点的涨跌幅 / 1σ）、IV 匹配度、最差一条腿的流动性。
   - 卖出腿复用 `chain/quality.py` 的击穿率和 1σ。
   - 分数只在同一策略族内比较。
6. **挂到快照上**
   - 通用模式下写入 `TickerSnapshot.candidates`。Wheel 模式下不写，或者把 `candidates` 加进基线白名单，二选一，并在日志里写明。
7. **终审**
   - 新增 `GeneralLLMDecision`（`action + candidate_id + why`）和专用系统提示词，不改 Wheel 的 `DeskLLMDecision` 和 `SYSTEM`、`CALL_SYSTEM`。
   - 提示词列出候选的腿、净收付、最大盈亏、平衡点、盈利概率、评分和各项信号。
   - 启发式兜底：取筛选结果里评分最高的 standard 版本，降风险信号出现时改用 conservative 版本。
8. **通用规则层**（`enforce_general_rules`，方案第 7 节）
   - `candidate_id` 必须存在。
   - 策略必须在当前观点的可选策略族里。
   - 卖方结构在财报或 FOMC 窗口内 SKIP。
   - `capital_required` 之和不超过现金，`max_loss` 之和不超过风险预算。
   - 拒绝 `max_loss is None` 的候选。
   - SKIP 规则沿用收紧版本。
9. **盈亏图**
   - `ExpirationPayoff` 加可选字段 `kind`、`breakevens`，`expiration_payoff` 支持新策略种类。
   - `web/src/PayoffChart.tsx` 支持多个平衡点。
10. **网站 beta**
    - 观点输入表单、策略卡片（腿表、净收付、最大盈亏、平衡点、盈利概率、Greeks、评分）。
    - 中英文案写在 `option_desk/i18n.py` 和 `web/src/i18n.ts`。
11. **验收**
    - 固定行情快照 × 各观点 → 期望的策略族（表驱动测试）。
    - 规则层各条拒绝分支都有测试。
    - 真实行情下同一请求连跑 4 次，结论一致。
    - Wheel 基线一致。
    - 本日志补上"阶段 1"小节，`docs/PROGRESS.md` 加一条记录。
