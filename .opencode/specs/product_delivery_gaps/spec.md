# **1. 组件定位**

## **1.1 核心职责**

本组件负责识别AVV量化期权交易系统从"可运行原型"到"可交付产品"的全部差距，并定义弥补这些差距的需求规格，实现产品从技术验证到用户可用的跨越。

## **1.2 核心输入**

1. **production_hardening规格**：已完成的生产硬化需求（OKX集成、下单生产化、端到端链路等）
2. **存量代码审计结果**：751测试通过的后端5层架构、前端React+TS界面、Docker部署等已实现功能
3. **产品交付标准**：用户可操作性、数据可靠性、交易安全性、策略有效性、运维可观测性、合规审计、性能可靠性、部署交付、文档支持、商业化准备共10个维度的产品级要求

## **1.3 核心输出**

1. **差距需求清单**：按P0-P3优先级分类的完整需求列表，含需求ID、描述、验收标准、当前状态、差距分析
2. **优先级排序**：P0阻塞交付→P1关键缺失→P2重要改进→P3优化项的递进优先级
3. **验收标准**：每条需求的EARS格式验收条件，确保可测试

## **1.4 职责边界**

1. **不负责**：具体技术实现方案（由design.md负责）
2. **不负责**：任务拆解和编码排期（由tasks.md负责）
3. **不负责**：已有production_hardening规格中已覆盖的需求重复定义
4. **不负责**：HMM/PPO算法改进（属于模型研发范畴）
5. **负责**：从产品经理视角识别production_hardening规格未覆盖的产品交付差距

# **2. 领域术语**

**产品交付差距（Product Delivery Gap）**
: 系统当前实现状态与"用户可独立部署、配置、运行、监控、排障"的产品交付标准之间的差距，特指功能缺失、体验断裂、安全薄弱、合规不足等阻碍产品交付的问题。

**Onboarding流程**
: 用户首次使用产品时，引导其完成必要配置（API Key、交易参数、风控阈值）并验证系统可用性的交互流程。

**数据回填（Backfill）**
: 系统启动后或数据源断线恢复后，自动从交易所API拉取缺失时段的历史数据，填补数据缺口的过程。

**策略衰退（Strategy Decay）**
: 交易策略在实盘运行中因市场结构变化导致Alpha衰减的现象，系统必须能检测并提示用户。

**RBAC（Role-Based Access Control）**
: 基于角色的访问控制，将系统操作权限按角色分配，区分管理员、交易员、观察者等不同权限级别。

**熔断器（Circuit Breaker）**
: 当连续错误次数超过阈值时自动切断操作链路的保护机制，防止错误级联扩散。

**Greeks硬编码问题**
: 当前PositionTracker中持仓的delta/gamma/vega/dte使用硬编码默认值（0.0/0.0/0.0/30.0），未从OKX API获取真实Greeks数据，导致风控判断基于虚假数据。

**L4进程看门狗（L4 Watchdog）**
: 监控L4执行引擎进程存活状态的守护机制，当L4进程异常退出时自动重启。

# **3. 角色与边界**

## **3.1 核心角色**

- **交易员**：通过前端配置API凭证、监控持仓与风控状态、手动触发Kill Switch或策略切换、查看交易记录和审计日志
- **系统管理员**：部署系统、配置Redis/环境变量、管理Docker容器、查看监控告警、执行升级回滚
- **合规审计员**：查看审计日志、验证交易记录完整性、导出合规报告

## **3.2 外部系统**

- **OKX v5 API**：提供行情查询、账户查询、订单提交/修改/取消、MMP配置等HTTP接口和实时推送
- **Redis**：作为Pub/Sub消息总线，连接各层模块的数据路由与解耦
- **Prometheus/Grafana**：外部监控系统集成，采集和可视化系统指标
- **Docker Registry**：容器镜像分发和版本管理

## **3.3 交互上下文**

```plantuml
@startuml
left to right direction

actor "交易员" as trader
actor "系统管理员" as admin
actor "合规审计员" as auditor

rectangle "AVV 3.0 产品交付差距" as avv {
    usecase "Onboarding\n引导流程" as onboarding
    usecase "前端完整化\n(登录/持仓/告警/审计)" as frontend
    usecase "数据可靠性\n(回填/校验/监控)" as data
    usecase "交易安全加固\n(Greeks/熔断/看门狗)" as safety
    usecase "运维可观测\n(告警UI/日志聚合)" as observ
    usecase "合规审计\n(RBAC/审计查看/导出)" as compliance
    usecase "部署交付\n(一键部署/升级回滚)" as deploy
    usecase "文档支持\n(手册/FAQ/排障)" as docs
}

cloud "OKX v5 API" as okx
database "Redis" as redis
database "Prometheus" as prom

trader --> onboarding : 首次配置引导
trader --> frontend : 日常交易操作
admin --> deploy : 部署运维
admin --> observ : 监控告警
auditor --> compliance : 审计合规

avv --> okx : 数据获取/交易执行
avv --> redis : 消息路由
avv --> prom : 指标暴露

@enduml
```

# **4. DFX约束**

## **4.1 性能**

1. 前端页面首屏加载时间应当不超过3秒
2. 前端WebSocket消息从后端发布到前端渲染的延迟应当不超过500ms
3. API Gateway的JWT认证验证时间应当不超过10ms
4. 审计日志查询接口响应时间应当不超过2秒（90天内数据）
5. 数据回填任务不得影响正常交易链路的延迟（回填请求必须低优先级）

## **4.2 可靠性**

1. L4进程崩溃后必须在60秒内被看门狗检测并自动重启
2. 前端WebSocket断线后必须在5秒内自动重连并恢复数据流
3. 历史数据回填必须支持断点续传，网络中断后不丢失已拉取数据
4. 系统升级过程中正在执行的订单必须不受影响

## **4.3 安全性**

1. 前端API请求必须携带JWT token，未认证请求必须被拒绝
2. API Key在前端输入后必须通过HTTPS传输，禁止明文存储到localStorage
3. 审计日志必须不可篡改，任何删除或修改操作必须记录
4. 多用户场景下，用户A不得查看用户B的交易数据和API Key
5. 前端不得在URL参数或DOM中暴露API Key明文

## **4.4 可维护性**

1. 所有前端错误必须通过统一错误处理器捕获和展示
2. 后端API必须返回结构化错误码（code + message + detail），前端按错误码分类展示
3. Docker镜像版本必须与Git tag严格对应
4. 配置变更必须通过声明式配置文件管理，禁止硬编码

## **4.5 兼容性**

1. 前端必须支持Chrome 110+和Firefox 110+
2. 后端必须支持Windows 10/11（本地开发）和Ubuntu 22.04（Docker生产）
3. API接口版本变更必须保持向后兼容至少一个大版本
4. 数据库schema变更必须提供自动迁移脚本

# **5. 核心能力**

## **5.1 用户可操作性（Onboarding与首次启动）**

### **5.1.1 业务规则**

1. **首次启动引导规则**：当系统检测到未配置API Key（secrets/secrets.enc不存在或为空）时，必须引导用户进入Onboarding流程，禁止直接进入交易界面
   - 验收条件：[首次启动系统，未配置API Key] → [前端自动跳转至Onboarding页面，提示输入API Key]

2. **API Key输入与验证规则**：用户在前端输入API Key三元组后，系统必须通过OKX Demo Trading环境验证密钥有效性，验证成功后加密存储
   - 验收条件：[用户输入API Key并点击验证] → [系统调用OKX Demo Trading验证，成功则加密存储，失败则提示具体错误]

3. **前端JWT认证集成规则**：前端所有API请求必须携带JWT Authorization header，未登录时必须跳转至登录页面
   - 验收条件：[用户未登录访问任何页面] → [自动跳转至登录页面]

4. **错误提示友好化规则**：所有后端错误必须转换为用户可理解的中文提示，禁止直接展示技术错误信息（如"500 Internal Server Error"）
   - 验收条件：[OKX返回51001余额不足] → [前端显示"账户余额不足，请充值后重试"]

5. **系统启动状态可视化规则**：启动自检的5步过程必须在前端实时展示，每步通过/失败状态必须清晰可见
   - 验收条件：[系统启动中] → [前端显示5步自检进度，失败步骤标红并显示原因]

6. **禁止项**：禁止在未完成API Key验证的情况下进入实盘交易模式
   - 验收条件：[API Key未验证时点击"启动交易"] → [按钮禁用，提示"请先验证API Key"]

### **5.1.2 交互流程**

```plantuml
@startuml
participant "交易员" as trader
participant "前端" as frontend
participant "API Gateway" as gateway
participant "Orchestrator" as orch

trader -> frontend : 首次访问系统
frontend -> frontend : 检测无API Key配置
frontend -> trader : 显示Onboarding页面

trader -> frontend : 输入API Key三元组
frontend -> gateway : PUT /api/v1/config (exchange_api_keys)
gateway -> gateway : EncryptedFileStore加密存储
gateway -> gateway : 验证API Key有效性
gateway --> frontend : 验证结果

alt 验证成功
    frontend -> trader : 显示"API Key验证成功"
    trader -> frontend : 点击"启动系统"
    frontend -> gateway : POST /api/v1/start
    gateway -> orch : 启动信号
    orch -> orch : 5步自检
    orch --> gateway : 自检进度
    gateway --> frontend : 自检状态推送
    frontend -> trader : 显示启动进度
else 验证失败
    frontend -> trader : 显示具体错误原因
end

@enduml
```

### **5.1.3 异常场景**

1. **API Key验证超时**
   - 触发条件：OKX Demo Trading API请求超过10秒未响应
   - 系统行为：提示用户检查网络连接，提供"重试验证"按钮
   - 用户感知：前端显示"验证超时，请检查网络连接后重试"

2. **加密存储写入失败**
   - 触发条件：secrets目录权限不足或磁盘空间不足
   - 系统行为：返回明确错误码，不保存明文到任何位置
   - 用户感知：前端显示"密钥保存失败，请检查系统权限"

3. **JWT token过期**
   - 触发条件：用户长时间未操作，access_token过期
   - 系统行为：自动使用refresh_token续期，续期失败则跳转登录页
   - 用户感知：无感知续期成功；续期失败时跳转登录页

## **5.2 前端功能完整化**

### **5.2.1 业务规则**

1. **登录页面规则**：系统必须提供独立的登录页面，支持用户名密码登录，登录成功后获取JWT token并存储到内存（禁止localStorage存储token）
   - 验收条件：[访问系统任何页面，未登录] → [跳转至登录页面，输入用户名密码后获取token]

2. **持仓查看规则**：前端必须展示从OKX API获取的真实持仓数据，包括合约ID、方向、数量、开仓均价、未实现盈亏、Greeks值
   - 验收条件：[用户进入持仓页面] → [展示真实持仓列表，含delta/gamma/vega/dte等Greeks数据]

3. **告警通知规则**：前端必须实时展示系统告警，按严重程度（CRITICAL/WARNING/INFO）分类显示，CRITICAL告警必须弹窗通知
   - 验收条件：[后端发布CRITICAL告警] → [前端弹窗显示告警内容，同时告警列表新增记录]

4. **审计日志查看规则**：前端必须提供审计日志查看页面，支持按时间范围、操作类型、操作结果筛选
   - 验收条件：[用户进入审计日志页面] → [展示审计记录列表，支持筛选和分页]

5. **Kill Switch可视化规则**：前端必须提供醒目的Kill Switch按钮，触发前必须二次确认，触发后显示系统安全模式状态
   - 验收条件：[用户点击Kill Switch] → [弹出确认对话框，确认后系统进入安全模式，前端显示安全模式标识]

6. **交易历史查看规则**：前端必须展示历史成交记录，含合约、方向、数量、成交价、手续费、成交时间
   - 验收条件：[用户进入交易历史页面] → [展示历史成交列表，支持按日期范围筛选]

7. **禁止项**：禁止前端在localStorage或sessionStorage中存储JWT token或API Key明文
   - 验收条件：[检查浏览器存储] → [无token或API Key明文]

### **5.2.2 交互流程**

```plantuml
@startuml
participant "交易员" as trader
participant "前端" as frontend
participant "API Gateway" as gateway

trader -> frontend : 访问系统
frontend -> frontend : 检查JWT token
alt 未登录
    frontend -> trader : 显示登录页面
    trader -> frontend : 输入用户名密码
    frontend -> gateway : POST /api/v1/auth/login
    gateway --> frontend : JWT token
    frontend -> frontend : 存储token到内存
end

trader -> frontend : 查看持仓
frontend -> gateway : GET /api/v1/positions (Bearer token)
gateway --> frontend : 持仓数据
frontend -> trader : 展示持仓列表

trader -> frontend : 查看告警
frontend -> frontend : WS接收system:alert
frontend -> trader : 实时展示告警通知

@enduml
```

### **5.2.3 异常场景**

1. **JWT认证失败**
   - 触发条件：token无效或过期，且refresh失败
   - 系统行为：清除内存中的token，跳转至登录页
   - 用户感知：页面跳转至登录页，提示"登录已过期，请重新登录"

2. **持仓数据为空**
   - 触发条件：OKX API返回空持仓或API不可用
   - 系统行为：显示"暂无持仓"或"数据获取失败"提示
   - 用户感知：持仓页面显示空状态或错误提示

3. **告警风暴**
   - 触发条件：短时间内收到大量告警
   - 系统行为：前端按5分钟窗口去重，仅展示去重后的告警
   - 用户感知：告警列表不重复刷屏

## **5.3 数据可靠性加固**

### **5.3.1 业务规则**

1. **历史数据回填规则**：系统启动后或数据源断线恢复后，必须自动检测数据缺口并从OKX REST API回填缺失时段的历史数据
   - 验收条件：[系统启动后发现最近1小时数据缺失] → [自动从OKX REST API拉取缺失数据，填补缺口]

2. **数据质量校验规则**：每次数据入库前必须执行质量校验，包括：价格非负、时间戳单调递增、无重复数据、无异常跳变（价格变动超过50%需标记）
   - 验收条件：[收到价格为负的数据] → [数据被拒绝入库，发布system:alert WARNING]

3. **数据缺口检测规则**：系统必须定期（每5分钟）检查时序数据的连续性，发现缺口超过fetch_interval的2倍时必须发布告警
   - 验收条件：[5分钟内无新数据入库] → [发布system:alert WARNING，提示数据源可能断线]

4. **回填限流规则**：数据回填请求必须遵守OKX REST API限流约束（20 requests/2s），回填请求优先级必须低于实时数据请求
   - 验收条件：[回填过程中有实时数据请求] → [实时请求优先，回填请求排队等待]

5. **禁止项**：禁止回填数据覆盖已有的高质量实时数据
   - 验收条件：[回填数据与实时数据时间戳重叠] → [保留实时数据，丢弃回填数据]

### **5.3.2 交互流程**

```plantuml
@startuml
participant "DataIngestor" as ingest
participant "DataValidator" as validator
participant "OKX REST API" as okx
participant "PersistenceStore" as persist
participant "Redis" as redis

ingest -> validator : 新数据点
validator -> validator : 质量校验
alt 校验通过
    validator -> persist : 写入Parquet
    validator -> redis : 发布hmm:market_data
else 校验失败
    validator -> redis : 发布system:alert (数据质量异常)
end

ingest -> ingest : 定期检查数据连续性
ingest -> okx : 检测到缺口，回填请求
okx --> ingest : 历史数据
ingest -> validator : 回填数据校验
validator -> persist : 写入Parquet

@enduml
```

### **5.3.3 异常场景**

1. **回填过程中OKX API限流**
   - 触发条件：回填请求触发429 Too Many Requests
   - 系统行为：暂停回填，等待Retry-After时间后继续
   - 用户感知：前端显示"数据回填暂停，等待API限流恢复"

2. **回填数据与实时数据冲突**
   - 触发条件：回填数据的时间戳与已有实时数据重叠
   - 系统行为：保留实时数据，丢弃回填数据中的重叠部分
   - 用户感知：日志记录丢弃的回填数据条数

3. **数据质量持续异常**
   - 触发条件：连续10次数据校验失败
   - 系统行为：发布CRITICAL告警，标记数据源为degraded
   - 用户感知：前端显示"数据质量持续异常，请检查交易所连接"

## **5.4 交易安全加固**

### **5.4.1 业务规则**

1. **Greeks真实数据规则**：PositionTracker必须从OKX API获取真实的delta/gamma/vega/dte数据，禁止使用硬编码默认值进行风控判断
   - 验收条件：[持仓更新时] → [从OKX API获取真实Greeks数据，PositionTracker使用真实值进行Delta/Vega约束检查]

2. **闪崩保护规则**：当BTC价格在1分钟内下跌超过5%时，系统必须自动暂停新开仓，仅允许平仓和Doom Hedge操作
   - 验收条件：[BTC价格1分钟内下跌6%] → [系统自动暂停新开仓，前端显示"闪崩保护已激活"]

3. **流动性枯竭保护规则**：当OrderBook最优买卖价差超过正常值3倍时，Pegged SOR必须自动切换为等待模式，禁止以不利价格成交
   - 验收条件：[OrderBook价差扩大至正常值4倍] → [Pegged SOR暂停挂单，等待价差恢复]

4. **L4看门狗规则**：Orchestrator必须监控L4进程存活状态，L4进程异常退出后必须在60秒内自动重启
   - 验收条件：[L4进程崩溃] → [60秒内Orchestrator检测并自动重启L4进程，发布system:alert]

5. **连续亏损熔断规则**：当组合连续N个交易日（默认3天）出现亏损时，系统必须自动降低仓位至当前仓位的50%，并发布WARNING告警
   - 验收条件：[连续3天组合亏损] → [自动降仓至50%，发布WARNING告警]

6. **单笔订单限额规则**：单笔订单金额不得超过账户权益的max_single_order_ratio（默认5%），超过时必须拒绝
   - 验收条件：[账户权益10000 USDT，尝试下单600 USDT] → [订单被拒绝，提示"单笔订单超限"]

7. **禁止项**：禁止在Greeks数据缺失时执行依赖Greeks的风控判断
   - 验收条件：[Greeks数据获取失败] → [系统进入安全模式，禁止新开仓]

### **5.4.2 交互流程**

```plantuml
@startuml
participant "OKX WS" as ws
participant "ExecutionEngineV2" as exec
participant "PositionTracker" as pos
participant "FlashCrashDetector" as flash
participant "L4 Watchdog" as watchdog
participant "Orchestrator" as orch

ws -> exec : 价格更新
exec -> pos : 更新持仓Greeks（真实数据）
pos -> pos : Delta/Vega约束检查

exec -> flash : 检测价格变动
alt 1分钟内下跌>5%
    flash -> exec : 暂停新开仓
    flash -> orch : 发布system:alert CRITICAL
end

watchdog -> orch : L4进程状态检查
alt L4进程退出
    orch -> orch : 自动重启L4
    orch -> orch : 发布system:alert WARNING
end

@enduml
```

### **5.4.3 异常场景**

1. **Greeks数据获取失败**
   - 触发条件：OKX API返回Greeks数据异常或超时
   - 系统行为：使用最近一次有效的Greeks数据（TTL=300s），超过TTL则进入安全模式
   - 用户感知：前端显示"Greeks数据过期，系统进入安全模式"

2. **L4重启后订单状态不一致**
   - 触发条件：L4崩溃重启后，本地订单状态与OKX服务端不一致
   - 系统行为：重启后首先调用OKX API同步所有订单状态，再恢复交易
   - 用户感知：前端显示"L4重启中，正在同步订单状态"

3. **闪崩保护误触发**
   - 触发条件：价格短暂波动触发闪崩保护后迅速恢复
   - 系统行为：闪崩保护持续至少5分钟，5分钟后若价格恢复则自动解除
   - 用户感知：前端显示"闪崩保护已激活，预计5分钟后评估解除"

## **5.5 策略有效性保障**

### **5.5.1 业务规则**

1. **策略衰退检测规则**：系统必须持续监控策略的滚动Sharpe Ratio，当30天滚动Sharpe低于策略启动时Sharpe的50%时，必须发布WARNING告警
   - 验收条件：[策略30天滚动Sharpe降至启动时Sharpe的40%] → [发布WARNING告警"策略Alpha衰退"]

2. **实盘与回测差异报告规则**：系统必须每日生成实盘与回测的差异报告，包括：成交滑点差异、持仓偏差、收益偏差，偏差超过阈值时发布告警
   - 验收条件：[实盘日均滑点比回测高50%以上] → [发布WARNING告警"实盘滑点异常偏高"]

3. **HMM模型漂移检测规则**：当HMM regime概率分布与最近30天均值偏差超过2个标准差时，必须发布WARNING告警，提示模型可能需要重新训练
   - 验收条件：[regime概率分布偏差超过2σ] → [发布WARNING告警"HMM模型漂移"]

4. **回测可信度验证规则**：回测报告必须包含过拟合风险指标（样本内/样本外Sharpe比值、参数敏感性分析），过拟合风险高时必须在报告中标注警告
   - 验收条件：[样本内Sharpe/样本外Sharpe > 2.0] → [回测报告标注"过拟合风险高"]

5. **禁止项**：禁止在策略衰退告警未处理的情况下自动增加仓位
   - 验收条件：[存在未处理的策略衰退告警] → [系统禁止增加仓位]

### **5.5.2 交互流程**

```plantuml
@startuml
participant "RLOptimizer" as rl
participant "StrategyMonitor" as monitor
participant "BacktestEngine" as backtest
participant "Redis" as redis

rl -> monitor : 每日策略绩效数据
monitor -> monitor : 计算滚动Sharpe
alt Sharpe衰退>50%
    monitor -> redis : 发布system:alert WARNING
end

backtest -> backtest : 每日回测对比
backtest -> monitor : 实盘vs回测差异
alt 偏差超阈值
    monitor -> redis : 发布system:alert WARNING
end

@enduml
```

### **5.5.3 异常场景**

1. **策略绩效数据不足**
   - 触发条件：策略运行不足30天，无法计算滚动Sharpe
   - 系统行为：标注"数据不足"，不发布衰退告警
   - 用户感知：前端显示"策略衰退检测：数据积累中（N/30天）"

2. **回测数据缺失**
   - 触发条件：无法加载对应时段的Parquet历史数据
   - 系统行为：跳过该时段的差异对比，记录WARNING日志
   - 用户感知：差异报告标注"部分时段数据缺失"

## **5.6 运维可观测性增强**

### **5.6.1 业务规则**

1. **前端告警中心规则**：前端必须提供独立的告警中心页面，实时展示所有系统告警，支持按级别（CRITICAL/WARNING/INFO）、模块、时间范围筛选
   - 验收条件：[用户进入告警中心] → [展示实时告警列表，CRITICAL告警置顶，支持筛选]

2. **告警可操作性规则**：每条告警必须附带建议操作（如"检查API Key配置"、"降低仓位"），用户可一键执行建议操作或标记告警已处理
   - 验收条件：[保证金率告警] → [告警附带"降低仓位"操作按钮，点击后执行降仓]

3. **系统拓扑可视化规则**：前端必须展示5层架构的运行状态拓扑图，每层显示healthy/degraded/down状态，点击可展开查看详细信息
   - 验收条件：[用户进入系统状态页面] → [展示5层拓扑图，L4显示degraded状态]

4. **关键业务指标仪表盘规则**：前端HUD Dashboard必须展示关键业务指标：组合Delta、保证金率、OBI值、Doom Hedge状态、策略Sharpe、未实现盈亏
   - 验收条件：[用户进入HUD Dashboard] → [展示6项关键业务指标的实时数值和趋势图]

5. **日志聚合与搜索规则**：前端必须提供日志搜索功能，支持按关键词、模块名、时间范围搜索结构化日志
   - 验收条件：[用户输入"margin"搜索] → [展示所有包含margin关键词的日志条目]

6. **禁止项**：禁止告警中心展示已超过30天且已处理的告警（自动归档）
   - 验收条件：[告警中心查询] → [不展示30天前已处理的告警]

### **5.6.2 交互流程**

```plantuml
@startuml
participant "交易员" as trader
participant "前端告警中心" as alert_ui
participant "API Gateway" as gateway
participant "Redis" as redis

redis -> gateway : system:alert消息
gateway -> alert_ui : WS推送告警
alert_ui -> trader : 展示告警通知

trader -> alert_ui : 点击告警建议操作
alert_ui -> gateway : 执行建议操作API
gateway -> redis : 发布操作指令
redis -> gateway : 操作结果
gateway -> alert_ui : 操作成功/失败
alert_ui -> trader : 展示操作结果

@enduml
```

### **5.6.3 异常场景**

1. **告警推送延迟**
   - 触发条件：Redis Pub/Sub消息积压
   - 系统行为：前端显示告警时间戳，用户可判断延迟
   - 用户感知：告警列表显示"延迟N秒"

2. **建议操作执行失败**
   - 触发条件：用户点击建议操作但执行失败
   - 系统行为：展示失败原因，提供重试按钮
   - 用户感知：前端显示"操作执行失败：[原因]，点击重试"

## **5.7 合规与审计完善**

### **5.7.1 业务规则**

1. **RBAC权限管理规则**：系统必须支持至少3种角色：管理员（全部权限）、交易员（交易和查看权限）、观察者（仅查看权限），不同角色访问不同API端点
   - 验收条件：[观察者尝试调用Kill Switch] → [返回403 Forbidden，前端提示"权限不足"]

2. **审计日志前端查看规则**：前端必须提供审计日志查看页面，支持按时间范围、操作类型（下单/撤单/参数变更/Kill Switch/风控触发）、操作结果筛选
   - 验收条件：[用户进入审计日志页面，筛选"下单"操作] → [展示所有下单操作的审计记录]

3. **审计日志导出规则**：前端必须支持将审计日志导出为CSV格式，导出范围由筛选条件决定
   - 验收条件：[用户选择日期范围后点击导出] → [下载CSV文件，包含筛选范围内的审计记录]

4. **交易记录完整性校验规则**：系统必须每日自动校验本地交易记录与OKX交易记录的一致性，不一致时发布CRITICAL告警
   - 验收条件：[本地记录10笔交易，OKX记录11笔] → [发布CRITICAL告警"交易记录不一致"]

5. **数据保留合规规则**：审计日志保留天数必须可配置（默认365天），低于监管最低要求（90天）时必须拒绝启动
   - 验收条件：[配置audit_retention_days=30] → [系统拒绝启动，提示"审计日志保留天数低于合规要求"]

6. **禁止项**：禁止任何角色删除或修改已写入的审计日志
   - 验收条件：[尝试调用审计日志删除API] → [返回403 Forbidden]

### **5.7.2 交互流程**

```plantuml
@startuml
participant "合规审计员" as auditor
participant "前端" as frontend
participant "API Gateway" as gateway
participant "PersistenceStore" as persist

auditor -> frontend : 登录（观察者角色）
frontend -> gateway : POST /api/v1/auth/login
gateway -> gateway : RBAC校验
gateway --> frontend : JWT token（role=observer）

auditor -> frontend : 查看审计日志
frontend -> gateway : GET /api/v1/audit/logs (Bearer token)
gateway -> gateway : 权限校验（observer可查看）
gateway -> persist : 查询审计日志
persist --> gateway : 审计记录
gateway --> frontend : 审计日志列表
frontend -> auditor : 展示审计日志

auditor -> frontend : 导出审计日志
frontend -> gateway : GET /api/v1/audit/logs/export (Bearer token)
gateway -> persist : 查询并生成CSV
persist --> gateway : CSV数据
gateway --> frontend : CSV文件下载
frontend -> auditor : 下载CSV文件

@enduml
```

### **5.7.3 异常场景**

1. **权限不足操作**
   - 触发条件：观察者角色尝试执行交易操作
   - 系统行为：返回403，前端提示权限不足
   - 用户感知：前端显示"权限不足，请联系管理员"

2. **审计日志查询超时**
   - 触发条件：查询范围过大导致SQLite查询超时
   - 系统行为：限制单次查询最大时间范围为30天，提示缩小范围
   - 用户感知：前端显示"查询范围过大，请缩小至30天内"

3. **交易记录不一致**
   - 触发条件：每日校验发现本地与OKX记录不一致
   - 系统行为：发布CRITICAL告警，标记不一致的具体记录
   - 用户感知：前端显示"交易记录不一致，请核查"

## **5.8 性能与可靠性保障**

### **5.8.1 业务规则**

1. **内存监控规则**：系统必须持续监控自身内存占用，当内存占用超过1.5GB时发布WARNING告警，超过2GB时自动触发降级（停止L5 RL训练、降低数据采集频率）
   - 验收条件：[内存占用达到1.8GB] → [发布WARNING告警，停止L5 RL训练]

2. **长时间运行稳定性规则**：系统必须支持连续运行30天不重启，期间不得出现内存泄漏、文件句柄泄漏、连接池耗尽等问题
   - 验收条件：[系统连续运行30天] → [内存占用增长不超过20%，无未关闭的文件句柄或连接]

3. **L4进程健康心跳规则**：L4进程必须每30秒向Redis发布一次心跳（l4:heartbeat），Orchestrator连续3次未收到心跳必须重启L4
   - 验收条件：[L4进程90秒未发布心跳] → [Orchestrator自动重启L4进程]

4. **连接池管理规则**：OKX REST API连接池必须设置合理的最大连接数（默认10）和超时时间，连接泄漏时必须自动回收
   - 验收条件：[连接池中存在超过300秒未释放的连接] → [自动回收该连接]

5. **禁止项**：禁止系统在内存超过2GB时继续执行RL训练（训练是内存消耗大户）
   - 验收条件：[内存2.1GB时L5尝试启动训练] → [训练被拒绝，发布WARNING告警]

### **5.8.2 交互流程**

```plantuml
@startuml
participant "L4 Daemon" as l4
participant "Redis" as redis
participant "Orchestrator" as orch
participant "MemoryMonitor" as mem

l4 -> redis : 每30秒发布l4:heartbeat
redis -> orch : 心跳检查

alt 90秒无心跳
    orch -> orch : 重启L4进程
    orch -> redis : 发布system:alert WARNING
end

mem -> mem : 每60秒检查内存
alt 内存>1.5GB
    mem -> redis : 发布system:alert WARNING
end
alt 内存>2GB
    mem -> orch : 触发降级
    orch -> orch : 停止L5 RL训练
end

@enduml
```

### **5.8.3 异常场景**

1. **内存持续增长**
   - 触发条件：内存占用连续1小时呈增长趋势
   - 系统行为：发布WARNING告警，记录内存快照供排查
   - 用户感知：前端显示"内存持续增长告警"

2. **L4频繁重启**
   - 触发条件：L4进程1小时内重启超过3次
   - 系统行为：发布CRITICAL告警，停止自动重启，进入安全模式
   - 用户感知：前端显示"L4执行引擎不稳定，系统进入安全模式"

## **5.9 部署与交付完善**

### **5.9.1 业务规则**

1. **一键部署脚本规则**：系统必须提供一键部署脚本（deploy.sh），自动完成：环境检查→Docker构建→配置初始化→服务启动→健康验证
   - 验收条件：[执行deploy.sh] → [自动完成全部部署步骤，最终输出"系统就绪"或具体错误]

2. **环境变量统一管理规则**：所有配置必须通过环境变量或settings.yaml管理，禁止在代码中硬编码任何环境相关配置（主机地址、端口、路径等）
   - 验收条件：[代码审查] → [无硬编码的localhost、端口、路径等]

3. **版本升级规则**：系统必须支持从当前版本到下一版本的平滑升级，升级过程中正在执行的订单不受影响，升级失败时必须能回滚到前一版本
   - 验收条件：[执行升级脚本] → [新版本启动成功，历史数据保留，正在执行的订单不受影响]

4. **Windows本地开发环境规则**：必须提供Windows本地开发环境的配置指南和启动脚本，确保开发者无需Docker即可在Windows上运行和调试
   - 验收条件：[Windows开发者按指南操作] → [本地启动成功，前端可访问，API可调用]

5. **前端构建产物集成规则**：Docker部署时前端构建产物必须集成到nginx容器，无需单独部署前端
   - 验收条件：[docker-compose up] → [前端通过3000端口可访问，API通过8000端口可访问]

6. **禁止项**：禁止部署脚本使用默认的admin密码（必须强制用户设置）
   - 验收条件：[部署时未设置AVV_ADMIN_PASSWORD] → [脚本拒绝继续，提示设置密码]

### **5.9.2 交互流程**

```plantuml
@startuml
participant "系统管理员" as admin
participant "deploy.sh" as deploy
participant "Docker" as docker
participant "Health Check" as health

admin -> deploy : 执行部署脚本
deploy -> deploy : 环境检查（Docker/Redis/磁盘）
deploy -> docker : docker-compose build
docker -> docker : 构建镜像
deploy -> docker : docker-compose up -d
docker -> docker : 启动4个容器
deploy -> health : 等待健康检查通过
health -> health : Redis→API Key→REST→WS→层状态
health --> deploy : 健康检查结果

alt 全部通过
    deploy -> admin : "系统就绪，访问 http://localhost:3000"
else 部分失败
    deploy -> admin : "部署失败：[具体错误]，执行回滚"
    deploy -> docker : docker-compose down
end

@enduml
```

### **5.9.3 异常场景**

1. **Docker构建失败**
   - 触发条件：依赖安装失败或构建超时
   - 系统行为：输出具体错误日志，提供重试命令
   - 用户感知：终端显示"构建失败：[错误]，执行 docker-compose build --no-cache 重试"

2. **Redis启动失败**
   - 触发条件：Redis容器无法启动（端口冲突等）
   - 系统行为：检测到Redis健康检查失败，输出排查建议
   - 用户感知：终端显示"Redis启动失败，检查6379端口是否被占用"

3. **升级回滚**
   - 触发条件：新版本启动后健康检查失败
   - 系统行为：自动回滚到前一版本镜像，恢复数据卷
   - 用户感知：终端显示"升级失败，已回滚至vX.Y.Z"

## **5.10 文档与支持**

### **5.10.1 业务规则**

1. **用户手册规则**：系统必须提供完整的用户手册，覆盖：系统概述、快速开始（5分钟上手）、API Key配置、交易操作、风控参数配置、告警处理、常见问题
   - 验收条件：[新用户阅读手册后] → [能在30分钟内完成系统配置并启动]

2. **API文档增强规则**：FastAPI自动生成的API文档必须补充业务语义说明，包括每个端点的业务含义、参数的业务约束、返回值的业务解读
   - 验收条件：[查看/api/v1/kill-switch文档] → [包含业务说明"紧急停止所有交易操作，取消所有挂单"]

3. **故障排查指南规则**：系统必须提供故障排查指南，按症状→原因→解决方案的格式组织，覆盖：启动失败、数据断线、交易异常、告警处理
   - 验收条件：[用户遇到"API认证失败"] → [在指南中找到对应条目和解决方案]

4. **FAQ规则**：系统必须提供常见问题FAQ，至少覆盖：如何切换Demo/实盘模式、如何修改风控参数、如何查看审计日志、如何升级系统
   - 验收条件：[用户搜索"如何切换Demo模式"] → [FAQ中找到对应答案]

5. **禁止项**：禁止文档中包含过时信息（文档必须与当前版本同步更新）
   - 验收条件：[文档描述的API端点] → [与实际API端点一致]

### **5.10.2 交互流程**

```plantuml
@startuml
participant "用户" as user
participant "用户手册" as manual
participant "系统" as system

user -> manual : 查阅快速开始
manual -> user : 5步配置指南
user -> system : 按指南配置API Key
system -> user : 验证成功

user -> manual : 查阅故障排查
manual -> user : 症状→原因→方案
user -> system : 按方案修复问题
system -> user : 问题解决

@enduml
```

### **5.10.3 异常场景**

1. **文档与系统不一致**
   - 触发条件：文档描述的操作步骤与实际系统不一致
   - 系统行为：用户反馈后必须在24小时内更新文档
   - 用户感知：文档页面标注"最后更新日期"

## **5.11 商业化准备**

### **5.11.1 业务规则**

1. **多账户隔离规则**：系统必须支持多账户运行，不同账户的API Key、持仓、交易记录、风控参数必须完全隔离
   - 验收条件：[账户A和账户B同时运行] → [A无法看到B的持仓和交易记录]

2. **数据隐私规则**：用户的API Key、交易记录、持仓数据必须加密存储，系统管理员未经授权不得查看用户的交易数据明文
   - 验收条件：[管理员查看数据库] → [交易数据为加密存储，无法直接读取明文]

3. **操作审计规则**：所有用户操作必须记录操作者身份（用户名/角色），支持事后追溯
   - 验收条件：[用户A执行Kill Switch] → [审计日志记录操作者为用户A]

4. **禁止项**：禁止将用户的交易数据发送到任何第三方服务
   - 验收条件：[网络流量分析] → [无向第三方发送交易数据的请求]

### **5.11.2 交互流程**

```plantuml
@startuml
participant "用户A" as userA
participant "用户B" as userB
participant "API Gateway" as gateway

userA -> gateway : 登录（账户A）
gateway --> userA : JWT token (account=A)
userA -> gateway : GET /api/v1/positions (account=A)
gateway --> userA : 账户A的持仓

userB -> gateway : 登录（账户B）
gateway --> userB : JWT token (account=B)
userB -> gateway : GET /api/v1/positions (account=B)
gateway --> userB : 账户B的持仓

userA -> gateway : GET /api/v1/positions (尝试带account=B)
gateway --> userA : 403 Forbidden

@enduml
```

### **5.11.3 异常场景**

1. **账户隔离泄漏**
   - 触发条件：API返回了非当前账户的数据
   - 系统行为：立即修复，发布安全告警
   - 用户感知：前端显示"数据访问异常，已上报"

# **6. 数据约束**

## **6.1 Onboarding配置**

1. **api_key**：OKX API Key，必须为非空字符串，长度1-64字符
2. **secret**：OKX Secret Key，必须为非空字符串，长度1-64字符
3. **passphrase**：OKX Passphrase，必须为非空字符串，长度1-64字符
4. **sandbox_mode**：是否使用Demo Trading模式，首次配置时默认True，用户必须主动切换为False才能进入实盘

## **6.2 告警通知**

1. **alert_level**：告警级别，必须为CRITICAL/WARNING/INFO之一
2. **alert_source**：告警来源模块，必须为data_ingestion/hmm_engine/strategy_engine/execution_engine/rl_engine/infrastructure之一
3. **alert_message**：告警消息，必须为非空字符串，面向用户的自然语言描述
4. **alert_suggestion**：建议操作，必须为非空字符串，描述用户应采取的行动
5. **alert_timestamp**：告警时间戳，必须为ISO 8601格式

## **6.3 审计日志查询**

1. **start_time**：查询起始时间，必须为ISO 8601格式
2. **end_time**：查询结束时间，必须为ISO 8601格式，不得早于start_time
3. **operation_type**：操作类型筛选，可选值为order_submit/order_cancel/kill_switch/param_change/risk_trigger/mmp_reset/roll_execution
4. **max_query_range_days**：单次查询最大时间范围，默认30天，取值范围[1, 90]

## **6.4 RBAC角色**

1. **admin**：管理员，拥有全部API端点访问权限，可管理用户、配置系统、执行交易
2. **trader**：交易员，可查看行情、执行交易、查看持仓、触发Kill Switch，不可管理用户和修改系统配置
3. **observer**：观察者，仅可查看行情、持仓、审计日志、告警，不可执行任何交易操作

## **6.5 数据回填**

1. **backfill_max_days**：单次回填最大天数，默认7天，取值范围[1, 30]
2. **backfill_priority**：回填请求优先级，必须低于实时数据请求
3. **backfill_dedup_strategy**：回填数据去重策略，与实时数据重叠时保留实时数据

## **6.6 交易安全**

1. **flash_crash_threshold_pct**：闪崩检测阈值，默认5%，取值范围[2, 20]，1分钟内价格下跌超过此值触发保护
2. **flash_crash_min_duration_seconds**：闪崩保护最短持续时间，默认300秒，取值范围[60, 3600]
3. **liquidity_spread_multiplier**：流动性枯竭检测倍数，默认3.0，取值范围[1.5, 10.0]，价差超过正常值此倍数触发保护
4. **consecutive_loss_days_threshold**：连续亏损熔断天数，默认3天，取值范围[1, 10]
5. **position_reduction_on_loss**：亏损熔断时仓位缩减比例，默认0.5，取值范围[0.2, 0.8]
6. **max_single_order_ratio**：单笔订单限额比例，默认0.05，取值范围[0.01, 0.20]

## **6.7 系统监控**

1. **memory_warning_threshold_gb**：内存WARNING阈值，默认1.5GB
2. **memory_critical_threshold_gb**：内存CRITICAL阈值，默认2.0GB
3. **l4_heartbeat_interval_seconds**：L4心跳间隔，默认30秒
4. **l4_heartbeat_timeout_count**：L4心跳超时次数，默认3次（即90秒无心跳触发重启）
5. **l4_max_restart_per_hour**：L4每小时最大重启次数，默认3次，超过则停止自动重启

---

# **附录：需求差距清单（按优先级）**

## P0 阻塞交付（没有这些功能，产品无法交付）

| 需求ID | 需求描述 | 当前状态 | 差距分析 |
|--------|---------|---------|---------|
| GAP-P0-01 | 前端JWT认证集成：所有API请求必须携带Bearer token，未登录跳转登录页 | 部分实现 | API Gateway已实现JWT认证，但前端api/client.ts的request函数未携带Authorization header，无登录页面 |
| GAP-P0-02 | 前端登录页面：独立登录页面，用户名密码登录，token存储到内存 | 未实现 | 前端无登录页面，App.tsx直接展示Dashboard，无认证流程 |
| GAP-P0-03 | 前端API Key输入功能：SystemSettings页面的"Add Exchange Key"按钮必须可操作，支持输入和验证API Key | 部分实现 | UI有Exchange API Keys区域但"Add Exchange Key"按钮无onClick实现，无法实际输入和验证 |
| GAP-P0-04 | PositionTracker真实Greeks数据：从OKX API获取delta/gamma/vega/dte，禁止使用硬编码默认值 | 未实现 | PositionTracker.on_fill传入的PositionData使用硬编码默认值（delta=0, gamma=0, vega=0, dte=30），导致风控判断基于虚假数据 |
| GAP-P0-05 | 前端持仓数据展示：/api/v1/positions必须返回真实持仓数据 | 未实现 | API Gateway的get_positions返回空数组`[]`，未从OKX API或Redis获取真实持仓 |
| GAP-P0-06 | L4看门狗自动重启：L4进程崩溃后Orchestrator必须自动重启 | 未实现 | _stop_l4_daemon仅终止进程，无自动重启逻辑；Orchestrator.run()启动L4后不监控进程状态 |
| GAP-P0-07 | 前端错误提示友好化：后端错误必须转换为用户可理解的中文提示 | 未实现 | 前端api/client.ts的request函数直接throw Error(`API ${res.status}: ${res.statusText}`)，展示技术错误信息 |
| GAP-P0-08 | 部署脚本强制设置admin密码：禁止使用默认密码部署 | 未实现 | docker-compose.yml中AVV_ADMIN_PASSWORD默认值为"admin"，deploy.sh未强制用户设置 |

## P1 关键缺失（严重影响用户体验或安全性）

| 需求ID | 需求描述 | 当前状态 | 差距分析 |
|--------|---------|---------|---------|
| GAP-P1-01 | 首次启动Onboarding引导：未配置API Key时引导用户进入配置流程 | 未实现 | 前端无Onboarding页面，首次启动直接进入Dashboard但数据为空 |
| GAP-P1-02 | 前端告警中心页面：实时展示系统告警，按级别筛选，CRITICAL弹窗 | 未实现 | 前端Activity Log仅展示日志流，无告警分类、无CRITICAL弹窗、无可操作建议 |
| GAP-P1-03 | 前端审计日志查看页面：支持按时间/操作类型筛选 | 未实现 | 前端无审计日志页面，API Gateway无审计日志查询端点 |
| GAP-P1-04 | 闪崩保护机制：1分钟内价格下跌超5%自动暂停新开仓 | 未实现 | 无FlashCrashDetector组件，ExecutionEngineV2无闪崩保护逻辑 |
| GAP-P1-05 | 流动性枯竭保护：OrderBook价差异常时Pegged SOR暂停挂单 | 未实现 | PeggedSOR无价差异常检测，可能在流动性枯竭时以不利价格成交 |
| GAP-P1-06 | 历史数据回填：数据源断线恢复后自动填补数据缺口 | 未实现 | DataIngestor仅fetch当前数据，无缺口检测和回填逻辑 |
| GAP-P1-07 | 数据质量校验：入库前校验价格非负、时间戳递增、无异常跳变 | 未实现 | DataIngestor有data_quality枚举但无具体校验逻辑，数据直接入库 |
| GAP-P1-08 | RBAC权限管理：支持admin/trader/observer三种角色 | 部分实现 | AuthService仅支持单用户认证，无角色概念，所有认证用户权限相同 |
| GAP-P1-09 | 交易记录一致性校验：每日自动校验本地与OKX记录一致性 | 未实现 | 无定期校验机制，本地记录与OKX可能不一致 |
| GAP-P1-10 | 连续亏损熔断：连续N天亏损时自动降仓 | 未实现 | 无连续亏损检测逻辑，RL优化器有8%回撤惩罚但无日常亏损熔断 |
| GAP-P1-11 | 单笔订单限额：单笔订单金额不得超过账户权益5% | 未实现 | MarginPreChecker仅检查保证金率，无单笔订单金额限制 |
| GAP-P1-12 | L4心跳机制：L4每30秒发布心跳，超时自动重启 | 未实现 | L4 daemon无心跳发布逻辑，Orchestrator无心跳监控 |
| GAP-P1-13 | 内存监控与降级：内存超1.5GB告警，超2GB自动降级 | 未实现 | 无内存监控组件，Docker限制2GB但无应用层降级策略 |
| GAP-P1-14 | API Gateway审计日志查询端点：GET /api/v1/audit/logs | 未实现 | API Gateway无审计日志查询端点，审计日志仅写入JSONL文件 |
| GAP-P1-15 | 前端系统启动状态可视化：5步自检过程实时展示 | 未实现 | 前端无启动进度展示，用户无法知道系统启动到哪一步 |

## P2 重要改进（提升产品竞争力）

| 需求ID | 需求描述 | 当前状态 | 差距分析 |
|--------|---------|---------|---------|
| GAP-P2-01 | 策略衰退检测：30天滚动Sharpe低于启动时50%发布告警 | 未实现 | 无策略绩效持续监控，RLOptimizer有优化但无衰退检测 |
| GAP-P2-02 | 实盘与回测差异报告：每日生成差异对比 | 未实现 | BacktestEngine可运行回测但无与实盘的自动对比 |
| GAP-P2-03 | HMM模型漂移检测：regime概率分布偏差超2σ发布告警 | 未实现 | HMMEngine有推理但无漂移检测 |
| GAP-P2-04 | 回测过拟合风险指标：样本内/样本外Sharpe比值 | 未实现 | BacktestEngine无过拟合风险指标 |
| GAP-P2-05 | 前端系统拓扑可视化：5层架构运行状态拓扑图 | 未实现 | 前端HUD Dashboard展示指标数值但无架构拓扑图 |
| GAP-P2-06 | 前端关键业务指标仪表盘：组合Delta/保证金率/OBI/Doom/Sharpe/PnL | 部分实现 | HUD Dashboard有部分指标展示但不完整，缺少Sharpe和PnL趋势图 |
| GAP-P2-07 | 前端日志搜索功能：按关键词/模块/时间搜索 | 未实现 | Activity Log仅展示日志流，无搜索功能 |
| GAP-P2-08 | 审计日志导出为CSV | 未实现 | 无导出功能 |
| GAP-P2-09 | 告警可操作性：每条告警附带建议操作按钮 | 未实现 | 告警仅展示文本，无可操作按钮 |
| GAP-P2-10 | 数据缺口检测：5分钟无新数据入库发布告警 | 未实现 | 无定期数据连续性检查 |
| GAP-P2-11 | 一键部署脚本deploy.sh完善：环境检查→构建→启动→健康验证 | 部分实现 | scripts/deploy.sh存在但功能不完整，缺少环境检查和健康验证 |
| GAP-P2-12 | Windows本地开发环境指南 | 未实现 | 无Windows本地开发配置文档 |
| GAP-P2-13 | API文档业务语义增强 | 未实现 | FastAPI自动文档缺少业务语义说明 |
| GAP-P2-14 | 用户手册 | 未实现 | 无用户手册 |
| GAP-P2-15 | 故障排查指南 | 未实现 | 无故障排查指南 |
| GAP-P2-16 | FAQ | 未实现 | 无FAQ |

## P3 优化项（锦上添花）

| 需求ID | 需求描述 | 当前状态 | 差距分析 |
|--------|---------|---------|---------|
| GAP-P3-01 | 多账户隔离：不同账户API Key/持仓/交易记录完全隔离 | 未实现 | 系统为单账户设计，无多账户概念 |
| GAP-P3-02 | 数据隐私加密：交易数据加密存储，管理员不可直接查看 | 部分实现 | API Key已加密存储，但交易记录和持仓数据为明文SQLite |
| GAP-P3-03 | 版本升级平滑迁移：升级脚本+回滚机制 | 未实现 | 无升级脚本，无回滚机制 |
| GAP-P3-04 | 前端暗色/亮色主题切换 | 未实现 | 前端仅支持暗色主题 |
| GAP-P3-05 | 前端响应式布局优化：支持平板和手机 | 部分实现 | 前端有部分响应式但未针对平板/手机优化 |
| GAP-P3-06 | API限流可视化：前端展示当前API限流状态 | 未实现 | 无前端限流状态展示 |
| GAP-P3-07 | 交易策略参数可视化调优：前端拖拽调整策略参数 | 未实现 | 前端System Settings仅文本输入，无可视化参数调优 |
| GAP-P3-08 | 邮件/钉钉告警通知：告警推送到外部渠道 | 未实现 | 告警仅通过Redis和前端展示，无外部推送 |