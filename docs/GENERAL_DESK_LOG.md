# 通用决策台工作日志

> 接手时先读这份。方案见 [GENERAL_DESK_PLAN.md](GENERAL_DESK_PLAN.md)；这里只记录**做到了哪一步、怎么验证、下一步做什么**。按阶段倒序追加。

## 总进度

| 阶段 | 内容 | 状态 | 提交 |
| --- | --- | --- | --- |
| 0 | 多腿内核重构，行为不变 | ✅ 完成（2026-11-22） | `git log --grep "general desk phase 0"` |
| 1 | 方向性有限风险策略（含 LEAPS Call）+ 观点输入 + 网站 beta | S1–S13 完成；S14 功能通过，11/28 的完整验收组 8/8 符合新标准 ≤30 秒。可提合并评审；11/30 盘前未形成新一组可比样本，未合并 | `general-phase1` |
| 2 | 中性与波动率策略；Finch 接入 | P00–P11 通过，下一步 P12 | general-phase2 |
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

## 阶段 2 · P2-P11 统一执行入口与行情故障语义（2026-12-29）

- 本地提交 P2-P11，父提交 cfcee52。执行前复验参数，保留原标的分母，全部阻断不调用搜索或终审。全行情失败提供机器可读代码，部分失败保持输入顺序和最终事件一致，断开时关闭生成器。
- 通过针对性测试 109 项、全量 pytest 688 项、Wheel 比对及两份 SHA256、前端应用和 Node 类型检查。
- 未执行真实行情验收或部署。下一步 P12。

## 阶段 2 · P2-P10 终审独立复核和风险说明（2026-12-29）

- 本地提交 P2-P10，父提交 e2601d8。校验唯一编号、结构、资金、方向、事件和实际损益。按提案分配后按输入排序，双向策略降档后重写组数、风险与日期。原分币分配测试改用等价真实腿金额，保留两个限额及拒单不扣款断言。
- 通过针对性测试 92 项、全量 pytest 687 项、Wheel 比对及两份 SHA256、前端应用和 Node 类型检查。
- 未执行真实行情验收或部署。下一步 P11。

## 阶段 2 · P2-P09 按候选期限隔离通用新闻分类（2026-12-29）

- 本地提交 P2-P09，父提交 ddec94f。独立双语缓存，视角、实际到期日和提示词参与键，分类区分例行财报与独立事件。复用三路有序搜索。初测发现复制模型中的字符串方向，已规范枚举并复验。
- 通过针对性测试 76 项、全量 pytest 677 项、Wheel 比对及两份 SHA256、前端应用和 Node 类型检查。
- 未执行真实行情验收或部署。下一步 P10。

## 阶段 2 · P2-P08 双向评分和双卖腿历史（2026-12-29）

- 本地提交 P2-P08，父提交 2392b22。买方使用两侧一倍标准差较差情景，铁系使用两根覆盖距离。独立验证仅看涨腿或看跌腿击穿、缺样本和无触发，任一触发可降档。
- 通过针对性测试 105 项、全量 pytest 674 项、Wheel 比对及两份 SHA256、前端应用和 Node 类型检查。
- 未执行真实行情验收或部署。下一步 P09。

## 阶段 2 · P2-P07 双侧中点定价和整组仓位（2026-12-29）

- 本地提交 P2-P07，父提交 f1d7e07。五组人工向量、非正保守净收、无效根、LAST、兜底 IV、差一分、恰够和 50 组封顶通过。先计算单组再按整仓重算，保守档缩量不换腿。双侧评分在 P08 接入。
- 通过针对性测试 155 项、全量 pytest 666 项、Wheel 比对及两份 SHA256、前端应用和 Node 类型检查。
- 未执行真实行情验收或部署。下一步 P08。

## 阶段 2 · P2-P06 双侧构腿与绘图校验（2026-12-29）

- 本地提交 P2-P06，父提交 8fdf52c。按稳定顺序限制主腿和翼搜索。四类策略注册、候选校验与绘图保护同时生效。五个手算结构可画，缺翼、伪装、重复 ID、跨到期均被拒。实际仓位留待 P07。
- 通过针对性测试 135 项、全量 pytest 646 项、Wheel 比对及两份 SHA256、前端应用和 Node 类型检查。
- 未执行真实行情验收或部署。下一步 P07。

## 阶段 2 · P2-P05 财报证据与逐票事件选期（2026-12-29）

- 本地提交 P2-P05，父提交 6c277b9。日历区间按一个事件处理，时区转美东。覆盖同日、日期矛盾、数据缺失、两票不同到期日及空报价，事件选期不回退到普通链。P06 开始构腿。
- 通过针对性测试 100 项、全量 pytest 632 项、Wheel 比对及两份 SHA256、前端应用和 Node 类型检查。
- 未执行真实行情验收或部署。下一步 P06。

## 阶段 2 · P2-P04 双侧配置及 IV 准入矩阵（2026-12-29）

- 本地提交 P2-P04，父提交 4a31313。四观点五档 IV 逐种验证点名限制，缺合格共同 C/P 时不以 LAST 或兜底 IV 作锚。双侧配置仍与可绘图注册表隔离，P05 接入选期，P06 同步启用腿形保护。
- 通过针对性测试 171 项、全量 pytest 617 项、Wheel 比对及两份 SHA256、前端应用和 Node 类型检查。
- 未执行真实行情验收或部署。下一步 P05。

## 阶段 2 · P2-P03 冻结美东参考时间并接入收盘日线和报价来源（2026-12-29）

- 本地提交 P2-P03，父提交 174abfe。同次筛选两侧链共用接收时间，区分最后成交和市场报价，排除明确非标准合约。跨日、盘中跨收盘、早收市、假日及日线缺失均有覆盖。双侧策略的报价准入在 P04、P06 验收。
- 通过针对性测试 49 项、全量 pytest 591 项、Wheel 比对及两份 SHA256、前端应用和 Node 类型检查。
- 未执行真实行情验收或部署。下一步 P04。

## 阶段 2 · P2-P02 公共校验和数据模型（2026-12-29）

- 本地提交 P2-P02，父提交 1277e64。新增有序错误码、策略限制与财报字段，兼容旧日历、双卖腿数据。初次全量发现两个旧 API 断言缺新默认值，已更新完整对象断言并复验。入口接线留待 P11–P17。
- 通过针对性测试 91 项、全量 pytest 587 项、Wheel 比对及两份 SHA256、前端应用和 Node 类型检查。
- 未执行真实行情验收或部署。下一步 P03。

## 阶段 2 · P2-P00 隔离与集成基线（2026-12-12）

- **范围**：隔离工作树 `D:\Work\OptionTradingAgent-phase2`，分支 `general-phase2`。先确认 `origin/main` 为 `61ac04e36ac6dfa496545b9eb25668a5682374b1`，再将该提交合到 `ef0615462ea688169268206087c402e62429327b`，保留双亲。只在隔离目录提交；原工作区 HEAD、暂存区和 16 个文件（12 个已修改、4 个未跟踪，含手册）的 SHA256 复核一致。
- **合并处理**：[screener.py](../option_desk/chain/screener.py) 同时保留 `OptionRight`、`QuoteProvenance`；[schemas.py](../option_desk/schemas.py) 同时保留 `right` / `provenance` 和 `daily_close_coverage` / `candidates`。保留闭市日线、锁文件、上游回归和 [Call right 断言](../tests/test_screener.py#L219-L228)。General 自身接入上游日线及报价来源留待 P03，未在此关扩大范围。
- **Wheel 校准**：只给 [比较器](../tests/wheel_baseline.py#L37-L43) 加 `provenance`、`daily_close_coverage` 两个可增键；解析 [冻结 JSON](../tests/golden/wheel_baseline.json) 逐值比对，只移入下表 14 个字符串。复核合并代码生成的结果与移入值一致；未用 `--write`，也未修改结构化腿、价格、盈亏、策略、决策、提示词或网站输出。

下表逐项列出字符串路径及文本差异。旧版均无独立报价来源行；`报价行` 指新增「来源 / 快照接收时间 / 市场报价时间」均未记录，以及中点估算口径。旧脚注为 YFinance/BS 泛称和表中的统一拉取时点；新脚注改为「Delta 为估算，不是交易所 Greek」，旧有损益说明的报告再改为「按各腿所示口径估算」，仍保留持有至到期、不含手续费和提前指派。此差异只来自 `8fe6d36`，并不改动任何结构化时点或价格。

| JSON 路径 | 旧脚注 UTC（2026-09-02） | 新增报价行 | 新脚注含损益说明 |
| --- | --- | ---: | --- |
| `render.call_cc_en.finch` | 00:00 | 1 | 是 |
| `render.call_cc_zh.finch` | 00:00 | 1 | 是 |
| `render.put_csp_en.finch` | 00:00 | 1 | 是 |
| `render.put_csp_zh.finch` | 00:00 | 1 | 是 |
| `render.put_spread_en.finch` | 00:00 | 2，空头和多头 | 是 |
| `render.put_spread_zh.finch` | 00:00 | 2，空头和多头 | 是 |
| `render.put_two_bucket_en.finch` | 00:00 | 2，各档一行 | 是 |
| `render.put_two_bucket_zh.finch` | 00:00 | 2，各档一行 | 是 |
| `replay.hard-gate_en.finch` | 14:30 | 2 | 否 |
| `replay.hard-gate_zh.finch` | 14:30 | 2 | 否 |
| `replay.invented-contract_en.finch` | 14:30 | 2 | 否 |
| `replay.invented-contract_zh.finch` | 14:30 | 2 | 否 |
| `replay.reduce-risk_en.finch` | 14:30 | 2 | 是 |
| `replay.reduce-risk_zh.finch` | 14:30 | 2 | 是 |

价差的新增多头报价为已有结构化合约 `NVDA-2026-09-11-P-150` 的 `0.20/0.30`，不是更改旧值。

| 冻结文件 | 工作树 SHA256 | Git blob |
| --- | --- | --- |
| [比较器](../tests/wheel_baseline.py) | `b8615554c6767d2991c156f419befc0d0f25cce78cf6501d5b349b50ec325d2f` | `f87db99badda75441382ac0945177a6dfd8db6a0` |
| [基线 JSON](../tests/golden/wheel_baseline.json) | `25908d9c1e4260b5f1581d9d96063da8cb52ad06a63ad4ac05a3e1de6a6cd17f` | `320dd3612c6f576a297ff723300af4dc924f2a68` |

- **环境**：独立锁文件安装（CPython 3.14.3）；隔离模式导入路径也指向新工作树。临时 SQLite，关闭共享新闻缓存，无业务 `.env`。
- **验收**：目标回归 91 项通过；G0 全量 537 项通过（Starlette 依赖弃用警告 1 条）、Wheel `baseline matches`、`npx --no-install tsc --noEmit -p .` 通过。首次全量运行的 `--basetemp` 缺父目录，创建隔离父目录后重跑通过，未改测试。`npm ci` 成功并提示现有依赖树有 2 项高危审计报告；本关保留锁文件，发布前需审查。未跑 G1、未启动服务、未推送或部署。
- **交接**：P2-P00 的 `BASE2` 双亲提交为 `fe2b3dc1f2957da9a39f53d4f3f96e02221005bd`，本地标签 `general-phase2-base2`。下一步为 P01。

## 阶段 2 · P2-P01 离线测试向量与兼容性（2026-12-12）

- **结果 / 提交**：P01 通过；提交标题 `test(general): P2-P01 freeze offline vectors and legacy contracts`，父提交为 `BASE2`。只新增测试数据、自动化回归及交接记录；不修改业务代码、锁文件或 Wheel 两份冻结文件。确切哈希由 P02 日志补录。
- **固定输入及反例**：[测试向量](../tests/phase2_general_vectors.py) 固定纽约交易日、跨 UTC 日期的接收时点、双侧价格/IV、五档历史、两个财报来源、新闻及假模型回复。列出 11 种策略 × 四观点 × 五档 IV 的有序准入预期，以及低 IV 不卖、高 IV 不买、点名不得替换的预期原因；同日财报到期、错腿、缺翼、报价质量、恰够一组或差一分和封顶等反例留给对应步骤。
- **独立验算**：[引擎用例](../tests/test_phase2_general_vectors.py) 用 5 组手算值比较既有通用引擎的到期折点、两根及邻域、零价与右尾、净额、最大盈亏、POP 和两组 Greeks；不等翼铁鹰单组最大亏损 `$560`，买跨式的上涨盈利无上限、整组最大亏损 `$620`。不把引擎可计算当作策略已可开仓；原七种继续执行既有模板、期限、四次重建和准入回归。
- **原行为**：[Finch 旧解析](../tests/test_phase2_legacy_contract.py) 新增 7 项，包括裸标的、弱提示、CSP 优先、备兑和补参；旧 Finch 输出继续逐值匹配 Wheel 基线。[历史 v2 缓存](../web/tests/runCache.test.cjs) 验证三模式、双语隔离、旧字段、已完成快照、坏记录和残留目标价，不用当前版本先写再读。运行方式：在 `web` 执行 `node --test tests/runCache.test.cjs`。
- **验收**：158 项 Python 针对性回归、5 项 Node 缓存测试；G0 全量 **564** 项通过（既有 Starlette 弃用警告 1 条），Wheel `baseline matches`，`npx --no-install tsc --noEmit -p .` 通过。外部 Python socket 审计未发现外连；首次把 loopback 一并拦截导致 Windows asyncio 的本地 `socketpair()` 检查失败，仅修正验收命令重跑，未改测试。Wheel 两个 SHA256 同 P00；原工作区与 P00 指纹一致。
- **限制 / 下一步**：未做浏览器交互或真实行情验收。新策略的准入、阻断、选期、定张和端到端行为还未实现；对应步骤才启用新反例测试，不留下失败或 xfail 来假装完成。下一步 [P02 公共校验与可往返的数据模型](GENERAL_DESK_PHASE2.md#p02公共校验与可往返的数据模型)。

---

## 阶段 1 · 通用决策台 Beta（2026-11-28，开发分支 `general-phase1`）

- 起点 `67d7744`：256 个测试通过，Wheel `baseline matches`，前端类型检查通过。
- S1：扩展可选观点、候选、策略评分、盈亏元数据及默认关闭的功能开关；旧模型结构化输出不变。同步两项确认：LEAPS 270–800 天、目标 450 天；目标价仅单标的可填。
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

<a id="s14-acceptance"></a>

### S14：功能结果与准入结论

以下为研发验收样本，不是交易建议或成交记录。**11 月 28 日**已验证功能、资金约束、Wheel 回归及中英文浏览器交互；按当时每标的 ≤25 秒的要求，性能未全部达标，未合并、未部署。**11 月 30 日起 Beta 准入改为每次 ≤30 秒，25 秒保留为优化目标**；改变的是验收标准，不是请求超时、新闻覆盖或风控规则。

- **测量条件**：纽约日期 2026-11-28（周六），Yahoo 最近交易日 11-27；真实期权链、真实新闻搜索/当日缓存、DeepSeek `deepseek-flash`。用本地临时脚本观察完整 general 流水线（不含浏览器网络传输）。计时含行情、搜索、分类、终审；记录的最后成交时间不是买卖盘更新时间。现金均为 $50,000，无下单。

**首次实测（性能优化之前）**

| 看涨/看跌场景 | 候选与终审 | 端到端耗时（秒） |
| --- | --- | --- |
| NVDA 看涨，风险 $2,000，连续 4 次 | 每次 4 个候选，均 OPEN `NVDA-BULL_CALL_SPREAD-conservative-20270115` | **53.009 / 34.617** / 16.145 / 5.372 |
| NVDA 看跌，风险 $2,000 | 3 个，OPEN `NVDA-BEAR_PUT_SPREAD-standard-20270115` | **36.345** |
| AAPL 看涨，风险 $150；另测 $200 | 均 0 个、SKIP；现有合格组合中最低一手 $832.50，资金原因明确；未调用新闻或决策模型 | 7.539 / 6.763 |
| ORCL 看涨，风险 $2,000 | 数据源财报窗口 12/14–15（非发行人确认）。4 个候选，两个贷方被挡；OPEN `ORCL-BULL_CALL_SPREAD-conservative-20270115`，组合最大亏损 $1,065 | **43.005** |
| AVGO 看涨，风险 $2,000 | 有 1 个借方候选及 IV 回落警告，但新闻要求整票 SKIP，**未硬凑 OPEN** | **44.294** |

- **财报对照**：[Broadcom 公告](https://www.prnewswire.com/news-releases/broadcom-inc-to-announce-fourth-quarter-and-fiscal-year-2026-financial-results-on-wednesday-december-9-2026-302932749.html)确认 12/09 盘后发布。在真实 AVGO 链上额外用 $12,000 比较日历规则：贷方挡、借方警告、普通单买警告并降档、LEAPS 只提醒。这是门槛层对照，不替代上表的完整 SKIP。
- **可重复性**：四次端到端 NVDA 看涨的新闻命中分别为 4/12/20/20 条，只有末两次模型输入完全相同。另冻结同一份真实行情、市场背景、6 条事件及观点，重新作 4 次独立 `json_mode` 调用，均选同一保守借方价差（2.979 / 2.323 / 2.402 / 2.856 秒）。同一输入禁用模型，规则 4/4 均选保守 `LONG_CALL`。模型实测一致不等于必然确定，也不要求模型与规则选择相同。
- **最终离线回归**：全量 `pytest -q` **509 通过**（仅一条 Starlette 依赖弃用警告）；Wheel 输出 `baseline matches`，冻结 JSON 无改动。前端 `npx tsc --noEmit -p .` 和 `npm run build` 通过。
- **离线与 UI**：固定行情 × 双方向 × IV 水平验证规则。真实 Chrome（375×812，拦截外网，仅用 SSE 测试数据）逐个验证中英、双方向、开关、目标价清除、候选/跳过、盈亏图、刷新缓存和 Wheel 入口。复跑发现并修复组合框失焦后重抢焦点；使用普通 Tab/点击回归，不用强制点击。离线 UI 不代替真实行情测试。
- **本地预览（可选）**：在开发分支新开 PowerShell，设置 `$env:OPTION_DESK_GENERAL='on'` 后按项目说明运行 `.\desk.cmd -Build`，打开 `/general`。这是该进程的临时设置；不要改服务器环境。关闭开关时首页无入口，直接访问该路由回首页。
- **如何复核**：先运行上面的三项固定检查；前端在 `web` 下运行 `npm run build`，回仓库根目录用装有 Playwright 和 Chrome 的 Python 执行 `python scripts/general_browser_smoke.py`。真实脚本与脱敏 JSONL 只留在本地忽略目录 `reports/`，不提交；原始结果可用 `python reports/qa_s14_summary.py` 汇总。仅在明确要调用外部服务时运行 `.venv\Scripts\python.exe reports/qa_s14.py --live --env-file .env --case bull4`（会重写该组本地结果，请先备份）。线上和实际 `.env` 未改。
- **实测驱动的修复**：首轮 NVDA 新闻搜索约 40.0 秒；看跌场景新闻全部命中缓存，筛行情仍花了 30.831 秒。`e4c8a41` 在单次筛选内复用 yfinance 到期日目录：两个到期日的测试从三次目录下载降到一次，但两个日期的双侧报价仍各自重新请求，不跨请求保存价格。`981ea85` 将通用模式的搜索改为每次运行最多 3 个并发请求；查询数、缓存语义、SSE 与分类器收到的顺序不变，关闭时释放资源。未更改 Wheel、分类规则或资金限制。

**优化后复验（全新的新闻缓存；真实通用入口；冷、热均计入）**

| 场景 | 完整流水线耗时（秒） | 观察 |
| --- | --- | --- |
| NVDA 看涨，连续 4 次 | **26.144** / 16.636 / 4.021 / 4.676 | 4 次均为同一保守牛市看涨价差。首轮 5 个搜索均未命中，新闻搜索 11.211 秒、含分类 16.358 秒；末两轮完整命中。 |
| NVDA 看跌 | 8.777 | 新闻命中缓存；筛选用 3.779 秒。与首测选同一个看跌编号。 |
| AAPL，风险 $150 | 6.839 | 0 候选，因预算不足 SKIP；不调用模型。 |
| AVGO，财报窗口内 | **28.320** | 1 个借方候选，保留财报 IV 风险警告；本轮是 OPEN。首轮新闻 8 条命中、3 个被分类事件，本轮 12 条、4 个；输入摘要不同，并非同一冻结输入下结论改变。 |
| ORCL，财报窗口内 | **26.531** | 4 个候选，2 个贷方仍被挡；选中与首测相同的保守借方价差。 |

**11 月 28 日结果**：从原始 `elapsed_s` 重算：8 次均正常返回，按原标准 ≤25 秒为 5/8，按新标准 ≤30 秒为 8/8，最慢 28.320 秒。AVGO、ORCL 各仅 1/5 搜索命中缓存，搜索含分类分别用时 19.633、18.093 秒。两轮新闻内容不同，不能把时延变化全部归因给代码；周末样本也不能保证其他交易时段的表现。原始记录可用 `python reports/qa_s14_summary.py reports/s14-perf-r1` 复核。

**11 月 30 日独立复测（纽约盘前，约 06:49 EST）**

- 在干净的 `475a14a` 上使用新建的新闻缓存。NVDA 看涨 / 看跌、AAPL 小预算、AVGO / ORCL 各返回一次 `SKIP`，分别耗时 12.082 / 7.615 / 7.729 / 7.734 / 7.456 秒。现货和到期日可读，但都未产生可交易组合，故未走新闻和模型。AAPL 此次也不能归因为预算不足。NVDA 看涨首次没有候选后，脚本按既有保护逻辑停止，余下 3 次未执行。
- 随后单独复读 NVDA 的三个相同到期日：418 行中有 409 行的 bid 和 ask 都为零，仅 9 行有非交叉的正双边报价。这个诊断不是额外计时样本，也不证明其他标的的每个拒绝原因。没有用末笔成交价代替有效报价。
- **判定**：11/28 的八次完整验收结果满足 ≤30 秒，足以提交 Beta 合并评审；11/30 验证的是缺少合格报价时能安全结束，**不能**把它算作又一组 30 秒达标。隔离版本回归：509 项 Python 测试通过，Wheel 冻结基线匹配，前端类型检查通过。上述结果不覆盖本地其他未提交修改。
- **后续观察**：在美股常规交易时段有有效双边报价时，再用全新缓存和输出目录跑同样 8 次，同时报告 ≤25 / ≤30 秒及每次冷启动耗时。如果完整组中有请求超过 30 秒，保留记录并重新评估；不删搜索、不改风控来缩短计时。原始记录分开保存在本地 `reports/s14-perf-r1/` 和 `reports/s14-20261130-r1/`。未合并、未部署，生产开关没有改动。

**本期边界**：近月 IV 不是 LEAPS 波动率；欧式估算和到期图不是实际成交或持有过程预测。新闻分类仍沿用原侦察器，对长周期可能偏保守。Finch 和中性/波动率策略归阶段 2；跨期和持仓管理不在本次验收内。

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

## 历史：阶段 0 交接时确认的边界

方案第 12 节已于 2026-11-19 确认：
- 方向必须由用户给出；
- 每种策略用它常用的期限（LEAPS Call 最终确认窗口为 270–800 天，目标 450 天）；
- Wheel 保留为默认入口；
- Finch 晚一期接入；
- 不做无限风险结构。

**详细开发计划见 [GENERAL_DESK_PHASE1.md](GENERAL_DESK_PHASE1.md)**，共 14 步（S1–S14），每一步都写了要改的文件、函数签名、测试、验收标准和坑。当前进展以上方阶段 1 日志及该文档的第 7 节为准。

那份文档取代了本节原来的 11 步草稿。主要差异：
- 新代码放在 `option_desk/general/`，不放在 `option_desk/strategy/`；
- 新增 LEAPS Call；
- 日历门槛按候选的到期日判断，不再按标的；
- Finch 不在阶段 1 范围内。
