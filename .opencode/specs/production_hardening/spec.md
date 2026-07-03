# **1. 组件定位**

## **1.1 核心职责**

本组件负责将AVV量化期权交易系统从"可运行原型"升级为"填入API Key即可生产运行"的完整系统，实现OKX真实API集成、下单逻辑生产化、端到端链路打通、风控执行完整化、数据持久化验证、监控告警、回测验证与E2E测试。

## **1.2 核心输入**

1. **OKX API凭证**：用户通过前端或配置文件输入的API Key、Secret Key、Passphrase三元组
2. **OKX实时市场数据**：通过REST API和WebSocket推送的期权链、OrderBook、DVOL、Ticker、资金费率等
3. **OKX账户数据**：通过私有频道推送的余额变动、持仓变更、订单状态更新
4. **HMM状态估计**：L2层输出的regime概率矩阵和当前regime判定
5. **L3策略意图**：IntentGenerator输出的交易方向、置信度、策略类型
6. **RL参数热更新**：L5层PPO优化后的参数更新事件
7. **系统配置**：settings.yaml中的运行参数、rl_params.json中的RL参数
8. **Kill Switch信号**：用户通过前端或API触发的紧急停止指令

## **1.3 核心输出**

1. **真实交易订单**：通过OKX v5 Trade API提交的限价单、市价单、算法单
2. **订单生命周期事件**：订单提交、部分成交、全部成交、修改、取消的状态变更通知
3. **风控执行结果**：Doom Hedge Put购买结果、ThetaGammaCut Roll操作结果、MMP冻结/重置结果
4. **系统健康状态**：各层运行状态、Redis连通性、交易所API可用性
5. **监控指标**：Prometheus格式的订单延迟、成交滑点、OBI指标、风控触发计数
6. **持久化数据**：SQLite中的HMM结果、策略记录、订单记录；Parquet中的历史时序数据
7. **审计日志**：关键操作（下单、撤单、风控触发、参数变更）的不可篡改记录

## **1.4 职责边界**

1. **不负责**：HMM模型训练算法的改进（仅负责训练流水线的工程化）
2. **不负责**：PPO算法本身的改进（仅负责在线训练的工程集成）
3. **不负责**：前端UI的新功能开发（仅负责WS断线重连的端到端配合）
4. **不负责**：新的交易策略研发（仅负责现有策略的执行路径打通）
5. **不负责**：OKX API协议层面的变更适配（假设OKX v5 API协议稳定）
6. **不负责**：跨交易所适配（仅针对OKX）

# **2. 领域术语**

**OKX v5 API**
: OKX交易所提供的第五代REST和WebSocket API，使用HMAC SHA256签名认证，所有请求需携带API Key、签名和时间戳。

**MMP（Market Maker Protection）**
: OKX提供的做市商保护机制，当短时间内撤单率超过阈值时自动冻结交易，需手动或自动重置后才能继续交易。

**DVOL**
: OKX发布的BTC波动率指数，类似于传统市场的VIX，通过BTC期权价格反推得出。

**Pegged SOR**
: 挂单智能路由策略，将限价单挂在最优买卖价附近，通过逐步逼近的方式提高成交概率，避免一次性市价单的滑点损失。

**OBI（Order Book Imbalance）**
: 订单簿不平衡指标，通过计算买方与卖方挂单量的比值判断市场短期方向性压力，用于决定执行模式（Sniper/Maker）。

**Doom Hedge**
: 尾部风险对冲策略，从做市利润中按比例提取资金购买深度虚值Put期权（delta < 0.02, DTE > 180），作为黑天鹅事件的保险。

**ThetaGammaCut**
: 时间价值衰减与Gamma风险切割守护进程，监控持仓的Theta衰减和Gamma暴露，在达到阈值时自动执行Roll操作（平仓近月、开仓远月）。

**Sniper Mode**
: 当OBI指标超过阈值（如 < -0.8）时触发的激进执行模式，直接使用市价单快速成交。

**DryRun Exchange**
: 内存模拟交易所，用于测试和验证执行逻辑，不发送真实订单到交易所。

**Kill Switch**
: 紧急停止开关，触发后立即取消所有挂单、停止所有策略循环、将系统切换为安全模式。

**8%回撤死亡惩罚**
: 当组合回撤达到8%时，RL优化器给予-100的惩罚值，强制参数向保守方向调整。

**15%保证金截断**
: 当保证金使用率超过15%时，系统强制平仓至安全水位。

# **3. 角色与边界**

## **3.1 核心角色**

- **交易员**：通过前端配置API凭证、监控持仓与风控状态、手动触发Kill Switch或策略切换
- **系统管理员**：部署Redis、配置环境变量、管理Docker容器、查看监控告警

## **3.2 外部系统**

- **OKX REST API**：提供行情查询、账户查询、订单提交/修改/取消、MMP配置等HTTP接口
- **OKX WebSocket API**：提供实时行情推送（books5、trades、opt-summary）和私有频道推送（account、positions、orders）
- **Redis**：作为Pub/Sub消息总线，连接各层模块的数据路由与解耦
- **SQLite**：本地持久化存储HMM结果、策略记录、订单记录
- **Parquet**：历史时序数据的列式存储，用于回测和训练数据归档

## **3.3 交互上下文**

```plantuml
@startuml
left to right direction

actor "交易员" as trader
actor "系统管理员" as admin

rectangle "AVV 3.0 生产硬化" as avv {
    usecase "API Gateway\n(FastAPI BFF)" as gateway
    usecase "AVV2Orchestrator\n(5层编排)" as orchestrator
    usecase "OKXAdapter\n(REST + WS)" as okx_adapter
    usecase "ExecutionEngineV2\n(L4执行)" as exec_engine
}

cloud "OKX v5 API" as okx {
    usecase "REST API" as okx_rest
    usecase "WebSocket API" as okx_ws
}

database "Redis" as redis
database "SQLite/Parquet" as db

trader --> gateway : 配置API Key / 监控 / Kill Switch
admin --> gateway : 部署 / 告警
gateway --> redis : WS转发 / 配置热加载
orchestrator --> redis : Pub/Sub消息路由
orchestrator --> db : 持久化
exec_engine --> okx_adapter : 下单 / 查询 / 撤单
okx_adapter --> okx_rest : 签名请求
okx_adapter --> okx_ws : 订阅推送
okx_rest --> okx_adapter : 行情 / 账户 / 订单结果
okx_ws --> okx_adapter : 实时推送
exec_engine --> redis : 执行状态发布

@enduml
```

# **4. DFX约束**

## **4.1 性能**

1. OKX REST API单端点请求必须遵守20 requests/2s的限流约束，系统级限流器必须确保不超限
2. OKX WebSocket订阅命令必须遵守4 commands/second的限流约束
3. 订单提交到OKX响应的端到端延迟应当不超过500ms（不含网络传输时间）
4. API Gateway的HTTP请求响应时间应当不超过200ms（不含下游依赖等待）
5. Redis Pub/Sub消息从发布到订阅方接收的延迟应当不超过10ms
6. 单实例内存占用上限为2GB，超过时必须触发降级策略

## **4.2 可靠性**

1. 系统可用性目标为99.5%（月度），允许计划内停机
2. OKX WebSocket断线后必须在30秒内完成重连（含指数退避重试）
3. 订单缓存（_OrderCache）在进程崩溃后必须能恢复未派发的订单
4. Redis不可用时系统必须自动降级到内存模式，并在Redis恢复后自动重连
5. OKX API调用失败时必须按重试策略（1s, 2s, 4s指数退避）重试最多3次
6. 数据持久化写入必须使用原子操作（WAL模式 + tempfile + os.replace）

## **4.3 安全性**

1. API密钥必须通过EncryptedFileStore加密存储，禁止明文存储到磁盘
2. API Gateway所有非公开端点必须通过JWT认证
3. API密钥在内存中解密后的生命周期必须最小化，使用后立即清除引用
4. 关键操作（下单、撤单、Kill Switch、参数变更）必须写入审计日志
5. API Gateway必须实施IP级限流（120 req/min/IP）
6. Docker部署时Redis端口必须绑定127.0.0.1，禁止外部访问

## **4.4 可维护性**

1. 所有模块必须通过HealthCheck注册健康状态，支持/api/v1/health查询
2. 关键指标必须通过MetricsRegistry暴露Prometheus格式指标，包括：订单延迟、成交滑点、OBI值、风控触发计数、API调用成功率
3. 所有日志必须使用structlog结构化输出，包含module、action、error等标准字段
4. 配置变更必须通过Redis Pub/Sub的system:reload频道通知所有订阅方
5. 审计日志必须按天轮转，超过audit_retention_days（默认90天）自动压缩归档

## **4.5 兼容性**

1. OKX API调用必须同时支持生产环境和Demo Trading（sandbox）模式
2. 系统必须支持Windows（i5-14600KF + RTX 5060 Ti）和Linux（Docker）两种运行环境
3. 配置文件格式（settings.yaml、rl_params.json）变更必须向后兼容，缺失字段使用默认值
4. 存量SQLite数据必须能被新版本读取，schema_version字段用于版本管理

# **5. 核心能力**

## **5.1 OKX真实API集成**

### **5.1.1 业务规则**

1. **REST签名规则**：所有私有REST请求必须使用HMAC SHA256签名，签名字符串格式为`timestamp + method + requestPath + body`，签名结果Base64编码后放入`OK-ACCESS-SIGN`头部
   - 验收条件：[发送私有REST请求] → [OKX返回成功响应，非401/403错误]

2. **WebSocket认证规则**：私有频道订阅前必须通过login操作认证，签名格式为`timestamp + "GET" + "/users/self/verify"`
   - 验收条件：[连接私有WebSocket并发送login] → [收到event=login, code=0响应]

3. **限流规则**：REST API每端点20 requests/2s，WebSocket 4 commands/second；系统必须内置限流器，超出时排队等待而非直接发送
   - 验收条件：[1秒内发送25个REST请求] → [限流器延迟第21个请求至2s窗口内]

4. **错误码处理规则**：OKX返回错误时必须根据错误码分类处理：5xxxx系统错误重试、3xxxx请求错误记录日志不重试、1xxxx业务错误触发风控检查
   - 验收条件：[OKX返回51001系统错误] → [自动按退避策略重试最多3次]

5. **Demo Trading规则**：当sandbox_mode=True时，所有REST和WebSocket请求必须指向OKX Demo Trading端点
   - 验收条件：[sandbox_mode=True启动系统] → [REST请求发送至https://www.okx.com，WebSocket连接至wspap.okx.com]

6. **禁止项**：禁止在日志中输出API Key明文或签名原文
   - 验收条件：[系统运行产生日志] → [grep日志文件无API Key明文]

### **5.1.2 交互流程**

```plantuml
@startuml
participant "交易员" as trader
participant "OKXAdapter" as adapter
participant "OKX REST API" as okx_rest
participant "OKX WS API" as okx_ws

trader -> adapter : 输入API凭证
adapter -> adapter : EncryptedFileStore加密存储
adapter -> okx_rest : 首次REST请求（自动签名）
okx_rest --> adapter : 响应数据
adapter -> okx_ws : 连接WebSocket
adapter -> okx_ws : login认证
okx_ws --> adapter : 认证成功
adapter -> okx_ws : subscribe channels
okx_ws --> adapter : 实时推送数据

@enduml
```

### **5.1.3 异常场景**

1. **API密钥无效**
   - 触发条件：OKX返回401 Unauthorized或WebSocket login返回code!=0
   - 系统行为：标记exchange_api状态为"auth_failed"，停止所有交易操作，通过Redis发布system:alert事件
   - 用户感知：前端显示"API认证失败，请检查密钥配置"错误提示

2. **限流触发**
   - 触发条件：OKX返回429 Too Many Requests或rate_limit错误码
   - 系统行为：暂停当前请求队列，等待Retry-After头部指定时间后重试
   - 用户感知：前端显示"API限流，系统自动等待重试"

3. **WebSocket断线**
   - 触发条件：网络中断或OKX服务端断开连接
   - 系统行为：按指数退避策略重连（1s, 2s, 4s...最多30s间隔，最多10次），重连成功后重新订阅所有频道
   - 用户感知：前端显示"数据源断线，正在重连（第N次）"

4. **OKX服务不可用**
   - 触发条件：连续3次REST请求超时或WebSocket重连10次失败
   - 系统行为：标记exchange_api状态为"unavailable"，切换至安全模式（取消所有挂单、停止新开仓）
   - 用户感知：前端显示"交易所连接不可用，系统已切换安全模式"

## **5.2 下单逻辑生产化**

### **5.2.1 业务规则**

1. **订单提交规则**：所有订单必须包含instId（合约ID）、tdMode（交易模式，期权为cross）、side、ordType、sz（数量，期权合约为张数），限价单还需px
   - 验收条件：[提交BTC-USD期权限价买单] → [OKX返回ordId，订单状态为live]

2. **订单修改规则**：只能修改live状态的限价单的价格（newPx）或数量（newSz），不能修改side或ordType
   - 验收条件：[修改live订单的价格] → [OKX返回修改成功，订单新价格生效]

3. **订单取消规则**：支持单个取消（cancel_order）和批量取消（cancel_all_orders），批量取消必须指定instType或uly范围
   - 验收条件：[取消指定underlying的所有挂单] → [所有该underlying的live订单变为canceled]

4. **订单状态同步规则**：通过WebSocket orders频道实时接收订单状态变更，本地状态必须与OKX服务端保持最终一致
   - 验收条件：[OKX成交一笔订单] → [WebSocket推送order_fill事件，本地状态更新为filled]

5. **MMP保护规则**：做市模式下必须配置MMP参数（timeInterval、frozenInterval、qtyLimit、deltaLimit），MMP冻结后必须自动调用reset_mmp恢复
   - 验收条件：[MMP触发冻结] → [系统自动调用reset_mmp，日志记录冻结事件]

6. **保证金检查规则**：下单前必须检查当前保证金率，若下单后保证金率将超过max_margin_ratio（默认15%），则禁止下单
   - 验收条件：[保证金率14%时尝试下单将使保证金率升至16%] → [订单被拒绝，返回"保证金超限"]

7. **禁止项**：禁止在MMP冻结状态下继续提交新订单
   - 验收条件：[MMP处于冻结状态] → [所有新订单提交被拦截]

### **5.2.2 交互流程**

```plantuml
@startuml
participant "L3 IntentGenerator" as l3
participant "ExecutionEngineV2" as exec
participant "OKXAdapter" as adapter
participant "OKX" as okx

l3 -> exec : 交易意图（symbol, side, quantity）
exec -> exec : OBI判断执行模式
exec -> adapter : get_orderbook(symbol)
adapter -> okx : fetch_order_book
okx --> adapter : OrderBook数据
adapter --> exec : OrderBookData

alt Sniper Mode (OBI < -0.8)
    exec -> adapter : submit_market_order
    adapter -> okx : POST /api/v5/trade/order (market)
    okx --> adapter : ordId + status
else Pegged SOR Mode
    exec -> exec : 计算peg价格
    exec -> adapter : submit_limit_order
    adapter -> okx : POST /api/v5/trade/order (limit)
    okx --> adapter : ordId + status
    loop 等待成交或超时
        exec -> adapter : get_order_detail
        adapter -> okx : GET /api/v5/trade/order
        okx --> adapter : 订单状态
    end
end

exec -> exec : PositionTracker更新持仓
exec -> exec : 发布执行状态到Redis

@enduml
```

### **5.2.3 异常场景**

1. **订单被OKX拒绝**
   - 触发条件：OKX返回错误码（如51001余额不足、51002持仓超限）
   - 系统行为：记录订单到_OrderCache，标记retry_count，发布system:alert事件
   - 用户感知：前端显示"订单被拒绝：[OKX错误消息]"

2. **部分成交超时**
   - 触发条件：限价单在max_wait_seconds（默认300s）内未完全成交
   - 系统行为：取消剩余未成交部分，记录已成交数量
   - 用户感知：前端显示"订单部分成交，已取消剩余挂单"

3. **修改订单失败**
   - 触发条件：订单已被成交或取消，无法修改
   - 系统行为：记录日志，不重试修改操作，重新获取订单状态
   - 用户感知：前端显示"订单修改失败，订单状态已变更"

4. **取消订单失败**
   - 触发条件：网络异常或订单已被成交
   - 系统行为：重试取消操作最多3次，若仍失败则发布system:alert
   - 用户感知：前端显示"撤单操作异常，请手动确认"

## **5.3 端到端集成（API Key到系统运行）**

### **5.3.1 业务规则**

1. **API Key输入规则**：用户通过前端或环境变量输入API Key三元组（api_key、secret、passphrase），系统必须通过EncryptedFileStore加密存储，运行时通过CompositeSecretStore统一读取
   - 验收条件：[用户在前端输入API Key] → [密钥被加密存储到secrets/secrets.enc，内存中可解密使用]

2. **启动自检规则**：系统启动时必须按序执行：Redis连通性检查 → API Key解密验证 → OKX REST连通性验证（调用get_account_config） → OKX WS连通性验证（连接+认证） → 各层初始化
   - 验收条件：[启动系统] → [任一自检步骤失败时，系统输出明确错误信息并拒绝进入运行状态]

3. **Orchestrator与L4集成规则**：AVV2Orchestrator必须将OKXAdapter实例注入ExecutionEngineV2，L4进程通过Redis接收L3的交易意图，执行结果通过Redis回传
   - 验收条件：[L3发布strategy:intent] → [L4通过Redis订阅接收意图并执行下单]

4. **DryRun模式规则**：当sandbox_mode=True或dry_run=True时，ExecutionEngineV2必须使用DryRunExchange，所有订单在内存撮合，不发送到OKX
   - 验收条件：[DryRun模式下提交订单] → [订单在内存中撮合成交，OKX无实际请求]

5. **禁止项**：禁止在未完成API Key配置的情况下进入实盘交易模式
   - 验收条件：[未配置API Key时尝试启动实盘模式] → [系统拒绝启动，提示配置API Key]

### **5.3.2 交互流程**

```plantuml
@startuml
participant "交易员" as trader
participant "前端" as frontend
participant "API Gateway" as gateway
participant "Orchestrator" as orch
participant "OKXAdapter" as adapter
participant "OKX" as okx

trader -> frontend : 输入API Key三元组
frontend -> gateway : PUT /api/v1/config (exchange_api_keys)
gateway -> gateway : EncryptedFileStore加密存储
gateway --> frontend : 配置保存成功

trader -> frontend : 点击"启动系统"
frontend -> gateway : POST /api/v1/start
gateway -> orch : 启动信号

orch -> orch : Redis连通性检查
orch -> adapter : 解密API Key
adapter -> okx : get_account_config (验证连通性)
okx --> adapter : 账户配置
adapter -> okx : WebSocket connect + login
okx --> adapter : 认证成功

orch -> orch : 初始化L1-L5各层
orch -> orch : 健康检查通过
orch --> gateway : 系统就绪
gateway --> frontend : 系统运行中

@enduml
```

### **5.3.3 异常场景**

1. **API Key解密失败**
   - 触发条件：master.key文件损坏或被删除
   - 系统行为：提示用户重新输入API Key，生成新的master.key
   - 用户感知：前端显示"密钥解密失败，请重新配置API凭证"

2. **OKX连通性验证失败**
   - 触发条件：get_account_config请求超时或返回网络错误
   - 系统行为：标记exchange_api为unavailable，进入降级模式（仅数据采集，不下单）
   - 用户感知：前端显示"交易所连接失败，系统以降级模式运行"

3. **Redis不可用**
   - 触发条件：Redis ping失败
   - 系统行为：RedisStateBus自动降级到_InMemoryFallback，日志记录降级事件
   - 用户感知：前端显示"Redis不可用，系统以内存模式运行（重启后数据丢失）"

## **5.4 L4执行引擎完整化**

### **5.4.1 业务规则**

1. **ExecutionEngineV2与Orchestrator集成规则**：Orchestrator的L4守护进程必须实例化ExecutionEngineV2，注入OKXAdapter和RedisStateBus，替代当前的空循环占位
   - 验收条件：[Orchestrator启动L4] → [ExecutionEngineV2被正确初始化并开始监听Redis交易意图]

2. **交易意图接收规则**：ExecutionEngineV2必须订阅Redis的strategy:intent频道，收到意图后根据OBI判断执行模式，调用OKXAdapter执行下单
   - 验收条件：[L3发布strategy:intent到Redis] → [L4收到意图并执行下单，结果发布到execution:status]

3. **PositionTracker实时更新规则**：每次订单成交后必须调用PositionTracker.on_fill更新持仓，PositionTracker必须检查组合级Delta和Vega约束
   - 验收条件：[订单成交后] → [PositionTracker持仓更新，若Delta超过max_portfolio_delta则发布风控告警]

4. **ThetaGammaCut守护规则**：ThetaGammaCutDaemon必须定期检查持仓的Theta衰减和DTE，达到profit_take_threshold时自动Roll，达到force_roll_dte时强制Roll
   - 验收条件：[持仓DTE降至21天以下] → [自动执行Roll操作：平仓近月 + 开仓远月]

5. **订单缓存恢复规则**：系统启动时必须检查_OrderCache中的pending orders，自动重试派发
   - 验收条件：[系统崩溃重启后] → [自动恢复并重试未派发的缓存订单]

6. **禁止项**：禁止在组合Delta超过max_portfolio_delta（默认0.30）时开新仓
   - 验收条件：[组合Delta=0.35时尝试开新多仓] → [订单被风控拦截]

### **5.4.2 交互流程**

```plantuml
@startuml
participant "L3 IntentGenerator" as l3
participant "Redis" as redis
participant "ExecutionEngineV2" as exec
participant "OKXAdapter" as adapter
participant "PositionTracker" as pos
participant "ThetaGammaCut" as tgc

l3 -> redis : publish strategy:intent
redis -> exec : 订阅接收交易意图
exec -> exec : OBI判断执行模式
exec -> adapter : 执行下单
adapter --> exec : OrderResult
exec -> pos : on_fill更新持仓
exec -> redis : publish execution:status

tgc -> tgc : 定期检查持仓Theta/DTE
tgc -> adapter : Roll操作（平近月+开远月）
adapter --> tgc : Roll结果
tgc -> redis : publish execution:roll

@enduml
```

### **5.4.3 异常场景**

1. **Roll操作失败**
   - 触发条件：平仓近月成功但开仓远月失败
   - 系统行为：记录失败到_OrderCache，按roll_retry_interval_minutes重试，最多roll_max_retries次
   - 用户感知：前端显示"Roll操作部分失败，正在重试（第N次）"

2. **PositionTracker风控告警**
   - 触发条件：组合Delta或Vega超过阈值
   - 系统行为：发布system:risk_alert事件，禁止新开仓，触发Doom Hedge检查
   - 用户感知：前端显示"风控告警：组合Delta超限"

3. **L4进程崩溃**
   - 触发条件：L4守护进程异常退出
   - 系统行为：Orchestrator检测到进程退出，自动重启L4进程
   - 用户感知：前端显示"L4执行引擎已自动重启"

## **5.5 Doom Hedge完整执行**

### **5.5.1 业务规则**

1. **利润分配规则**：每次做市利润产生后，必须按allocation_rate_min（5%）到allocation_rate_max（10%）的随机比例提取资金，通过OKX transfer_between_accounts转入hedge子账户
   - 验收条件：[做市利润100 USDT产生] → [5-10 USDT转入hedge子账户]

2. **Doom Put选品规则**：必须从OKX期权链中选择满足以下条件的Put合约：option_type=put、|delta|<=put_delta_max（0.02）、DTE>=put_min_dte（180天）、ask>0、volume>=1
   - 验收条件：[执行Doom Put购买] → [选中的Put合约delta<=0.02且DTE>=180天]

3. **Doom Put购买规则**：使用pending_cash通过submit_limit_order购买选中的Put合约，价格为ask价
   - 验收条件：[pending_cash足够购买1张Put] → [提交限价买单，成交后held_puts增加一条记录]

4. **连续失败告警规则**：连续purchase_failure_days（默认7天）购买失败时，必须发布CRITICAL级别告警
   - 验收条件：[连续7天Doom Put购买失败] → [发布CRITICAL告警到system:alert频道]

5. **每日重试规则**：购买失败后，每天自动重试一次，直到成功或达到告警阈值
   - 验收条件：[昨日购买失败] → [今日自动重试购买]

6. **should_activate触发规则**：当HMM regime判定为panic且组合|net_delta| > max_portfolio_delta * 0.8时，Doom Hedge必须激活
   - 验收条件：[regime=panic, |net_delta|>0.24] → [Doom Hedge激活，立即尝试购买Put]

7. **禁止项**：禁止使用pending_cash购买不符合选品规则的Put合约
   - 验收条件：[尝试购买delta=0.05的Put] → [被选品规则过滤，不执行购买]

### **5.5.2 交互流程**

```plantuml
@startuml
participant "ExecutionEngineV2" as exec
participant "DoomHedgeManager" as doom
participant "OKXAdapter" as adapter
participant "OKX" as okx

exec -> doom : process_profit_allocation(profit_premium)
doom -> doom : 计算分配金额（5%-10%）
doom -> adapter : transfer_between_accounts
adapter -> okx : POST /api/v5/asset/transfer
okx --> adapter : 转账成功
doom -> adapter : get_option_chain("BTC-USD")
adapter -> okx : GET /api/v5/public/instruments (OPTION)
okx --> adapter : 期权链数据
doom -> doom : _find_doom_put（筛选delta<0.02, DTE>180）
doom -> adapter : submit_limit_order（买入Put）
adapter -> okx : POST /api/v5/trade/order
okx --> adapter : 订单结果
doom -> doom : 更新held_puts / pending_cash

@enduml
```

### **5.5.3 异常场景**

1. **转账失败**
   - 触发条件：OKX transfer接口返回错误
   - 系统行为：记录失败日志，不更新hedge_account_balance，下次利润分配时重试
   - 用户感知：前端显示"Doom Hedge转账失败，下次利润分配时重试"

2. **无合适Put合约**
   - 触发条件：期权链中无满足delta<0.02且DTE>180的Put
   - 系统行为：consecutive_purchase_failures+1，发布WARNING日志
   - 用户感知：前端显示"暂无合适的Doom Put合约，系统将持续监控"

3. **Put购买订单失败**
   - 触发条件：限价单被拒绝或超时未成交
   - 系统行为：consecutive_purchase_failures+1，次日重试
   - 用户感知：前端显示"Doom Put购买失败，次日自动重试"

## **5.6 数据持久化验证与修复**

### **5.6.1 业务规则**

1. **SQLite写入规则**：所有HMM结果、策略记录、订单记录必须写入SQLite，使用WAL模式确保并发安全，写入操作必须使用线程锁保护
   - 验收条件：[HMM推理完成] → [结果写入hmm_results表，包含schema_version字段]

2. **Parquet归档规则**：历史时序数据必须按天分区存储为Parquet文件，文件名格式为`{table_name}_{YYYYMMDD}.parquet`，重复写入时必须去重
   - 验收条件：[保存时序数据] → [生成Parquet文件，同日数据自动去重]

3. **数据保留规则**：超过data_retention_days（默认180天）的SQLite记录和Parquet文件必须自动清理
   - 验收条件：[运行cleanup_expired_data] → [180天前的记录被删除，Parquet文件被移除]

4. **审计日志规则**：关键操作必须写入JSONL格式的审计日志，按天轮转，超过audit_retention_days自动gzip压缩归档
   - 验收条件：[执行下单操作] → [审计日志记录操作详情，含时间戳、操作类型、参数]

5. **禁止项**：禁止在Parquet写入时使用bfill填充缺失值
   - 验收条件：[Parquet文件中存在NaN] → [保留NaN，不使用bfill填充]

### **5.6.2 交互流程**

```plantuml
@startuml
participant "各层模块" as module
participant "PersistenceStore" as persist
participant "SQLite" as sqlite
participant "Parquet" as parquet

module -> persist : save_hmm_result(data)
persist -> sqlite : INSERT INTO hmm_results
persist --> module : 保存成功

module -> persist : save_timeseries(table_name, df)
persist -> parquet : 写入/追加Parquet文件
persist -> persist : _cleanup_parquet（清理过期文件）
persist --> module : 保存成功

module -> persist : append_audit_log(record)
persist -> persist : 写入JSONL日志文件
persist -> persist : _archive_audit_logs（压缩归档）

@enduml
```

### **5.6.3 异常场景**

1. **SQLite写入失败**
   - 触发条件：磁盘空间不足或数据库文件损坏
   - 系统行为：记录ERROR日志，发布system:alert事件，不影响主流程运行
   - 用户感知：前端显示"数据持久化异常，请联系管理员"

2. **Parquet文件损坏**
   - 触发条件：读取Parquet文件时抛出异常
   - 系统行为：记录WARNING日志，跳过损坏文件，继续处理其他文件
   - 用户感知：前端显示"部分历史数据文件损坏"

## **5.7 配置热加载端到端**

### **5.7.1 业务规则**

1. **RL参数热加载规则**：通过API Gateway的POST /api/v1/config/rl接口修改RL参数时，必须同时更新rl_params.json文件并通过Redis的system:reload频道通知ParamHotLoader
   - 验收条件：[通过API修改hmm_smoothing_coefficient] → [rl_params.json文件更新 + Redis发布system:reload + ParamHotLoader在5秒内加载新参数]

2. **系统配置热加载规则**：通过PUT /api/v1/config修改Redis连接等配置时，必须更新内存中的_live_config并发布system:config_updated事件
   - 验收条件：[修改redis_host] → [_live_config更新 + Redis发布配置变更事件]

3. **Kill Switch规则**：通过POST /api/v1/kill-switch触发时，必须通过Redis的system:kill_switch频道通知所有订阅方，所有层必须停止交易操作
   - 验收条件：[触发Kill Switch] → [所有挂单被取消，策略循环停止，系统进入安全模式]

4. **禁止项**：禁止配置热加载导致正在执行的订单被中断
   - 验收条件：[配置变更时存在pending订单] → [订单继续执行，新配置在下一轮生效]

### **5.7.2 交互流程**

```plantuml
@startuml
participant "交易员" as trader
participant "API Gateway" as gateway
participant "Redis" as redis
participant "ParamHotLoader" as hot_loader
participant "RLOptimizer" as rl

trader -> gateway : POST /api/v1/config/rl (新参数)
gateway -> gateway : 原子写入rl_params.json
gateway -> redis : publish system:reload
redis -> hot_loader : 接收reload事件
hot_loader -> hot_loader : 读取rl_params.json
hot_loader -> rl : set_current_params(新参数)
rl -> rl : 使用新参数优化

@enduml
```

### **5.7.3 异常场景**

1. **配置文件写入失败**
   - 触发条件：磁盘空间不足或权限问题
   - 系统行为：API返回500错误，不更新内存配置
   - 用户感知：前端显示"配置保存失败"

2. **Redis发布失败**
   - 触发条件：Redis不可用
   - 系统行为：配置文件已更新但通知未送达，ParamHotLoader下次轮询时自动加载
   - 用户感知：前端显示"配置已保存，通知推送失败（下次轮询生效）"

## **5.8 监控告警**

### **5.8.1 业务规则**

1. **指标暴露规则**：系统必须通过/metrics端点暴露Prometheus格式的指标，至少包含：avv_order_latency_seconds（订单延迟）、avv_fill_slippage_bps（成交滑点）、avv_obi_value（OBI值）、avv_risk_trigger_total（风控触发计数）、avv_api_call_total（API调用计数）、avv_api_error_total（API错误计数）
   - 验收条件：[访问/metrics端点] → [返回Prometheus格式的上述指标]

2. **告警规则**：当以下条件满足时必须发布system:alert事件：保证金率>12%、组合Delta>0.25、Doom Hedge连续失败>=3天、OKX API错误率>10%、订单延迟>1s
   - 验收条件：[保证金率升至13%] → [发布system:alert事件，前端显示告警]

3. **健康检查规则**：/api/v1/health端点必须返回各模块状态（healthy/degraded/down/critical）和Redis连通性
   - 验收条件：[调用health端点] → [返回所有模块状态和Redis连接状态]

4. **禁止项**：禁止告警风暴（同一告警5分钟内不重复发送）
   - 验收条件：[同一告警3分钟内触发2次] → [只发送1次告警]

### **5.8.2 交互流程**

```plantuml
@startuml
participant "各层模块" as module
participant "MetricsRegistry" as metrics
participant "API Gateway" as gateway
participant "Prometheus" as prom

module -> metrics : inc_counter / set_gauge / observe_histogram
gateway -> metrics : format_prometheus
prom -> gateway : GET /metrics
gateway -> prom : Prometheus格式指标

module -> module : 检查告警条件
module -> module : 发布system:alert（去重）

@enduml
```

### **5.8.3 异常场景**

1. **指标采集失败**
   - 触发条件：MetricsRegistry内部异常
   - 系统行为：返回空指标，不影响主流程
   - 用户感知：/metrics端点返回部分指标或空数据

## **5.9 回测验证**

### **5.9.1 业务规则**

1. **历史数据加载规则**：回测必须从Parquet文件加载历史数据，使用polars的join_asof进行多表对齐，禁止使用bfill填充缺失值
   - 验收条件：[启动回测] → [从Parquet加载数据，多表通过join_asof对齐，NaN保留]

2. **回测执行规则**：回测必须模拟完整的L1→L2→L3→L4链路，使用DryRunExchange模拟撮合，记录每笔交易的成交价、滑点、手续费
   - 验收条件：[回测30天历史数据] → [输出策略收益曲线、最大回撤、Sharpe Ratio、成交明细]

3. **红线验证规则**：回测必须验证8%回撤死亡惩罚（-100）和15%保证金截断是否正确触发
   - 验收条件：[回测中组合回撤达8%] → [RL惩罚值=-100，参数向保守方向调整]

4. **禁止项**：禁止在回测中使用KFold交叉验证（必须使用ExpandingWindow）
   - 验收条件：[回测验证流程] → [使用ExpandingWindow而非KFold]

### **5.9.2 交互流程**

```plantuml
@startuml
participant "回测脚本" as backtest
participant "PersistenceStore" as persist
participant "HMMEngine" as hmm
participant "IntentGenerator" as intent
participant "DryRunExchange" as dryrun

backtest -> persist : 加载Parquet历史数据
persist --> backtest : 时序DataFrame
backtest -> backtest : polars join_asof多表对齐
backtest -> hmm : 逐行推理regime
hmm --> backtest : regime概率矩阵
backtest -> intent : 生成交易意图
intent --> backtest : 交易方向+置信度
backtest -> dryrun : 模拟下单
dryrun --> backtest : 模拟成交结果
backtest -> backtest : 计算收益曲线/回撤/Sharpe

@enduml
```

### **5.9.3 异常场景**

1. **历史数据缺失**
   - 触发条件：Parquet文件不存在或数据不完整
   - 系统行为：输出明确的缺失数据范围，跳过缺失时段继续回测
   - 用户感知：回测报告显示"数据缺失时段：YYYY-MM-DD至YYYY-MM-DD"

2. **回撤超过红线**
   - 触发条件：回测中组合回撤超过8%
   - 系统行为：记录死亡惩罚触发事件，RL参数强制调整
   - 用户感知：回测报告标注"死亡惩罚触发点"

## **5.10 E2E测试**

### **5.10.1 业务规则**

1. **E2E测试覆盖规则**：必须覆盖从数据输入到下单的完整链路：L1数据获取 → L2 HMM推理 → L3意图生成 → L4执行下单 → Redis状态发布 → 持久化写入
   - 验收条件：[运行E2E测试] → [验证各层输出正确，Redis消息传递正常，SQLite记录完整]

2. **OKX Mock规则**：E2E测试必须使用Mock的OKXAdapter，模拟REST和WebSocket的响应，不发送真实请求
   - 验收条件：[E2E测试运行] → [无真实OKX API请求，Mock返回预设数据]

3. **Demo Trading集成测试规则**：必须提供使用OKX Demo Trading环境的集成测试脚本，验证真实API签名和下单流程
   - 验收条件：[配置Demo Trading API Key后运行集成测试] → [真实请求发送至OKX Demo环境，订单创建成功]

4. **禁止项**：禁止E2E测试向OKX生产环境发送任何请求
   - 验收条件：[E2E测试配置检查] → [sandbox_mode必须为True或使用Mock]

### **5.10.2 交互流程**

```plantuml
@startuml
participant "E2E测试" as test
participant "Mock OKXAdapter" as mock
participant "Orchestrator" as orch
participant "Redis" as redis
participant "SQLite" as db

test -> mock : 设置预设响应数据
test -> orch : 启动系统
orch -> mock : L1获取行情数据
mock --> orch : 预设行情数据
orch -> orch : L2 HMM推理
orch -> orch : L3意图生成
orch -> mock : L4下单
mock --> orch : 模拟成交结果
orch -> redis : 发布执行状态
orch -> db : 持久化记录
test -> redis : 验证消息传递
test -> db : 验证数据完整性
test -> test : 断言通过

@enduml
```

### **5.10.3 异常场景**

1. **E2E测试超时**
   - 触发条件：某层循环未在预期时间内产出结果
   - 系统行为：测试失败，输出超时层级和等待时间
   - 用户感知：测试报告显示"E2E测试超时：L2 HMM推理未在60s内完成"

2. **Mock数据不一致**
   - 触发条件：Mock返回的数据格式与OKX真实响应不一致
   - 系统行为：测试失败，输出数据格式差异
   - 用户感知：测试报告显示"Mock数据与OKX响应格式不匹配"

# **6. 数据约束**

## **6.1 OKXAdapter配置**

1. **encrypted_api_key**：加密后的API Key，必须为非空字符串，通过CryptoUtils.decrypt解密
2. **encrypted_secret**：加密后的Secret Key，必须为非空字符串
3. **encrypted_passphrase**：加密后的Passphrase，必须为非空字符串
4. **encryption_key**：加密主密钥，必须为32字节bytes
5. **sandbox**：是否使用Demo Trading模式，默认False
6. **rate_limit_per_2s**：REST API每2秒最大请求数，默认20，取值范围[1, 40]
7. **timeout_ms**：REST请求超时时间，默认10000ms，取值范围[1000, 60000]

## **6.2 OrderResult**

1. **order_id**：OKX返回的订单ID（ordId），成功下单后必须为非空字符串
2. **symbol**：合约ID，格式为BTC-USD-YYMMDD-STRIKE-P/C（如BTC-USD-240628-65000-P）
3. **side**：订单方向，必须为BUY或SELL
4. **order_type**：订单类型，必须为limit、market或algo之一
5. **quantity**：下单数量（期权合约为张数），必须>0
6. **filled_quantity**：已成交数量，>=0且<=quantity
7. **price**：下单价格，限价单必须>0，市价单可为0
8. **avg_fill_price**：成交均价，部分成交或全部成交时必须>0
9. **status**：订单状态，必须为pending、live、partially_filled、filled、canceled、rejected之一
10. **timestamp**：订单时间戳，必须为Unix秒级时间戳

## **6.3 PositionData**

1. **symbol**：合约ID，必须符合OKX期权instrument ID格式
2. **side**：持仓方向，必须为BUY（多）或SELL（空）
3. **quantity**：持仓数量（张数），必须>0
4. **entry_price**：开仓均价，必须>0
5. **current_price**：当前标记价格，必须>=0
6. **unrealized_pnl**：未实现盈亏，可为正负
7. **delta**：持仓Delta，期权范围[-1, 1]
8. **gamma**：持仓Gamma，>=0
9. **theta**：持仓Theta，通常<=0
10. **vega**：持仓Vega，>=0
11. **dte**：剩余到期天数，必须>0

## **6.4 DoomHedge配置**

1. **allocation_rate_min**：利润分配比例下限，默认0.05，取值范围[0.01, 0.20]
2. **allocation_rate_max**：利润分配比例上限，默认0.10，取值范围[allocation_rate_min, 0.30]
3. **put_delta_max**：Doom Put最大Delta绝对值，默认0.02，取值范围[0.005, 0.10]
4. **put_min_dte**：Doom Put最小到期天数，默认180，取值范围[30, 365]
5. **failure_alert_days**：连续购买失败告警天数，默认7，取值范围[1, 30]

## **6.5 ExecutionParams**

1. **max_portfolio_delta**：组合最大Delta绝对值，默认0.30，取值范围[0.10, 0.50]
2. **max_portfolio_vega**：组合最大Vega，默认1000.0，取值范围[100, 10000]
3. **max_margin_ratio**：最大保证金使用率，默认0.15，取值范围[0.05, 0.30]

## **6.6 系统配置（Settings）**

1. **system.log_level**：日志级别，必须为DEBUG/INFO/WARNING/ERROR之一，默认INFO
2. **system.data_dir**：数据目录路径，必须为有效目录路径
3. **exchange.sandbox_mode**：沙盒模式开关，默认False
4. **redis.host**：Redis主机地址，默认localhost
5. **redis.port**：Redis端口，默认6379，取值范围[1, 65535]
6. **persistence.sqlite_path**：SQLite数据库文件路径
7. **persistence.parquet_dir**：Parquet文件目录路径
8. **persistence.data_retention_days**：数据保留天数，默认180，取值范围[30, 365]
9. **persistence.audit_retention_days**：审计日志保留天数，默认90，取值范围[7, 365]