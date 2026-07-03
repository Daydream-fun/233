# **1. 组件定位**

## **1.1 核心职责**

本组件负责对 AVV 2.0 五层架构进行实盘级硬ening改造，封堵组合保证金非线性爆炸、Python GIL 事件循环阻塞导致的延迟盲区、以及幽灵流动性导致的回测-实盘滑点偏离三大致命缺陷，使系统从"理论安全"进化为"交易所级安全"。

## **1.2 核心输入**

1. **交易所 WebSocket 实时账户数据**：通过 Deribit/OKX 的私有 WebSocket 频道实时推送的 `maintenance_margin`（维持保证金）、`margin_balance`（保证金余额）、`initial_margin`（初始保证金）等账户级字段。
2. **交易所 WebSocket 公有行情时间戳**：订单簿深度推送消息中携带的交易所端时间戳（`timestamp` 字段），用于与本地代码执行时间戳计算 Tick-to-Trade 延迟差。
3. **本地事件循环执行时间戳**：系统在核心轮询逻辑中埋点采集的本地 `time.perf_counter()` 或 `time.time()` 高精度时间戳。
4. **Testnet 实盘模拟成交回报**：系统接入 Deribit/OKX Testnet 后，交易所返回的真实订单成交回报，包含 `avg_price`（实际成交均价）、`filled_size`（实际成交量）、`slippage`（滑点偏差）等字段。
5. **系统意图成交价**：策略生成节点发出的订单目标价格，与 Testnet 实际成交价对比计算滑点偏离度。

## **1.3 核心输出**

1. **保证金健康度水位线信号**：基于真实 `maintenance_margin` 和 `margin_balance` 计算的资金使用率，输出三级水位线信号（正常/警告/紧急），驱动 L4 执行风控层的强制平仓或对冲动作。
2. **Tick-to-Trade 延迟遥测指标**：从交易所时间戳到本地代码执行时间戳的延迟差值序列，输出至结构化日志和监控面板，触发 200ms 熔断信号。
3. **OBI 狙击手模式熔断指令**：当事件循环延迟超过 200ms 时，强制挂起基于 OBI 的激进 Taker 吃单动作的熔断指令。
4. **Testnet 滑点偏离度报告**：系统意图成交价与 Testnet 真实成交价之间的滑点偏离度统计报告，包含按 IV 分位数分层的滑点分布、挂单衰减导致的踏空率。
5. **L5 decay_approach_factor 微调建议**：基于 Testnet 真实摩擦数据生成的 `decay_approach_factor` 参数微调建议，回炉注入 L5 RL 进化层。

## **1.4 职责边界**

1. **不负责**：交易所组合保证金（PM）算法本身的计算逻辑，本组件仅消费交易所实时返回的保证金数值。
2. **不负责**：Python GIL 底层调度机制的修改或绕过（如引入 C 扩展、多进程替代），本组件仅负责延迟遥测和熔断信号触发。
3. **不负责**：Testnet 环境的搭建与维护，本组件仅消费 Testnet 返回的成交数据。
4. **不负责**：做市商 Spoofing 行为的识别与举报，本组件仅记录幽灵流动性导致的滑点偏离。
5. **不负责**：RL 模型（AVVEnv）训练逻辑本身的修改，本组件仅提供真实摩擦数据供 L5 微调 `decay_approach_factor`。
6. **不负责**：RollingETLPipeline 的数据清洗逻辑，本组件与 ETL Remediation 补丁无交互。

# **2. 领域术语**

**Portfolio Margin (PM) / 组合保证金**
: 交易所基于期权组合整体风险（而非单个合约）计算的保证金制度。在极端行情下，PM 系统会因 Vega 和 Gamma 的剧烈波动，非线性地将维持保证金要求提高数倍至数十倍，导致"理论未爆仓、实际被强平"的致命场景。

**Maintenance Margin / 维持保证金**
: 交易所要求账户必须维持的最低保证金金额。当 `margin_balance` 低于 `maintenance_margin` 时，交易所将触发强制平仓（Liquidation）。

**Margin Balance / 保证金余额**
: 账户中可用于交易的保证金总额，等于存入保证金加上未实现盈亏。PM 制度下该值可因浮亏急剧缩水。

**Margin Utilization Ratio / 资金使用率**
: 衡量保证金健康度的核心指标，计算公式为 `maintenance_margin / margin_balance`。当该比率超过阈值时，系统进入紧急风控状态。

**保证金健康度水位线 (Margin Health Waterline)**
: 基于真实资金使用率定义的三级风险阈值体系：正常（< 60%）、警告（60% - 80%）、紧急（≥ 80%）。紧急水位线触发强制市价平仓或对冲。

**Tick-to-Trade Latency / Tick-to-Trade 延迟**
: 从交易所推送行情数据的时间戳（`exchange_timestamp`）到本地代码实际处理该数据的时间戳（`local_timestamp`）之间的时间差，衡量事件循环的阻塞程度。

**Event Loop Stall / 事件循环阻塞**
: Python GIL 下，当极端行情爆发导致每秒涌入数千条 WebSocket 深度推送时，asyncio 事件循环被阻塞的现象，导致 OBI 计算基于过时盘口数据。

**Latency Circuit Breaker / 延迟熔断器**
: 当 Tick-to-Trade 延迟超过预设阈值（200ms）时，强制挂起基于 OBI 的激进 Taker 吃单动作的保护机制，防止系统在"盲飞"状态下执行交易。

**Spoofing / 幽灵流动性**
: 做市商在订单簿上挂出大量虚假挂单以制造流动性假象，当真实订单逼近时自动撤单的行为。在极端 IV 状态下，深度簿上的挂单往往是 Spoofing，导致回测以为成交但实盘追高。

**Pegged SOR / 带衰减的被动挂单算法**
: 以订单簿中间价挂单并根据时间衰减逐步逼近对手盘的被动 Maker 限价单算法。`decay_approach_factor` 控制衰减速率，该参数需基于 Testnet 真实摩擦数据微调。

**Slippage Deviation / 滑点偏离度**
: 系统意图成交价（`intended_price`）与真实成交价（`actual_fill_price`）之间的百分比偏差，计算公式为 `(actual_fill_price - intended_price) / intended_price`。

**挂单衰减踏空率 (Pegged Order Decay Miss Rate)**
: 因做市商撤单（Spoofing）导致 Pegged SOR 订单无法在预期价格成交，最终被迫追高成交的比例。

**Testnet / 沙盒测试网**
: Deribit/OKX 提供的模拟交易环境，使用虚拟资金但接口行为与生产环境一致，用于前向验证策略的实盘表现。

**decay_approach_factor / 衰减逼近因子**
: L5 RL 进化层中控制 Pegged SOR 算法衰减速率的参数。该因子越大，挂单越快逼近对手盘（更激进）；越小则越保守。需基于 Testnet 真实摩擦数据微调。

# **3. 角色与边界**

## **3.1 核心角色**

1. **量化研究员**：审查保证金健康度水位线阈值合理性、延迟熔断阈值设置、Testnet 滑点偏离度报告，决定是否将微调后的 `decay_approach_factor` 注入生产环境。
2. **系统运维者**：部署 Testnet 前向测试环境、监控保证金健康度水位线与延迟遥测指标、配置交易所 WebSocket 私有频道订阅。

## **3.2 外部系统**

1. **Deribit 交易所**：提供私有 WebSocket 频道推送的 `maintenance_margin`/`margin_balance` 实时数据、公有 WebSocket 频道推送的订单簿深度数据（含交易所时间戳）、Testnet 模拟交易环境。
2. **OKX 交易所**：提供私有 WebSocket 频道推送的保证金账户数据、公有 WebSocket 频道推送的订单簿深度数据、Testnet 模拟交易环境。
3. **AVV 2.0 L4 执行风控层**：消费保证金健康度水位线信号，执行强制平仓或对冲操作；消费延迟熔断信号，挂起 OBI 狙击手模式。
4. **AVV 2.0 L1 数据输入层**：提供核心轮询逻辑的埋点位置，输出 Tick-to-Trade 延迟遥测数据。
5. **AVV 2.0 L5 RL 进化层**：消费 Testnet 滑点偏离度数据，微调 `decay_approach_factor` 参数。

## **3.3 交互上下文**

```plantuml
@startuml
skinparam backgroundColor #FEFEFE
skinparam componentStyle rectangle

rectangle "Real World Hardening\n实盘级硬化补丁" as hardening

actor "量化研究员" as researcher
actor "系统运维者" as operator

cloud "Deribit\n交易所" as deribit
cloud "OKX\n交易所" as okx
rectangle "AVV 2.0\nL4 执行风控层" as l4
rectangle "AVV 2.0\nL1 数据输入层" as l1
rectangle "AVV 2.0\nL5 RL进化层" as l5

researcher --> hardening : 审查水位线/延迟/滑点报告
operator --> hardening : 部署Testnet/监控指标

deribit --> hardening : PM保证金/订单簿时间戳/Testnet成交
okx --> hardening : PM保证金/订单簿时间戳/Testnet成交

hardening --> l4 : 保证金健康度水位线信号/延迟熔断指令
l1 --> hardening : 核心轮询埋点时间戳
hardening --> l5 : decay_approach_factor微调建议

@enduml
```

# **4. DFX约束**

## **4.1 性能**

1. **保证金健康度计算延迟**：从交易所 WebSocket 推送 `maintenance_margin` 和 `margin_balance` 到系统输出保证金健康度水位线信号的处理延迟不得超过 50ms。
   - 验收条件：[交易所推送保证金数据后] → [系统在 50ms 内输出水位线信号]

2. **Tick-to-Trade 延迟计算开销**：在核心轮询逻辑中埋点计算 Tick-to-Trade 延迟差的操作，单次计算耗时不得超过 0.1ms，不得成为事件循环的性能瓶颈。
   - 验收条件：[核心轮询执行时] → [延迟计算埋点耗时不超过 0.1ms，事件循环吞吐量无明显下降]

3. **延迟熔断响应速度**：当 Tick-to-Trade 延迟超过 200ms 时，熔断信号从触发到 OBI 狙击手模式实际挂起的延迟不得超过 10ms。
   - 验收条件：[Tick-to-Trade 延迟超过 200ms] → [OBI 狙击手模式在 10ms 内被挂起]

4. **Testnet 滑点偏离度统计性能**：每日汇总 Testnet 成交数据的滑点偏离度统计操作完成时间不得超过 30 秒。
   - 验收条件：[执行每日滑点偏离度统计] → [完成时间不超过 30 秒]

## **4.2 可靠性**

1. **保证金数据断线保护**：当交易所 WebSocket 私有频道断连时，系统必须使用最近一次有效的保证金数据，并在水位线信号中标注"数据延迟"状态；若断连超过 30 秒，必须将水位线信号升级为"警告"级别。
   - 验收条件：[WebSocket 私有频道断连 15 秒] → [水位线信号标注"数据延迟"，使用最近有效值]
   - 验收条件：[WebSocket 私有频道断连超过 30 秒] → [水位线信号升级为"警告"级别]

2. **延迟遥测数据完整性**：Tick-to-Trade 延迟序列必须持续采集，不得因单次异常而中断遥测流水线。
   - 验收条件：[某次延迟计算异常] → [系统记录异常并跳过该次计算，遥测流水线不中断]

3. **Testnet 前向测试连续性**：Testnet 前向测试必须持续运行至少 14 天（两周），期间系统不得因非致命错误中断测试。
   - 验收条件：[Testnet 前向测试运行 14 天] → [测试持续运行，无非致命中断]

4. **保证金健康度信号不可绕过**：L4 执行风控层在执行任何开仓操作前，必须检查保证金健康度水位线信号，此检查不可跳过、不可绕过。
   - 验收条件：[L4 执行开仓操作前] → [系统必须检查保证金健康度水位线，无跳过路径]

## **4.3 安全性**

1. **保证金数据传输加密**：所有与交易所 WebSocket 私有频道的通信必须通过 WSS（WebSocket Secure）加密传输。
   - 验收条件：[连接交易所 WebSocket 私有频道] → [使用 WSS 加密连接，无明文 WS 连接]

2. **API 密钥安全**：交易所 WebSocket 私有频道认证所需的 API 密钥必须以加密形式存储，禁止明文写入日志或配置文件。
   - 验收条件：[系统读取交易所 API 密钥] → [密钥以加密形式存储，日志中无明文密钥]

3. **熔断指令不可被 RL 覆盖**：延迟熔断器发出的挂起 OBI 狙击手模式的指令，L5 RL 进化层不得通过参数热加载机制覆盖或绕过。
   - 验收条件：[延迟熔断器触发挂起指令后] → [OBI 狙击手模式保持挂起状态，RL 参数热加载无法恢复]

4. **Testnet 与生产环境隔离**：Testnet 前向测试期间产生的所有订单必须发送至 Testnet 环境，绝对禁止将 Testnet 订单误发至生产环境。
   - 验收条件：[Testnet 前向测试执行时] → [所有订单发送至 Testnet URL，无生产环境订单]

## **4.4 可维护性**

1. **保证金健康度遥测日志**：系统必须输出结构化的保证金健康度遥测日志（JSON 格式），包含时间戳、`maintenance_margin`、`margin_balance`、资金使用率、水位线级别、数据延迟状态。
   - 验收条件：[保证金健康度计算执行时] → [输出 JSON 格式日志，包含 timestamp/maintenance_margin/margin_balance/utilization/waterline_level/data_staleness 字段]

2. **延迟遥测指标持久化**：Tick-to-Trade 延迟序列必须写入可查询的结构化存储，保留不少于 90 天，支持按时间范围查询 P50/P95/P99 延迟统计。
   - 验收条件：[延迟遥测数据写入后] → [可按时间范围查询 P50/P95/P99 延迟统计]

3. **Testnet 滑点偏离度报告**：每日必须输出结构化的 Testnet 滑点偏离度报告，包含按 IV 分位数分层的滑点分布、挂单衰减踏空率、`decay_approach_factor` 微调建议。
   - 验收条件：[每日滑点偏离度统计完成] → [输出包含 IV 分位数分层滑点/踏空率/微调建议的结构化报告]

4. **熔断事件告警**：延迟熔断器每次触发和恢复时，必须记录结构化告警日志，包含触发时间、恢复时间、触发时延迟值、持续时间。
   - 验收条件：[延迟熔断器触发或恢复] → [记录包含 trigger_time/recover_time/trigger_latency/duration 的结构化告警]

## **4.5 兼容性**

1. **Deribit/OKX 双交易所兼容**：保证金健康度水位线计算逻辑必须同时兼容 Deribit 和 OKX 的 WebSocket 私有频道数据格式，通过适配器模式屏蔽差异。
   - 验收条件：[连接 Deribit WebSocket] → [保证金健康度水位线正常输出]
   - 验收条件：[连接 OKX WebSocket] → [保证金健康度水位线正常输出]

2. **L4 执行风控层向后兼容**：保证金健康度水位线信号必须以最小侵入方式集成到现有 L4 执行风控层，不破坏已有的 50% 盈利平仓、21 DTE 强制轮换、末日对冲基金等风控逻辑。
   - 验收条件：[集成保证金健康度检查后] → [L4 现有风控逻辑全部正常工作，无功能退化]

3. **L1 数据输入层向后兼容**：延迟遥测埋点必须以最小侵入方式集成到现有 L1 数据输入层的核心轮询逻辑中，不破坏已有的 ccxt 数据拉取、WebSocket 订单簿订阅等功能。
   - 验收条件：[集成延迟遥测埋点后] → [L1 现有数据拉取功能全部正常工作，无功能退化]

4. **Python 版本**：系统必须兼容 Python 3.11 及以上版本。
   - 验收条件：[在 Python 3.11 环境下运行] → [所有模块正常工作，无版本兼容性错误]

## **4.6 技术约束**

1. **核心依赖锁定**：必须使用 `asyncio`、`websockets`（或 `aiohttp`）、`ccxt` 作为核心依赖，禁止替换为功能等价的其他库。
   - 验收条件：[代码审查] → [核心模块仅使用指定依赖库实现]

2. **命名规范**：变量名使用 snake_case（如 `margin_utilization_ratio`），类名使用 PascalCase（如 `MarginHealthMonitor`），指标名使用大写下划线（如 `TICK_TO_TRADE_LATENCY_MS`）。
   - 验收条件：[代码审查] → [命名规范完全一致]

3. **TDD 纪律**：所有核心逻辑（保证金健康度计算、延迟遥测、熔断判定、滑点偏离度统计）必须在实现前编写测试用例，测试覆盖率不低于 90%。
   - 验收条件：[代码提交] → [核心逻辑测试覆盖率 ≥ 90%，所有测试通过]

4. **import 路径规范**：所有内部模块引用使用 `from src.xxx` 格式。
   - 验收条件：[代码审查] → [import 语句均使用 from src.xxx 格式]

# **5. 核心能力**

## **5.1 交易所真实保证金模拟（Portfolio Margin 穿透）**

### **5.1.1 业务规则**

1. **WebSocket 私有频道订阅规则**：When 系统启动时，the MarginHealthMonitor shall 通过 WSS 连接订阅 Deribit 或 OKX 的私有 WebSocket 频道，实时接收 `maintenance_margin`（维持保证金）和 `margin_balance`（保证金余额）字段。
   - 验收条件：[系统启动后连接 Deribit WebSocket] → [成功订阅私有频道，实时接收 maintenance_margin 和 margin_balance]
   - 验收条件：[系统启动后连接 OKX WebSocket] → [成功订阅私有频道，实时接收保证金数据]

2. **资金使用率计算规则**：When 系统接收到新的 `maintenance_margin` 和 `margin_balance` 数据时，the MarginHealthMonitor shall 立即计算资金使用率 `margin_utilization_ratio = maintenance_margin / margin_balance`。
   - 验收条件：[接收到 maintenance_margin=5000, margin_balance=10000] → [计算 margin_utilization_ratio=0.50]

3. **三级水位线判定规则**：When 资金使用率计算完成后，the MarginHealthMonitor shall 根据以下阈值输出水位线级别信号：
   - 正常（NORMAL）：`margin_utilization_ratio < 0.60`
   - 警告（WARNING）：`0.60 ≤ margin_utilization_ratio < 0.80`
   - 紧急（CRITICAL）：`margin_utilization_ratio ≥ 0.80`
   - 验收条件：[margin_utilization_ratio=0.45] → [水位线级别为 NORMAL]
   - 验收条件：[margin_utilization_ratio=0.65] → [水位线级别为 WARNING]
   - 验收条件：[margin_utilization_ratio=0.85] → [水位线级别为 CRITICAL]

4. **紧急水位线强制平仓规则**：When 水位线级别为 CRITICAL 时，the L4 执行风控层 shall 立即触发强制市价平仓或对冲操作，优先平仓占用保证金最大的持仓，直至资金使用率降至 WARNING 阈值以下。
   - 验收条件：[水位线级别为 CRITICAL] → [L4 立即触发强制平仓，优先平仓最大保证金持仓]
   - 验收条件：[强制平仓后 margin_utilization_ratio 降至 0.75] → [水位线级别降为 WARNING，停止强制平仓]

5. **警告水位线禁止新开仓规则**：While 水位线级别为 WARNING，the L4 执行风控层 shall 禁止任何新的开仓操作，仅允许平仓或对冲操作。
   - 验收条件：[水位线级别为 WARNING 时收到新开仓指令] → [L4 拒绝执行新开仓，仅允许平仓/对冲]

6. **正常水位线自由交易规则**：While 水位线级别为 NORMAL，the L4 执行风控层 shall 允许正常的策略执行，包括新开仓操作。
   - 验收条件：[水位线级别为 NORMAL 时收到新开仓指令] → [L4 正常执行开仓操作]

7. **保证金数据断线降级规则**：If 交易所 WebSocket 私有频道断连超过 30 秒，the MarginHealthMonitor shall 将水位线信号升级为 WARNING 级别，并标注"数据延迟"状态。
   - 验收条件：[WebSocket 私有频道断连 35 秒] → [水位线信号升级为 WARNING，标注 data_staleness=True]

8. **保证金数据零值保护规则**：If 接收到的 `margin_balance` 为 0 或负数，the MarginHealthMonitor shall 立即将水位线信号设为 CRITICAL 级别，并记录 ERROR 告警。
   - 验收条件：[接收到 margin_balance=0] → [水位线信号为 CRITICAL，记录 ERROR 告警]
   - 验收条件：[接收到 margin_balance=-100] → [水位线信号为 CRITICAL，记录 ERROR 告警]

9. **水位线信号优先级规则**：When 保证金健康度水位线信号与 RL 死亡惩罚（8% 回撤）同时触发时，the L4 执行风控层 shall 优先响应保证金健康度水位线信号，因为 PM 爆炸是交易所强平的物理现实，优先级高于理论回撤。
   - 验收条件：[水位线 CRITICAL 与 RL 死亡惩罚同时触发] → [L4 优先执行保证金水位线驱动的强制平仓]

10. **禁止项**：系统禁止仅依赖理论回撤（8% 死亡惩罚）进行止损决策而忽略真实保证金数据，禁止在保证金数据可用时使用 BS 模型估算保证金替代真实值，禁止绕过保证金健康度检查执行开仓操作。
    - 验收条件：[L4 执行开仓操作时] → [必须检查保证金健康度水位线，无跳过路径]
    - 验收条件：[保证金数据可用时] → [使用交易所真实保证金数据，非 BS 模型估算值]

### **5.1.2 交互流程**

```plantuml
@startuml
participant "Deribit/OKX\nWebSocket私有频道" as ws
participant "MarginHealthMonitor\n保证金健康度监控" as monitor
participant "L4 执行风控层" as l4
participant "交易所\n(执行平仓)" as exchange

ws -> monitor : 推送 maintenance_margin / margin_balance
monitor -> monitor : 计算 margin_utilization_ratio
monitor -> monitor : 判定水位线级别

alt CRITICAL (≥80%)
    monitor -> l4 : 水位线信号=CRITICAL
    l4 -> l4 : 优先平仓最大保证金持仓
    l4 -> exchange : 提交市价平仓单
    exchange --> l4 : 平仓成交回报
    l4 -> monitor : 重新检查水位线
else WARNING (60%-80%)
    monitor -> l4 : 水位线信号=WARNING
    l4 -> l4 : 禁止新开仓，仅允许平仓/对冲
else NORMAL (<60%)
    monitor -> l4 : 水位线信号=NORMAL
    l4 -> l4 : 允许正常策略执行
end

@enduml
```

### **5.1.3 异常场景**

1. **WebSocket 私有频道认证失败**
   - 触发条件：API 密钥无效或权限不足导致 WebSocket 私有频道认证失败
   - 系统行为：记录 ERROR 告警，将水位线信号设为 WARNING（保守策略），标注"认证失败"
   - 用户感知：系统日志记录 ERROR 告警，标注认证失败详情

2. **保证金数据异常跳变**
   - 触发条件：`maintenance_margin` 在 1 秒内增长超过 300%（疑似 PM 非线性爆炸）
   - 系统行为：立即将水位线信号设为 CRITICAL，记录 ERROR 告警，标注"PM 爆炸检测"
   - 用户感知：系统日志记录 ERROR 告警，标注 PM 爆炸检测及保证金跳变幅度

3. **margin_balance 持续下降**
   - 触发条件：`margin_balance` 连续 5 分钟持续下降且速率递增
   - 系统行为：记录 WARN 告警，提前将水位线级别提升一级（NORMAL→WARNING 或 WARNING→CRITICAL）
   - 用户感知：系统日志记录 WARN 告警，标注保证金余额下降趋势

4. **强制平仓执行失败**
   - 触发条件：L4 提交的强制市价平仓单因流动性不足或交易所错误而执行失败
   - 系统行为：以 5 秒间隔重试平仓，最多重试 12 次（1 分钟内）；若仍失败，触发紧急运维告警
   - 用户感知：系统日志记录 ERROR 告警，标注平仓失败及重试状态

## **5.2 Python GIL 下的异步延迟遥测（Latency Telemetry）**

### **5.2.1 业务规则**

1. **Tick-to-Trade 延迟埋点规则**：When L1 数据输入层的核心轮询逻辑接收到交易所 WebSocket 推送的订单簿深度数据时，the LatencyTelemetry shall 立即计算 `tick_to_trade_latency = local_timestamp - exchange_timestamp`，其中 `local_timestamp` 使用 `time.perf_counter()` 获取，`exchange_timestamp` 从推送消息的 `timestamp` 字段提取。
   - 验收条件：[接收到订单簿深度推送消息] → [系统计算 tick_to_trade_latency 并记录至遥测流水线]

2. **延迟遥测持续采集规则**：The LatencyTelemetry shall 持续采集 Tick-to-Trade 延迟序列，采集频率与订单簿深度推送频率一致，不得因单次计算异常而中断遥测。
   - 验收条件：[核心轮询持续运行] → [Tick-to-Trade 延迟序列持续采集，无中断]

3. **延迟统计窗口规则**：The LatencyTelemetry shall 维护一个滑动时间窗口（默认 60 秒），计算窗口内的 P50、P95、P99 延迟统计值，每秒更新一次。
   - 验收条件：[延迟遥测运行 60 秒后] → [输出 P50/P95/P99 延迟统计值，每秒更新]

4. **200ms 熔断触发规则**：When 滑动窗口内的 P95 Tick-to-Trade 延迟超过 200ms，the LatencyCircuitBreaker shall 立即触发熔断信号，强制挂起任何基于 OBI 的激进 Taker 吃单动作。
   - 验收条件：[P95 Tick-to-Trade 延迟超过 200ms] → [熔断器触发，OBI 狙击手模式被挂起]

5. **熔断恢复规则**：When 滑动窗口内的 P95 Tick-to-Trade 延迟回落至 150ms 以下（滞后回差），the LatencyCircuitBreaker shall 解除熔断信号，恢复 OBI 狙击手模式的正常运作。
   - 验收条件：[P95 延迟从 200ms 以上回落至 140ms] → [熔断解除，OBI 狙击手模式恢复正常]

6. **熔断期间执行降级规则**：While 熔断信号处于激活状态，the L4 执行风控层 shall 仅允许被动 Maker 限价单执行，绝对禁止 Taker 市价单，即使 OBI ≤ -0.8 也不得触发狙击手模式。
   - 验收条件：[熔断激活期间 OBI ≤ -0.8] → [系统仅执行被动 Maker 限价单，不触发狙击手模式]

7. **熔断事件告警规则**：When 熔断器触发或恢复时，the LatencyCircuitBreaker shall 记录结构化告警日志，包含触发时间、恢复时间、触发时 P95 延迟值、熔断持续时间。
   - 验收条件：[熔断器触发] → [记录包含 trigger_time/trigger_latency_p95 的结构化告警]
   - 验收条件：[熔断器恢复] → [记录包含 recover_time/duration 的结构化告警]

8. **延迟遥测指标持久化规则**：The LatencyTelemetry shall 将 Tick-to-Trade 延迟序列和 P50/P95/P99 统计值写入可查询的结构化存储，保留不少于 90 天。
   - 验收条件：[延迟遥测数据写入后] → [可按时间范围查询 P50/P95/P99 延迟统计]

9. **熔断指令不可被 RL 覆盖规则**：The L5 RL 进化层 shall 不得通过参数热加载机制覆盖或绕过延迟熔断器发出的挂起 OBI 狙击手模式的指令。
   - 验收条件：[延迟熔断器触发挂起指令后] → [OBI 狙击手模式保持挂起状态，RL 参数热加载无法恢复]

10. **禁止项**：系统禁止在熔断激活期间执行任何基于 OBI 的 Taker 市价单，禁止将熔断阈值设为 0（即永远不触发熔断），禁止在延迟遥测数据缺失时默认延迟为 0。
    - 验收条件：[熔断激活期间] → [无 OBI 驱动的 Taker 市价单被执行]
    - 验收条件：[延迟遥测数据缺失时] → [系统使用最近有效延迟值，不默认为 0]

### **5.2.2 交互流程**

```plantuml
@startuml
participant "交易所\nWebSocket公有频道" as ws
participant "L1 核心轮询\n(埋点)" as poller
participant "LatencyTelemetry\n延迟遥测" as telemetry
participant "LatencyCircuitBreaker\n延迟熔断器" as breaker
participant "L4 执行风控层" as l4

ws -> poller : 推送订单簿深度(含exchange_timestamp)
poller -> poller : 获取 local_timestamp
poller -> telemetry : tick_to_trade_latency = local - exchange

telemetry -> telemetry : 滑动窗口(60s)计算P50/P95/P99

alt P95 > 200ms
    telemetry -> breaker : 触发熔断信号
    breaker -> l4 : 挂起OBI狙击手模式
    l4 -> l4 : 仅允许被动Maker限价单
else P95 < 150ms (滞后回差)
    telemetry -> breaker : 解除熔断信号
    breaker -> l4 : 恢复OBI狙击手模式
    l4 -> l4 : 恢复正常策略执行
end

@enduml
```

### **5.2.3 异常场景**

1. **交易所时间戳缺失**
   - 触发条件：WebSocket 推送消息中缺少 `timestamp` 字段
   - 系统行为：跳过该次延迟计算，记录 WARN 告警，使用最近有效延迟值
   - 用户感知：系统日志记录 WARN 告警，标注时间戳缺失

2. **本地时钟与交易所时钟不同步**
   - 触发条件：计算出的 Tick-to-Trade 延迟为负数（本地时钟快于交易所时钟）
   - 系统行为：记录 WARN 告警，将该次延迟值截断为 0ms，标注"时钟偏移"
   - 用户感知：系统日志记录 WARN 告警，标注时钟偏移及偏移量

3. **延迟遥测持续高延迟**
   - 触发条件：P95 Tick-to-Trade 延迟连续 5 分钟超过 200ms
   - 系统行为：维持熔断状态，记录 ERROR 告警，建议运维检查事件循环阻塞原因
   - 用户感知：系统日志记录 ERROR 告警，标注持续高延迟及建议排查方向

4. **滑动窗口数据不足**
   - 触发条件：系统启动后 60 秒内，滑动窗口内延迟数据不足
   - 系统行为：使用已有数据计算统计值，若数据量不足 10 条则不触发熔断（避免误判）
   - 用户感知：系统日志记录 INFO 提示，标注遥测数据不足

## **5.3 实盘滑点与"幽灵流动性"验证（Paper Trading 降维打击）**

### **5.3.1 业务规则**

1. **Testnet 环境接入规则**：When 系统进入前向测试阶段时，the PaperTradingValidator shall 接入 Deribit 或 OKX 的 Testnet 环境，使用 Testnet API 密钥进行认证，所有订单发送至 Testnet URL。
   - 验收条件：[系统启动前向测试] → [成功连接 Deribit/OKX Testnet，订单发送至 Testnet URL]

2. **Testnet 与生产环境隔离规则**：While 系统处于 Testnet 前向测试阶段，the PaperTradingValidator shall 绝对禁止将订单发送至生产环境，必须通过配置级别的 URL 隔离确保。
   - 验收条件：[Testnet 前向测试执行时] → [所有订单 URL 指向 Testnet 域名，无生产环境域名]

3. **前向测试持续时间规则**：The PaperTradingValidator shall 持续运行 Testnet 前向测试至少 14 天（两周），期间不得因非致命错误中断测试。
   - 验收条件：[Testnet 前向测试启动后] → [持续运行至少 14 天，无非致命中断]

4. **滑点偏离度计算规则**：When Testnet 返回订单成交回报时，the PaperTradingValidator shall 立即计算滑点偏离度 `slippage_deviation = (actual_fill_price - intended_price) / intended_price`，其中 `intended_price` 为策略生成节点发出的订单目标价格，`actual_fill_price` 为 Testnet 返回的实际成交均价。
   - 验收条件：[Testnet 返回 actual_fill_price=50500, intended_price=50000] → [计算 slippage_deviation=0.01 (1%)]

5. **IV 分位数分层滑点统计规则**：The PaperTradingValidator shall 按当前 IV 的历史分位数（< 25%、25%-50%、50%-75%、75%-90%、> 90%）对滑点偏离度进行分层统计，输出各分位数区间的滑点均值、中位数和最大值。
   - 验收条件：[滑点偏离度统计执行时] → [输出按 IV 分位数分层的滑点均值/中位数/最大值]

6. **挂单衰减踏空率统计规则**：The PaperTradingValidator shall 统计 Pegged SOR 订单因做市商撤单（Spoofing）导致无法在预期价格成交，最终被迫追高成交的比例 `pegged_decay_miss_rate = pegged_miss_count / pegged_total_count`。
   - 验收条件：[Pegged SOR 订单执行 100 次，其中 30 次追高成交] → [pegged_decay_miss_rate=0.30]

7. **decay_approach_factor 微调触发规则**：When Testnet 前向测试满 14 天且 `pegged_decay_miss_rate > 0.20` 时，the PaperTradingValidator shall 生成 `decay_approach_factor` 微调建议，建议方向为增大该因子（使挂单更快逼近对手盘以减少踏空），微调幅度为当前值的 10%-20%。
   - 验收条件：[pegged_decay_miss_rate=0.30 时] → [生成增大 decay_approach_factor 10%-20% 的微调建议]

8. **decay_approach_factor 微调安全约束规则**：When 生成 `decay_approach_factor` 微调建议时，the PaperTradingValidator shall 确保微调后的因子值不超过当前值的 1.5 倍，且不超过 L5 RL 进化层的参数护城河红线。
   - 验收条件：[当前 decay_approach_factor=0.5 时] → [微调建议值不超过 0.75]
   - 验收条件：[微调建议值超过 RL 护城河红线] → [截断至红线值]

9. **微调建议人工确认规则**：When `decay_approach_factor` 微调建议生成后，the PaperTradingValidator shall 将建议输出至量化研究员审查，必须经人工确认后方可注入 L5 RL 进化层。
   - 验收条件：[微调建议生成后] → [等待人工确认，未确认前不自动注入]

10. **极端 IV 滑点告警规则**：If 在 IV > 历史 90 分位数时，滑点偏离度超过 2%，the PaperTradingValidator shall 记录 ERROR 告警，标注"极端 IV 滑点超限"，并在报告中标记该区间为"高风险区"。
    - 验收条件：[IV > 90 分位数且 slippage_deviation > 2%] → [记录 ERROR 告警，标记高风险区]

11. **每日滑点偏离度报告规则**：When 每日 Testnet 交易数据汇总完成时，the PaperTradingValidator shall 输出结构化的每日滑点偏离度报告，包含：总订单数、总成交数、平均滑点偏离度、按 IV 分位数分层的滑点分布、挂单衰减踏空率、`decay_approach_factor` 微调建议。
    - 验收条件：[每日滑点统计完成] → [输出包含上述所有字段的结构化报告]

12. **禁止项**：系统禁止将 Testnet 前向测试数据用于回测拟合（过拟合风险），禁止在 Testnet 前向测试未满 14 天前生成微调建议，禁止自动将微调建议注入 L5 而不经人工确认。
    - 验收条件：[Testnet 前向测试第 7 天] → [不生成 decay_approach_factor 微调建议]
    - 验收条件：[微调建议生成后] → [不自动注入 L5，等待人工确认]

### **5.3.2 交互流程**

```plantuml
@startuml
participant "策略生成节点" as strategy
participant "PaperTradingValidator\n实盘滑点验证" as validator
participant "Deribit/OKX\nTestnet" as testnet
participant "L5 RL进化层" as l5
actor "量化研究员" as researcher

strategy -> validator : 输出 intended_price (意图成交价)
validator -> testnet : 提交订单至 Testnet
testnet --> validator : 返回 actual_fill_price (真实成交价)

validator -> validator : 计算 slippage_deviation
validator -> validator : 按 IV 分位数分层统计
validator -> validator : 统计 pegged_decay_miss_rate

alt pegged_decay_miss_rate > 20% 且 测试满14天
    validator -> validator : 生成 decay_approach_factor 微调建议
    validator -> researcher : 输出微调建议供审查
    researcher -> l5 : 人工确认后注入微调参数
else pegged_decay_miss_rate ≤ 20%
    validator -> validator : 记录正常，不生成微调建议
end

validator -> validator : 输出每日滑点偏离度报告

@enduml
```

### **5.3.3 异常场景**

1. **Testnet 环境不可达**
   - 触发条件：Deribit/OKX Testnet API 无法访问或返回错误
   - 系统行为：记录 ERROR 告警，暂停前向测试，以 5 分钟间隔重试连接；连续 1 小时无法连接则触发运维告警
   - 用户感知：系统日志记录 ERROR 告警，标注 Testnet 不可达

2. **Testnet 订单全部未成交**
   - 触发条件：连续 24 小时内所有提交至 Testnet 的订单均未成交
   - 系统行为：记录 WARN 告警，标注"Testnet 流动性枯竭"，建议检查 Testnet 环境状态
   - 用户感知：系统日志记录 WARN 告警，标注 Testnet 流动性异常

3. **意图成交价与实际成交价偏差极大**
   - 触发条件：单笔订单的滑点偏离度超过 10%（疑似 Testnet 数据异常或订单逻辑错误）
   - 系统行为：记录 ERROR 告警，将该笔订单标记为"异常数据点"并排除出统计，不纳入微调建议计算
   - 用户感知：系统日志记录 ERROR 告警，标注异常滑点及排除处理

4. **Pegged SOR 订单在 Testnet 上无法模拟衰减**
   - 触发条件：Testnet 环境不支持 Pegged SOR 算法的时间衰减模拟
   - 系统行为：记录 WARN 告警，在滑点报告中标注"Pegged SOR 衰减模拟受限"，仅统计市价单滑点
   - 用户感知：系统日志记录 WARN 告警，标注衰减模拟受限

5. **decay_approach_factor 微调建议被拒绝**
   - 触发条件：量化研究员审查后拒绝微调建议
   - 系统行为：保留当前 `decay_approach_factor` 不变，记录拒绝原因，继续 Testnet 前向测试
   - 用户感知：系统日志记录 INFO 提示，标注微调建议被拒绝及原因

# **6. 数据约束**

## **6.1 交易所保证金数据**

1. **maintenance_margin**：必须为非负浮点数，单位为 USD，精度不低于小数点后 2 位。
2. **margin_balance**：必须为浮点数，单位为 USD，精度不低于小数点后 2 位，正常情况下必须为正值。
3. **margin_utilization_ratio**：必须为浮点数，取值范围 [0.0, +∞)，正常情况下不超过 1.0。
4. **数据推送频率**：Deribit/OKX 私有频道推送频率不低于每秒 1 次。

## **6.2 延迟遥测数据**

1. **tick_to_trade_latency**：必须为非负浮点数，单位为毫秒（ms），精度不低于 0.01ms。
2. **exchange_timestamp**：必须为 UNIX 时间戳，精度为毫秒级。
3. **local_timestamp**：必须为 `time.perf_counter()` 返回的高精度时间戳。
4. **P50/P95/P99 延迟**：必须为非负浮点数，单位为毫秒（ms）。
5. **滑动窗口大小**：必须为正整数，单位为秒，默认值 60。
6. **熔断触发阈值**：必须为正浮点数，固定值 200ms。
7. **熔断恢复阈值**：必须为正浮点数，固定值 150ms（滞后回差）。

## **6.3 Testnet 滑点数据**

1. **intended_price**：必须为正浮点数，单位为标的资产计价货币，精度不低于小数点后 2 位。
2. **actual_fill_price**：必须为正浮点数，单位为标的资产计价货币，精度不低于小数点后 2 位。
3. **slippage_deviation**：必须为浮点数，取值范围 (-∞, +∞)，正值表示不利滑点（追高），负值表示有利滑点。
4. **pegged_decay_miss_rate**：必须为浮点数，取值范围 [0.0, 1.0]。
5. **前向测试最短持续时间**：必须为正整数，固定值 14 天。
6. **微调触发阈值**：`pegged_decay_miss_rate` 必须超过 0.20（20%）才触发微调建议。
7. **微调幅度范围**：必须为当前 `decay_approach_factor` 值的 10%-20%。
8. **微调安全上限**：微调后值不得超过当前值的 1.5 倍。

## **6.4 保证金健康度水位线信号**

1. **waterline_level**：必须为枚举值，取值范围为 {NORMAL, WARNING, CRITICAL}。
2. **NORMAL 阈值**：`margin_utilization_ratio < 0.60`。
3. **WARNING 阈值**：`0.60 ≤ margin_utilization_ratio < 0.80`。
4. **CRITICAL 阈值**：`margin_utilization_ratio ≥ 0.80`。
5. **数据延迟标记**：必须为布尔值，WebSocket 断连超过 30 秒时为 True。

## **6.5 延迟熔断信号**

1. **circuit_breaker_state**：必须为枚举值，取值范围为 {OPEN, CLOSED}，OPEN 表示熔断激活，CLOSED 表示熔断关闭。
2. **熔断触发条件**：P95 Tick-to-Trade 延迟 > 200ms。
3. **熔断恢复条件**：P95 Tick-to-Trade 延迟 < 150ms。
4. **熔断期间执行约束**：仅允许被动 Maker 限价单，禁止 Taker 市价单。