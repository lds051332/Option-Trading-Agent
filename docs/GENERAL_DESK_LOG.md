# 通用决策台工作日志

> 接手时先读这份。方案见 [GENERAL_DESK_PLAN.md](GENERAL_DESK_PLAN.md)；这里只记录**做到了哪一步、怎么验证、下一步做什么**。按阶段倒序追加。

## 总进度

| 阶段 | 内容 | 状态 | 提交 |
| --- | --- | --- | --- |
| 0 | 多腿内核重构，行为不变 | ✅ 完成（2026-11-22） | `git log --grep "general desk phase 0"` |
| 1 | 方向性有限风险策略（含 LEAPS Call）+ 观点输入 + 网站 beta | 开发中，见阶段 1 进度表 | |
| 2 | 中性与波动率策略；Finch 接入 | 未开始 | |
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
- 比对规则：基线里的每个字段都必须逐值相等；新输出只允许多出 `tests/wheel_baseline.py` 里 `ALLOWED_NEW_KEYS` 白名单中的键（仅允许规格列出的增量字段）。
- **只有在有意改变 Wheel 行为时才能重录**：`.venv\Scripts\python.exe -m tests.wheel_baseline --write`，并在本日志里写明改了什么、为什么。
- 新增对外字段时，先把键名加进白名单，不要重录基线。

---

## 阶段 1 · 通用决策台 Beta（开发分支 `general-phase1`）

- 起点 `67d7744`：256 个测试通过，Wheel `baseline matches`，前端类型检查通过。
- S1：扩展可选观点、候选、策略评分、盈亏元数据及默认关闭的功能开关；旧模型结构化输出不变。同步两项确认：LEAPS 270–800 天、目标 450 天；目标价仅单标的可填。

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

## 下一步：阶段 1

方案第 12 节已于 2026-11-19 确认：
- 方向必须由用户给出；
- 每种策略用它常用的期限（LEAPS Call 最终确认窗口为 270–800 天，目标 450 天）；
- Wheel 保留为默认入口；
- Finch 晚一期接入；
- 不做无限风险结构。

**详细开发计划见 [GENERAL_DESK_PHASE1.md](GENERAL_DESK_PHASE1.md)**，共 14 步（S1–S14），每一步都写了要改的文件、函数签名、测试、验收标准和坑。那份文档的第 7 节是步骤进度表，每做完一步更新一次；这里只在阶段完成时补一个"阶段 1"小节。

那份文档取代了本节原来的 11 步草稿。主要差异：
- 新代码放在 `option_desk/general/`，不放在 `option_desk/strategy/`；
- 新增 LEAPS Call；
- 日历门槛按候选的到期日判断，不再按标的；
- Finch 不在阶段 1 范围内。

- **S2**：7 种模板；方向 × IV 矩阵、逐候选事件窗口；2027 宏观日期取 Fed、BLS、BEA 公布的日程，日期来源见 YAML。 全量 308 项测试通过；Wheel 基线匹配；前端类型检查通过。

- **S3**：按期限选择双侧链，只请求一次；固定合成行情覆盖短中长到期日。 全量 319 项测试通过；Wheel 基线匹配；前端类型检查通过。

- **S4**：7 种模板，两档 Delta；过滤无效或过宽报价并去重；按最大亏损和现金定张。 全量 358 项测试通过；Wheel 基线匹配；前端类型检查通过。

- **S5**：支持同到期日盈亏图，买 Call 理论盈利无上限，买 Put 有限亏损，跨到期日不作图。 全量 361 项测试通过；Wheel 基线匹配；前端类型检查通过。

- **S6**：同族评分、缺项重归一、逐腿流动性及贷方卖出腿历史击穿率。 全量 364 项测试通过；Wheel 基线匹配；前端类型检查通过。

- **S7**：近月 IV 锚定、同到期日共享链、逐候选日历和评分，以及数据不足时的说明。 全量 371 项测试通过；Wheel 基线匹配；前端类型检查通过。

- **S8**：规则逐一验证候选、期限、新闻、风险和现金；启发式和规则层独立于模型。 全量 418 项测试通过；Wheel 基线匹配；前端类型检查通过。

- **S9**：独立的结构化终审只选编号；无密钥或异常走启发式，审计动作及候选编号。 全量 431 项测试通过；Wheel 基线匹配；前端类型检查通过。

- **S10**：在 Wheel 分支之前分流；区分通用模式事件窗口、搜索与决策的流式步骤。 全量 436 项测试通过；Wheel 基线匹配；前端类型检查通过。

- **S11**：通用 API 与功能开关；方向、现金预算、标的数、单标的目标价的输入校验。 全量 493 项测试通过；Wheel 基线匹配；前端类型检查通过。

- **S12**：首页入口、路由守卫、增量类型和独立 v2 缓存；关闭开关时保持原有操作。 全量 493 项测试通过；Wheel 基线匹配；前端类型检查通过。

- **S13**：中英文通用表单、候选腿明细、风控原因、资金、Greeks 和到期盈亏图。 全量 493 项测试通过；Wheel 基线匹配；前端类型检查通过。
