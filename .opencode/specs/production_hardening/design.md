# 一、需求与存量功能关系分析

## 1.1 需求功能与存量功能对比

### 1.1.1 已实现功能

| 需求功能 | 存量功能 | 代码位置 | 匹配度 |
|---------|---------|---------|--------|
| OKX REST API签名与请求 | OKXAdapter通过ccxt.async_support封装，支持HMAC SHA256自动签名、sandbox模式、限流 | `src/layer1_ingestion/okx_adapter.py:155-799` | 75% |
| OKX WebSocket连接与认证 | OKXWebSocketConnector实现连接、login认证、指数退避重连、频道订阅 | `src/layer1_ingestion/okx_ws_connector.py:27-342` | 75% |
| REST API限流 | _RateLimiter实现滑动窗口限流（20req/2s） | `src/layer1_ingestion/okx_adapter.py:133-152` | 100% |
| WebSocket限流 | OKXWebSocketConnector内置4cmd/s约束 | `src/layer1_ingestion/okx_ws_connector.py` | 50% |
| 期权链数据获取 | OKXAdapter.get_option_chain实现，解析instrument ID | `src/layer1_ingestion/okx_adapter.py:236-295` | 100% |
| OrderBook获取 | OKXAdapter.get_orderbook实现 | `src/layer1_ingestion/okx_adapter.py:297-319` | 100% |
| 限价单/市价单提交 | OKXAdapter.submit_limit_order/submit_market_order实现 | `src/layer1_ingestion/okx_adapter.py:333-364` | 100% |
| 订单修改/取消 | OKXAdapter.amend_order/cancel_order/cancel_all_orders实现 | `src/layer1_ingestion/okx_adapter.py:366-492` | 100% |
| MMP配置与重置 | OKXAdapter.get_mmp_config/set_mmp_config/reset_mmp实现 | `src/layer1_ingestion/okx_adapter.py:705-752` | 100% |
| 账户余额/持仓查询 | OKXAdapter.get_account_balance/get_positions实现 | `src/layer1_ingestion/okx_adapter.py:397-444` | 100% |
| 资金转账 | OKXAdapter.transfer_between_accounts实现 | `src/layer1_ingestion/okx_adapter.py:446-472` | 100% |
| API密钥加密存储 | EncryptedFileStore + EnvSecretStore + CompositeSecretStore三层存储 | `src/infrastructure/secret_store.py:39-228` | 100% |
| JWT认证 | AuthService实现认证/刷新/吊销 | `src/infrastructure/auth.py` | 100% |
| Prometheus指标 | MetricsRegistry实现counter/gauge/histogram，format_prometheus输出 | `src/infrastructure/metrics.py:12-122` | 75% |
| API Gateway BFF层 | FastAPI实现13个REST端点+WS转发+限流+JWT | `src/infrastructure/api_gateway.py:1-699` | 75% |
| DryRun模拟交易所 | DryRunExchange实现内存撮合 | `src/layer4_execution/exchange_base.py:46-229` | 100% |
| ExecutionEngineV2 | 支持OBI判断执行模式、PeggedSOR、SniperMode | `src/layer4_execution/execution_engine.py:342-490` | 75% |
| PositionTracker | 持仓追踪、Delta/Vega约束检查 | `src/layer4_execution/position_tracker.py:15-127` | 100% |
| OBISniperMode | OBI计算、Sniper/Maker模式切换、滑点保护 | `src/layer4_execution/obi_sniper.py:14-196` | 100% |
| PeggedSOR | 挂单智能路由、逐步逼近、超时取消 | `src/layer4_execution/pegged_sor.py:15-167` | 100% |
| ThetaGammaCut | 利润止盈/强制Roll检查 | `src/layer4_execution/theta_gamma_cut.py:15-96` | 75% |
| DoomHedgeManager | 利润分配、转账、Put选品、购买、失败告警 | `src/layer4_execution/doom_hedge.py:15-238` | 75% |
| DoomHedge(should_activate) | regime=panic + Delta超80%触发 | `src/layer4_execution/doom_hedge.py:240-270` | 100% |
| _OrderCache | SQLite WAL模式缓存未派发订单 | `src/layer4_execution/execution_engine.py:29-91` | 75% |
| Redis消息总线 | RedisStateBus + _InMemoryFallback自动降级 | `src/infrastructure/redis_bus.py:78-234` | 100% |
| PersistenceStore | SQLite WAL + Parquet归档 + 审计日志JSONL + 数据清理 | `src/infrastructure/persistence.py:48-261` | 75% |
| ParamHotLoader | watchdog文件监听 + Redis推送 + ParameterMoat校验 | `src/layer5_evolution/param_hot_loader.py:59-220` | 75% |
| AVV2Orchestrator | 5层编排、Redis初始化、健康检查、信号处理 | `src/main.py:34-397` | 50% |
| 配置热加载RL参数 | API Gateway POST /api/v1/config/rl → tempfile原子写入 → Redis system:reload | `src/infrastructure/api_gateway.py:490-537` | 75% |
| Kill Switch | API Gateway POST /api/v1/kill-switch → Redis system:kill_switch | `src/infrastructure/api_gateway.py:557-568` | 50% |

### 1.1.2 需要扩展的功能

| 需求功能 | 存量功能 | 差异说明 | 扩展方向 |
|---------|---------|---------|---------|
| OKX REST错误码分类处理 | OKXAdapter._rate_limited_call仅捕获NetworkError/ExchangeError，未按5xxxx/3xxxx/1xxxx分类 | 缺少错误码分类逻辑：5xxxx系统错误需指数退避重试、3xxxx请求错误仅记录、1xxxx业务错误触发风控检查 | 在_rate_limited_call中增加OKX错误码解析，按分类执行不同重试策略 |
| WebSocket私有频道订阅 | OKXAdapter.subscribe_account/subscribe_orders等为stub（仅打日志） | OKXAdapter中6个subscribe方法均为stub，未实际调用OKXWebSocketConnector | OKXAdapter需持有OKXWebSocketConnector实例，将subscribe调用委托给WS连接器，并注册回调路由到Redis |
| Demo Trading端点切换 | OKXAdapter通过ccxt sandbox=True切换，但OKXWebSocketConnector的URL硬编码 | WS连接器已支持sandbox URL切换，但OKXAdapter未集成WS连接器，REST和WS的sandbox配置需统一 | OKXAdapter构造时传入sandbox参数，统一传递给WS连接器 |
| 订单状态实时同步 | ExecutionEngineV2通过Redis发布execution:status，但未订阅WS orders频道 | 缺少WS orders频道订阅→本地OrderResult状态同步的闭环 | 在L4守护进程中订阅WS orders频道，将fill/cancel事件同步到PositionTracker |
| 保证金检查前置 | ExecutionEngineV2.execute_order未检查保证金率 | 下单前缺少get_account_balance→margin_ratio校验，需求要求保证金率超15%禁止下单 | 在execute_order入口增加保证金率预检，超限时拒绝订单 |
| MMP冻结状态拦截 | OKXAdapter有reset_mmp，但ExecutionEngineV2未在submit前检查MMP状态 | 缺少MMP冻结状态检查，需求要求MMP冻结时禁止新订单 | 在execute_order入口增加MMP状态查询，冻结时拦截 |
| ThetaGammaCutDaemon守护 | ThetaGammaCut.check()仅返回actions列表，无自动执行Roll的闭环 | 存量ThetaGammaCut只输出action建议，不执行平近月+开远月操作 | 增加Roll执行器：对force_roll/profit_take action自动调用cancel+submit |
| DoomHedge与Orchestrator集成 | DoomHedgeManager独立运行，未与Orchestrator的regime判断联动 | should_activate在DoomHedge类中实现但未被调用，DoomHedgeManager无regime参数 | L4守护进程需从Redis订阅hmm:regime，将regime传入DoomHedge检查 |
| L4守护进程空壳 | _l4_daemon_entry仅sleep(30)空循环 | Orchestrator的L4进程无实际逻辑，未实例化ExecutionEngineV2 | _l4_daemon_entry需实例化ExecutionEngineV2，订阅Redis strategy:intent，执行下单循环 |
| 启动自检流程 | Orchestrator.run()仅有_health_check，无API Key解密验证、OKX连通性验证 | 缺少：API Key解密→REST连通性→WS连通性的自检链路 | 在run()的_init_layers后增加_startup_self_test方法 |
| 告警去重与system:alert | 无告警去重机制，system:alert频道未定义 | 需求要求同一告警5分钟内不重复发送 | 增加AlertDeduplicator，基于alert_key+5min窗口去重 |
| Parquet写入使用pandas | PersistenceStore.save_timeseries使用pd.concat+drop_duplicates | 需求偏好polars，且禁止bfill；存量用pandas | 切换为polars，使用join_asof对齐，保留NaN |
| 审计日志原子写入 | PersistenceStore.append_audit_log使用open("a")追加 | 非原子操作，崩溃时可能写入半行 | 改用tempfile+os.replace原子写入 |
| 配置热加载通知闭环 | API Gateway写rl_params.json后发system:reload，但Orchestrator未订阅system:reload | Orchestrator的ParamHotLoader用watchdog监听文件，但Redis system:reload频道无订阅方 | Orchestrator需订阅system:reload频道，触发ParamHotLoader.force_reload |
| Kill Switch全层停止 | API Gateway仅发Redis消息，Orchestrator未订阅system:kill_switch | Kill Switch信号发出后无消费者，各层不会停止 | Orchestrator需订阅system:kill_switch，触发_shutdown |

### 1.1.3 需要新增的功能或接口

**OKX API集成模块**
- OKX错误码分类处理器（OKXErrorCodeClassifier）：解析OKX响应code字段，按5xxxx/3xxxx/1xxxx分类，返回RetryPolicy
- OKXAdapter与OKXWebSocketConnector的集成桥接：OKXAdapter持有WS连接器实例，subscribe方法委托给WS，WS回调路由到Redis
- WS订单状态同步器（OrderStatusSynchronizer）：订阅WS orders频道，将fill/cancel事件同步到PositionTracker和_OrderCache

**L4执行引擎生产化模块**
- 保证金预检器（MarginPreChecker）：下单前调用get_account_balance，检查margin_ratio < max_margin_ratio
- MMP状态守卫（MMPStatusGuard）：下单前调用get_mmp_config检查frozenInterval，冻结时拦截新订单
- Roll执行器（RollExecutor）：接收ThetaGammaCut的action，执行平近月+开远月操作，失败时写入_OrderCache重试

**端到端集成模块**
- 启动自检器（StartupSelfTest）：按序执行Redis连通性→API Key解密→REST连通性→WS连通性→各层初始化
- L4守护进程实现：替换_l4_daemon_entry空壳，实例化ExecutionEngineV2，订阅Redis strategy:intent

**监控告警模块**
- 告警去重器（AlertDeduplicator）：基于alert_key+5min窗口去重，防止告警风暴
- 业务指标采集器：在ExecutionEngineV2中埋点avv_order_latency_seconds、avv_fill_slippage_bps、avv_risk_trigger_total等

**回测验证模块**
- 回测引擎（BacktestEngine）：从Parquet加载历史数据，polars join_asof对齐，模拟L1→L2→L3→L4链路
- ExpandingWindow验证器：替代KFold，使用扩展窗口交叉验证

**E2E测试模块**
- MockOKXAdapter：模拟REST和WS响应，不发送真实请求
- Demo Trading集成测试脚本：使用OKX Demo Trading环境验证真实签名和下单

## 1.2 存量功能详细分析

### OKXAdapter（REST层）

**接口契约**：构造函数接收加密的API Key三元组+encryption_key，内部通过CryptoUtils.decrypt解密后传给ccxt_async.okx。所有公开方法为async，返回类型化的数据对象（OptionChainData/OrderBookData/OrderResult等）。

**业务规则**：通过_rate_limited_call统一限流，ccxt自动处理HMAC签名。sandbox模式通过ccxt的sandbox配置切换。错误处理为try/except捕获ccxt异常，返回空数据对象。

**扩展点**：_rate_limited_call是核心扩展点，需在此增加错误码分类处理。subscribe_*系列方法均为stub，需委托给OKXWebSocketConnector。

**约束**：ccxt.async_support的GIL约束——所有IO操作必须通过await让出控制权。_RateLimiter使用asyncio.Semaphore+滑动窗口，但当前实现在高并发下可能过度等待（每次acquire都遍历_timestamps列表）。

### OKXWebSocketConnector

**接口契约**：构造函数接收明文api_key/secret/passphrase，connect()自动认证，subscribe_*方法发送订阅命令，register_callback注册回调。

**业务规则**：连接时自动判断是否需要私有频道（有api_key则连接private URL）。认证使用HMAC SHA256签名（timestamp + "GET" + "/users/self/verify"）。重连使用指数退避（1s, 2s, 4s...最多30s间隔，最多10次）。

**扩展点**：_handle_message是消息路由核心，需增加orders频道的OrderResult状态同步逻辑。_attempt_reconnect已实现指数退避，但缺少重连后重新订阅所有频道的逻辑（当前connect()中会重新订阅_subscribed_channels）。

**约束**：websockets库的ping_interval=None意味着依赖OKX服务端ping，需客户端自行发送ping保活（_ping_loop已实现15s间隔）。4 commands/second的WS限流未实现。

### ExecutionEngineV2

**接口契约**：构造函数接收exchange（IOKXExchangeAPI）、redis_bus、dry_run标志。execute_order为核心方法，返回OrderResult。

**业务规则**：OBI判断执行模式→Sniper走市价单、Maker走PeggedSOR限价单。成交后更新PositionTracker，发布execution:status到Redis。

**扩展点**：execute_order入口需增加保证金预检和MMP状态守卫。缺少strategy:intent订阅循环。缺少ThetaGammaCut守护循环。缺少DoomHedge的regime联动。

**约束**：当前PositionTracker.on_fill传入的PositionData的delta/gamma/vega/dte为硬编码默认值（0.0/0.0/0.0/30.0），需从OKX API获取真实Greeks。

### AVV2Orchestrator

**接口契约**：run()为入口，初始化基础设施→初始化各层→启动L4守护进程→启动L1/L2/L3/L5异步循环→等待shutdown信号。

**业务规则**：L4通过multiprocessing.Process独立进程运行。L1-L3/L5在同一事件循环中运行。shutdown按L5→L4→L3→L2→L1顺序关闭。

**扩展点**：_l4_daemon_entry为空壳，需替换为完整的L4执行逻辑。缺少system:kill_switch和system:reload的订阅。缺少启动自检流程。

**约束**：L4进程与主进程通过multiprocessing通信，无法直接共享asyncio事件循环。L4需独立建立Redis连接和OKXAdapter实例。Windows平台不支持SIGINT/SIGTERM的add_signal_handler。

### PersistenceStore

**接口契约**：save_hmm_result/save_strategy/save_order写入SQLite，save_timeseries写入Parquet，append_audit_log写入JSONL。

**业务规则**：SQLite使用WAL模式+线程锁保护并发。Parquet按天分区，重复写入时pandas concat+drop_duplicates去重。审计日志按天轮转，超期gzip压缩。

**扩展点**：save_timeseries需从pandas切换为polars，使用join_asof对齐。append_audit_log需改为原子写入。缺少schema_version的迁移机制。

**约束**：当前使用pandas而非polars，违反项目偏好。bfill禁止约束需在Parquet写入时显式检查。

### API Gateway

**接口契约**：FastAPI应用，13个REST端点+1个WS端点。JWT认证+IP限流（120req/min）。

**业务规则**：完全独立进程，通过redis.asyncio与Orchestrator交互。RL参数更新使用tempfile原子写入。Kill Switch通过Redis system:kill_switch频道通知。

**扩展点**：缺少exchange_api_keys的加密存储端点（PUT /api/v1/config的exchange_api_keys字段仅更新内存，未调用EncryptedFileStore）。缺少/api/v1/start端点触发Orchestrator启动。health端点需返回各模块详细状态。

**约束**：API Gateway纪律——零导入L1-L5代码，仅通过redis.asyncio交互。当前get_greeks和get_option_chain端点直接导入BlackScholesPricer，违反此纪律，需改为从Redis读取。

# 二、增量设计方案

## 2.1 实现模型

### 2.1.1 上下文视图

```plantuml
@startuml
left to right direction

actor "交易员" as trader
actor "系统管理员" as admin

rectangle "AVV 3.0 生产硬化" {
    component "API Gateway\n(FastAPI BFF)" as gateway
    component "AVV2Orchestrator\n(5层编排)" as orch
    component "OKXAdapter\n(REST + WS桥接)" as adapter
    component "OKXWebSocketConnector\n(私有频道+多频道路由)" as ws
    component "ExecutionEngineV2\n(L4执行)" as exec
    component "DoomHedgeManager\n(尾部风险对冲)" as doom
    component "ThetaGammaCutDaemon\n(Roll守护)" as tgc
    component "PositionTracker\n(持仓追踪)" as pos
    component "MarginPreChecker\n(保证金预检)" as margin
    component "MMPStatusGuard\n(MMP状态守卫)" as mmp
    component "OrderStatusSynchronizer\n(订单状态同步)" as oss
    component "StartupSelfTest\n(启动自检)" as sst
    component "AlertDeduplicator\n(告警去重)" as alert
    component "PersistenceStore\n(SQLite+Parquet+Audit)" as persist
    component "ParamHotLoader\n(参数热加载)" as hotloader
    component "BacktestEngine\n(回测验证)" as backtest
}

cloud "OKX v5 API" as okx {
    component "REST API" as okx_rest
    component "WebSocket API" as okx_ws
}

database "Redis\n(Pub/Sub消息总线)" as redis
database "SQLite/Parquet" as db

trader --> gateway : 配置API Key / 监控 / Kill Switch
admin --> gateway : 部署 / 告警
gateway --> redis : WS转发 / 配置热加载 / Kill Switch
orch --> redis : Pub/Sub消息路由
orch --> db : 持久化
adapter --> okx_rest : 签名请求
adapter --> ws : WS连接管理
ws --> okx_ws : 订阅推送
exec --> adapter : 下单 / 查询 / 撤单
exec --> margin : 保证金预检
exec --> mmp : MMP状态检查
oss --> ws : 订阅orders频道
oss --> pos : 同步成交状态
exec --> redis : execution:status发布
doom --> adapter : 转账 / 购买Put
tgc --> adapter : Roll操作
alert --> redis : system:alert发布（去重）
sst --> adapter : 连通性验证
sst --> redis : Redis连通性验证

@enduml
```

**设计决策理由**：
1. OKXAdapter作为REST+WS的统一桥接层，避免ExecutionEngineV2直接管理WS连接生命周期
2. MarginPreChecker和MMPStatusGuard作为独立组件注入ExecutionEngineV2，遵循单一职责原则，便于单元测试
3. OrderStatusSynchronizer独立于ExecutionEngineV2，避免主执行路径与WS回调路径的耦合
4. AlertDeduplicator作为全局单例，所有模块共享同一去重窗口

### 2.1.2 服务/组件总体架构

```plantuml
@startuml
package "L1 数据接入" {
    component [OKXAdapter] as adapter
    component [OKXWebSocketConnector] as ws
    component [DataIngestor] as ingestor
}

package "L2 HMM推理" {
    component [HMMEngine] as hmm
    component [FeatureEngineer] as fe
    component [RegimeDecider] as rd
}

package "L3 策略" {
    component [IntentGenerator] as intent
}

package "L4 执行层" {
    component [ExecutionEngineV2] as exec
    component [PositionTracker] as pos
    component [PeggedSOR] as sor
    component [OBISniperMode] as obi
    component [ThetaGammaCutDaemon] as tgc
    component [DoomHedgeManager] as doom
    component [MarginPreChecker] as margin
    component [MMPStatusGuard] as mmp
    component [OrderStatusSynchronizer] as oss
    component [_OrderCache] as cache
}

package "L5 进化" {
    component [RLOptimizer] as rl
    component [ParamHotLoader] as hotloader
}

package "基础设施" {
    component [API Gateway] as gateway
    component [RedisStateBus] as redis
    component [PersistenceStore] as persist
    component [EncryptedFileStore] as secrets
    component [MetricsRegistry] as metrics
    component [HealthCheck] as health
    component [AuditLogger] as audit
    component [AlertDeduplicator] as alert
}

package "回测" {
    component [BacktestEngine] as backtest
}

adapter --> ws : 持有实例，委托subscribe
adapter ..> redis : 发布L1数据
exec --> adapter : 下单/查询
exec --> margin : 预检
exec --> mmp : 状态检查
exec --> sor : Pegged执行
exec --> obi : OBI判断
exec --> pos : 持仓更新
exec ..> redis : execution:status
oss --> ws : 订阅orders
oss --> pos : 同步fill
oss ..> redis : execution:fill_sync
tgc --> adapter : Roll操作
doom --> adapter : 转账/购买Put
doom ..> redis : execution:doom
margin --> adapter : get_account_balance
mmp --> adapter : get_mmp_config
alert ..> redis : system:alert
gateway ..> redis : 配置/Kill Switch
hotloader ..> redis : rl:param_update
backtest --> persist : 加载Parquet

@enduml
```

### 2.1.3 实现设计文档

#### 2.1.3.1 OKX API集成流程

```plantuml
@startuml
start
:初始化EncryptedFileStore;
:解密API Key三元组;
:构造OKXAdapter(encrypted_keys, sandbox);
:OKXAdapter._ensure_exchange();
note right: ccxt自动处理HMAC签名

if (sandbox_mode?) then (True)
    :ccxt sandbox=True;
    :WS连接wspap.okx.com;
else (False)
    :ccxt sandbox=False;
    :WS连接ws.okx.com;
endif

:OKXAdapter.connect();
:OKXWebSocketConnector.connect();
:WS login认证;
note right: HMAC签名: timestamp+"GET"+/users/self/verify

:订阅私有频道(account, positions, orders);
:订阅公共频道(books5, trades, opt-summary);

:进入主循环;
if (收到WS消息?) then (orders频道)
    :OrderStatusSynchronizer处理;
    :更新PositionTracker;
    :发布execution:fill_sync到Redis;
elseif (收到WS消息?) then (account频道)
    :更新MarginPreChecker缓存;
elseif (需要REST请求?) then (下单/查询)
    :_rate_limited_call;
    if (OKX返回错误?) then (5xxxx)
        :指数退避重试(1s,2s,4s,最多3次);
    elseif (OKX返回错误?) then (3xxxx)
        :记录ERROR日志，不重试;
    elseif (OKX返回错误?) then (1xxxx)
        :触发风控检查;
        :发布system:alert;
    else (成功)
        :返回结果;
    endif
endif

@enduml
```

#### 2.1.3.2 L4执行引擎订单生命周期

```plantuml
@startuml
state "IDLE" as idle
state "RECEIVING_INTENT" as recv
state "MARGIN_CHECK" as margin
state "MMP_CHECK" as mmp
state "OBI_JUDGMENT" as obi
state "SNIPER_EXECUTE" as sniper
state "PEGGED_SOR_EXECUTE" as pegged
state "ORDER_SUBMITTED" as submitted
state "PARTIAL_FILL" as partial
state "FULLY_FILLED" as filled
state "CANCELLED" as cancelled
state "REJECTED" as rejected
state "CACHED_RETRY" as cached

[*] --> idle
idle --> recv : Redis strategy:intent
recv --> margin : 解析意图
margin --> mmp : 保证金率 < max_margin_ratio
margin --> rejected : 保证金超限
mmp --> obi : MMP未冻结
mmp --> rejected : MMP冻结
obi --> sniper : OBI < -0.8
obi --> pegged : OBI >= -0.8
sniper --> submitted : submit_market_order
pegged --> submitted : submit_limit_order
submitted --> partial : WS推送partially_filled
submitted --> filled : WS推送filled
submitted --> cancelled : 超时取消/手动取消
partial --> filled : WS推送filled
partial --> cancelled : 超时取消剩余
filled --> [*] : PositionTracker.on_fill
cancelled --> [*] : 记录日志
rejected --> cached : 写入_OrderCache
cached --> recv : 重试派发

@enduml
```

#### 2.1.3.3 启动自检流程

```plantuml
@startuml
start
:Step1: Redis连通性检查;
if (Redis ping成功?) then (Yes)
    :标记redis_bus=healthy;
else (No)
    :降级到_InMemoryFallback;
    :标记redis_bus=degraded;
    note right: 日志记录降级事件
endif

:Step2: API Key解密验证;
:EncryptedFileStore.get_exchange_credentials("okx");
if (三元组完整?) then (Yes)
    :标记api_key=valid;
else (No)
    :标记api_key=missing;
    :拒绝进入实盘模式;
    stop
endif

:Step3: OKX REST连通性验证;
:OKXAdapter.get_account_config();
if (返回有效数据?) then (Yes)
    :标记exchange_api=healthy;
else (No)
    :标记exchange_api=unavailable;
    :进入降级模式(仅数据采集);
    stop
endif

:Step4: OKX WS连通性验证;
:OKXWebSocketConnector.connect();
:等待login响应(code=0);
if (认证成功?) then (Yes)
    :标记ws_api=healthy;
else (No)
    :标记ws_api=auth_failed;
    :停止所有交易操作;
    :发布system:alert;
    stop
endif

:Step5: 各层初始化;
:L1 DataIngestor启动;
:L2 HMMEngine启动;
:L3 IntentGenerator启动;
:L4 ExecutionEngineV2启动;
:L5 RLOptimizer启动;

:健康检查通过;
:系统就绪;

@enduml
```

#### 2.1.3.4 Doom Hedge完整执行流程

```plantuml
@startuml
start

partition "利润分配" {
    :接收做市利润profit_premium;
    :计算分配比例rate=random(5%,10%);
    :allocation_amount = profit_premium * rate;
    :OKXAdapter.transfer_between_accounts;
    note right: POST /api/v5/asset/transfer
    if (转账成功?) then (Yes)
        :hedge_account_balance += allocation_amount;
        :pending_cash += allocation_amount;
    else (No)
        :记录失败日志;
        :下次利润分配时重试;
        stop
    endif
}

partition "Put选品" {
    :OKXAdapter.get_option_chain("BTC-USD");
    :遍历quotes筛选;
    :条件: option_type=put;
    :条件: |delta|<=0.02;
    :条件: DTE>=180天;
    :条件: ask>0, volume>=1;
    if (找到候选Put?) then (Yes)
        :按|delta|升序排序，取第一个;
    else (No)
        :consecutive_purchase_failures++;
        :检查是否达到failure_alert_days;
        stop
    endif
}

partition "Put购买" {
    :OKXAdapter.submit_limit_order;
    note right: side=BUY, price=ask
    if (订单成交?) then (Yes)
        :held_puts.append记录;
        :pending_cash -= cost;
        :consecutive_purchase_failures = 0;
    else (No)
        :consecutive_purchase_failures++;
        :次日重试;
    endif
}

partition "should_activate触发" {
    :从Redis订阅hmm:regime;
    if (regime=panic AND |net_delta|>0.24?) then (Yes)
        :立即执行Put购买;
    else (No)
        :等待利润分配触发;
    endif
}

stop
@enduml
```

#### 2.1.3.5 配置热加载端到端流程

```plantuml
@startuml
start

partition "RL参数热加载" {
    :交易员POST /api/v1/config/rl;
    :API Gateway验证JWT;
    :tempfile原子写入rl_params.json;
    :Redis publish system:reload;
    :Orchestrator订阅system:reload;
    :ParamHotLoader.force_reload();
    :ParameterMoat.enforce()校验;
    :RLOptimizer.set_current_params();
    note right: 5秒内生效
}

partition "系统配置热加载" {
    :交易员PUT /api/v1/config;
    :API Gateway更新_live_config;
    :Redis publish system:config_updated;
    :各订阅方收到事件后更新内存配置;
    note right: 不影响正在执行的订单
}

partition "Kill Switch" {
    :交易员POST /api/v1/kill-switch;
    :Redis publish system:kill_switch;
    :Orchestrator订阅system:kill_switch;
    :cancel_all_orders(underlying="BTC-USD");
    :停止所有策略循环;
    :系统进入安全模式;
}

stop
@enduml
```

## 2.2 接口设计

### 2.2.1 总体设计

接口按职责分为5类：

| 接口分类 | 包含接口 | 稳定性 |
|---------|---------|--------|
| OKX REST API适配 | IOKXExchangeAPI（已有，需扩展错误码处理） | 稳定 |
| OKX WS集成 | OKXAdapter新增subscribe委托方法 | 实验 |
| L4执行引擎 | ExecutionEngineV2（已有，需扩展预检） | 稳定 |
| 启动自检 | StartupSelfTest | 稳定 |
| 监控告警 | AlertDeduplicator | 稳定 |

接口变更策略：所有新增方法以新增形式加入现有类，不修改已有方法签名。IOKXExchangeAPI Protocol新增方法使用默认实现。

### 2.2.2 接口清单

#### OKXErrorCodeClassifier

```python
class OKXErrorCodeClassifier:
    @staticmethod
    def classify(error_code: str) -> ErrorCategory:
        """将OKX错误码分类为SYSTEM/REQUEST/BUSINESS/UNKNOWN"""

    @staticmethod
    def get_retry_policy(category: ErrorCategory) -> RetryPolicy:
        """返回重试策略：SYSTEM→指数退避3次, REQUEST→不重试, BUSINESS→触发风控"""
```

- **业务说明**：OKX API返回错误时，错误码格式为5位数字（如51001），需按前缀分类处理
- **前置条件**：OKX返回非200响应
- **后置条件**：调用方根据RetryPolicy决定是否重试
- **异常映射**：5xxxx→RetryPolicy(max_retries=3, backoff=[1,2,4])；3xxxx→RetryPolicy(max_retries=0)；1xxxx→RetryPolicy(max_retries=0, trigger_risk_check=True)

#### MarginPreChecker

```python
class MarginPreChecker:
    def __init__(self, exchange_api: IOKXExchangeAPI, max_margin_ratio: float = 0.15) -> None: ...

    async def check_before_order(self, estimated_margin_impact: float = 0.0) -> MarginCheckResult:
        """下单前检查保证金率，返回通过/拒绝"""
```

- **业务说明**：防止保证金率超过15%红线
- **前置条件**：exchange_api可用
- **后置条件**：通过时返回MarginCheckResult(passed=True)，拒绝时返回MarginCheckResult(passed=False, current_ratio, max_ratio)
- **调用示例**：`result = await margin_checker.check_before_order(estimated_impact=100.0)`

#### MMPStatusGuard

```python
class MMPStatusGuard:
    def __init__(self, exchange_api: IOKXExchangeAPI) -> None: ...

    async def is_frozen(self, underlying: str = "BTC-USD") -> bool:
        """检查MMP是否处于冻结状态"""

    async def ensure_unfrozen_or_reset(self, underlying: str = "BTC-USD") -> MMPGuardResult:
        """检查MMP状态，若冻结则自动reset_mmp"""
```

- **业务说明**：MMP冻结时禁止新订单，需自动重置
- **前置条件**：exchange_api可用
- **后置条件**：冻结时调用reset_mmp并记录审计日志
- **异常映射**：reset_mmp失败→返回MMPGuardResult(frozen=True, reset_failed=True)

#### OrderStatusSynchronizer

```python
class OrderStatusSynchronizer:
    def __init__(
        self,
        ws_connector: OKXWebSocketConnector,
        position_tracker: PositionTracker,
        redis_bus: Optional[RedisStateBus] = None,
    ) -> None: ...

    async def start(self) -> None:
        """订阅WS orders频道，注册回调"""

    async def stop(self) -> None:
        """取消订阅，停止同步"""

    def _on_order_update(self, data: dict) -> None:
        """WS orders频道回调，同步到PositionTracker"""
```

- **业务说明**：通过WS实时接收订单状态变更，保持本地与OKX服务端最终一致
- **前置条件**：WS已连接且认证成功
- **后置条件**：PositionTracker状态与OKX同步，execution:fill_sync发布到Redis

#### StartupSelfTest

```python
class StartupSelfTest:
    def __init__(
        self,
        redis_bus: RedisStateBus,
        secret_store: EncryptedFileStore,
        okx_adapter: OKXAdapter,
        ws_connector: OKXWebSocketConnector,
        health_check: HealthCheck,
    ) -> None: ...

    async def run_all_checks(self) -> StartupCheckResult:
        """按序执行5步自检，返回每步结果"""

    async def check_redis(self) -> CheckStepResult: ...
    async def check_api_key(self) -> CheckStepResult: ...
    async def check_rest_connectivity(self) -> CheckStepResult: ...
    async def check_ws_connectivity(self) -> CheckStepResult: ...
```

- **业务说明**：系统启动时按序自检，任一步骤失败则拒绝进入运行状态
- **前置条件**：基础设施已初始化
- **后置条件**：所有检查通过后系统进入运行状态，否则输出明确错误信息

#### AlertDeduplicator

```python
class AlertDeduplicator:
    def __init__(self, dedup_window_seconds: float = 300.0) -> None: ...

    def should_send(self, alert_key: str) -> bool:
        """检查告警是否应发送（5分钟内同key不重复）"""

    def record_sent(self, alert_key: str) -> None:
        """记录告警已发送"""
```

- **业务说明**：防止告警风暴，同一告警5分钟内不重复发送
- **前置条件**：无
- **后置条件**：should_send返回False时调用方跳过发送

#### RollExecutor

```python
class RollExecutor:
    def __init__(
        self,
        exchange_api: IOKXExchangeAPI,
        order_cache: _OrderCache,
        redis_bus: Optional[RedisStateBus] = None,
    ) -> None: ...

    async def execute_roll(self, action: dict) -> RollResult:
        """执行Roll操作：平近月+开远月"""

    async def _close_near_month(self, symbol: str, quantity: float) -> OrderResult: ...
    async def _open_far_month(self, symbol: str, quantity: float, price: float) -> OrderResult: ...
```

- **业务说明**：ThetaGammaCut输出action后，RollExecutor执行实际平仓+开仓操作
- **前置条件**：action包含symbol、dte等字段
- **后置条件**：平仓成功但开仓失败时写入_OrderCache重试

#### BacktestEngine

```python
class BacktestEngine:
    def __init__(
        self,
        persistence: PersistenceStore,
        dry_run_exchange: DryRunExchange,
    ) -> None: ...

    async def run(self, start_date: str, end_date: str) -> BacktestResult:
        """运行回测：加载Parquet→L2推理→L3意图→L4模拟执行"""

    def _load_and_align_data(self, start_date: str, end_date: str) -> pl.DataFrame:
        """从Parquet加载数据，polars join_asof对齐，禁止bfill"""
```

- **业务说明**：验证策略在历史数据上的表现，检查8%回撤死亡惩罚和15%保证金截断
- **前置条件**：Parquet历史数据存在
- **后置条件**：输出BacktestResult（收益曲线、最大回撤、Sharpe Ratio、成交明细）
- **约束**：禁止使用KFold，使用ExpandingWindow

## 2.3 数据模型

### 2.3.1 设计目标

1. 支持OKX真实API的订单生命周期管理，包括提交、修改、取消、成交状态同步
2. 支持Doom Hedge的利润分配、Put选品、购买记录的完整追踪
3. 支持启动自检结果的持久化记录
4. 支持告警去重的窗口管理
5. 与存量SQLite/Parquet数据格式向后兼容，通过schema_version管理版本

### 2.3.2 模型实现

```plantuml
@startuml

class OrderResult {
    order_id: str
    symbol: str
    side: OrderSide
    order_type: str
    quantity: float
    filled_quantity: float
    price: float
    avg_fill_price: float
    status: OrderStatus
    timestamp: float
    fee: float
    okx_error_code: str
    okx_error_msg: str
}

class PositionData {
    symbol: str
    side: OrderSide
    quantity: float
    entry_price: float
    current_price: float
    unrealized_pnl: float
    delta: float
    gamma: float
    theta: float
    vega: float
    dte: float
}

class MarginCheckResult {
    passed: bool
    current_margin_ratio: float
    max_margin_ratio: float
    estimated_post_ratio: float
}

class MMPGuardResult {
    frozen: bool
    reset_attempted: bool
    reset_succeeded: bool
}

class ErrorCategory {
    SYSTEM
    REQUEST
    BUSINESS
    UNKNOWN
}

class RetryPolicy {
    max_retries: int
    backoff_delays: list[float]
    trigger_risk_check: bool
}

class DoomHedgeState {
    hedge_account_balance: float
    pending_cash: float
    held_puts: list[PutRecord]
    consecutive_purchase_failures: int
}

class PutRecord {
    symbol: str
    strike: float
    expiry: float
    delta: float
    cost: float
    purchase_time: float
}

class StartupCheckResult {
    redis_ok: CheckStepResult
    api_key_ok: CheckStepResult
    rest_ok: CheckStepResult
    ws_ok: CheckStepResult
    all_passed: bool
}

class CheckStepResult {
    step_name: str
    passed: bool
    error_message: str
    duration_ms: float
}

class RollResult {
    action: str
    close_result: OrderResult
    open_result: OrderResult
    success: bool
    retry_scheduled: bool
}

class BacktestResult {
    equity_curve: list[float]
    max_drawdown: float
    sharpe_ratio: float
    trade_log: list[dict]
    death_penalty_triggered: bool
    margin_cutoff_triggered: bool
}

OrderResult --> ErrorCategory : okx_error_code分类
DoomHedgeState *-- PutRecord
StartupCheckResult *-- CheckStepResult
RollResult --> OrderResult

@enduml
```

**对象创建和销毁策略**：
- OrderResult：每次API调用创建，成交后写入_OrderCache和PersistenceStore
- MarginCheckResult/MMPGuardResult：每次execute_order调用时创建，短期生命周期
- DoomHedgeState：DoomHedgeManager内部维护，通过get_doom_hedge_status暴露快照
- StartupCheckResult：启动时一次性创建，结果写入HealthCheck

**持久化策略**：
- OrderResult写入SQLite orders表（通过PersistenceStore.save_order）
- DoomHedgeState的held_puts写入SQLite（新增doom_hedge_puts表）
- StartupCheckResult写入审计日志
- BacktestResult写入Parquet（backtest_results表）

### 2.4 各模块增量设计详细说明

#### 2.4.1 OKX真实API集成

**签名机制**：存量OKXAdapter通过ccxt自动签名，无需手动实现HMAC SHA256。OKXWebSocketConnector已手动实现签名（`timestamp + "GET" + "/users/self/verify"`，HMAC SHA256 + Base64）。增量设计保持此分工不变。

**限流增强**：
- REST限流：存量_RateLimiter已实现20req/2s滑动窗口，无需修改
- WS限流：新增WSRateLimiter（4cmd/s），在OKXWebSocketConnector._send_json前调用acquire
- 限流触发（429响应）：新增429处理器，解析Retry-After头部，暂停当前请求队列

**错误码处理**：
- 在OKXAdapter._rate_limited_call中增加OKXErrorCodeClassifier调用
- 5xxxx错误：按RetryPolicy(max_retries=3, backoff=[1,2,4])重试
- 3xxxx错误：记录ERROR日志，不重试，返回空结果
- 1xxxx错误：发布system:alert事件，触发风控检查

**Demo Trading**：
- REST：ccxt的sandbox=True自动切换到Demo Trading端点
- WS：OKXWebSocketConnector已支持sandbox URL（wspap.okx.com）
- 统一由settings.yaml的exchange.sandbox_mode控制

**API密钥安全**：
- 存储层：EncryptedFileStore加密存储到secrets/secrets.enc
- 运行时：OKXAdapter构造时解密，解密后仅保存在实例变量中
- 日志安全：所有日志输出禁止包含API Key明文，structlog配置redact_fields=["api_key", "secret", "passphrase"]

#### 2.4.2 下单逻辑生产化

**订单提交**：
- ExecutionEngineV2.execute_order入口增加三重预检：MarginPreChecker→MMPStatusGuard→OBI判断
- 保证金预检：调用get_account_balance获取margin_ratio，若下单后预估margin_ratio > max_margin_ratio则拒绝
- MMP状态守卫：调用get_mmp_config检查frozenInterval，若冻结则自动调用reset_mmp，重置失败则拒绝订单

**订单修改**：
- 仅允许修改live状态的限价单，通过amend_order(newPx/newSz)
- 修改失败时不重试，重新获取订单状态

**订单取消**：
- 支持cancel_order（单个）和cancel_all_orders（批量，指定instType或uly）
- 取消失败时重试最多3次，仍失败则发布system:alert

**订单状态同步**：
- OrderStatusSynchronizer订阅WS orders频道
- 收到filled事件→PositionTracker.on_fill→发布execution:fill_sync到Redis
- 收到canceled事件→_OrderCache.mark_dispatched→发布execution:cancel到Redis
- 收到rejected事件→记录审计日志→发布system:alert

**MMP保护**：
- 做市模式下配置MMP参数（timeInterval、frozenInterval、qtyLimit、deltaLimit）
- MMP冻结后MMPStatusGuard自动调用reset_mmp
- reset_mmp成功后记录审计日志，继续下单
- reset_mmp失败后拒绝所有新订单，发布CRITICAL告警

**保证金检查**：
- MarginPreChecker缓存最近一次get_account_balance结果（TTL=30s）
- 下单前计算预估保证金影响：estimated_post_ratio = (used_margin + estimated_margin_impact) / total_equity
- 超过max_margin_ratio时拒绝，返回MarginCheckResult(passed=False)

#### 2.4.3 端到端集成（API Key到系统运行）

**API Key输入与存储**：
1. 交易员通过前端输入API Key三元组
2. 前端调用PUT /api/v1/config（exchange_api_keys字段）
3. API Gateway调用EncryptedFileStore.set_exchange_credentials加密存储
4. API Gateway发布system:config_updated到Redis

**启动自检**：
1. AVV2Orchestrator.run()中_init_infrastructure()后调用StartupSelfTest.run_all_checks()
2. 5步自检按序执行，任一失败则拒绝进入运行状态
3. Redis不可用时自动降级到_InMemoryFallback，标记degraded
4. API Key缺失时拒绝实盘模式，仅允许DryRun
5. OKX REST/WS不可用时进入降级模式（仅数据采集，不下单）

**L4守护进程实现**：
1. 替换_l4_daemon_entry空壳
2. 在子进程中：创建独立Redis连接→创建OKXAdapter→创建ExecutionEngineV2→订阅strategy:intent
3. 收到strategy:intent后调用execute_order
4. 启动ThetaGammaCut守护循环（每check_interval_seconds检查一次）
5. 启动DoomHedge每日重试循环
6. 启动OrderStatusSynchronizer

**DryRun模式**：
- sandbox_mode=True或dry_run=True时，ExecutionEngineV2使用DryRunExchange
- DryRunExchange在内存中撮合，不发送真实请求到OKX
- 所有订单状态在内存中管理，重启后丢失

#### 2.4.4 Doom Hedge完整执行

**利润分配**：
- 每次做市利润产生后，DoomHedgeManager.process_profit_allocation被调用
- 分配比例：random(allocation_rate_min, allocation_rate_max) = random(5%, 10%)
- 通过OKXAdapter.transfer_between_accounts将USDT从main账户转入hedge子账户
- 转账成功后更新hedge_account_balance和pending_cash

**Put选品**：
- 调用OKXAdapter.get_option_chain("BTC-USD")获取期权链
- 筛选条件：option_type=put、|delta|<=0.02、DTE>=180天、ask>0、volume>=1
- 按|delta|升序排序，取delta最小的合约

**Put购买**：
- 使用pending_cash通过submit_limit_order购买（side=BUY, price=ask）
- 成交后held_puts增加一条PutRecord，pending_cash减少
- 失败后consecutive_purchase_failures++，次日重试
- 连续failure_alert_days（7天）失败时发布CRITICAL告警

**should_activate触发**：
- L4守护进程从Redis订阅hmm:regime
- 当regime=panic且|net_delta| > max_portfolio_delta * 0.8时，立即执行Put购买
- 不受利润分配周期限制

#### 2.4.5 数据持久化

**SQLite写入**：
- 保持WAL模式+线程锁
- 新增doom_hedge_puts表：id, symbol, strike, delta, cost, purchase_time, schema_version
- 新增startup_checks表：id, timestamp, step_name, passed, error_message, duration_ms
- 所有写入使用tempfile+os.replace原子操作

**Parquet归档**：
- 切换为polars写入，使用pl.DataFrame.write_parquet
- 同日数据去重：pl.concat([existing, new]).unique()
- 禁止bfill：显式检查写入前DataFrame无bfill操作
- 文件名格式：{table_name}_{YYYYMMDD}.parquet

**审计日志**：
- 改为原子写入：先写tempfile，再os.replace
- 按天轮转：audit_{YYYYMMDD}.jsonl
- 超期压缩：audit_retention_days后gzip归档

**数据保留**：
- cleanup_expired_data删除超期SQLite记录和Parquet文件
- schema_version字段用于版本管理，新版本读取旧数据时兼容

#### 2.4.6 配置热加载端到端

**RL参数热加载**：
1. API Gateway POST /api/v1/config/rl → tempfile原子写入rl_params.json → Redis publish system:reload
2. Orchestrator订阅system:reload → ParamHotLoader.force_reload() → ParameterMoat.enforce() → RLOptimizer.set_current_params()
3. 5秒内生效

**系统配置热加载**：
1. API Gateway PUT /api/v1/config → 更新_live_config → Redis publish system:config_updated
2. 各订阅方收到事件后更新内存配置
3. 不影响正在执行的订单（新配置在下一轮生效）

**Kill Switch**：
1. API Gateway POST /api/v1/kill-switch → Redis publish system:kill_switch
2. Orchestrator订阅system:kill_switch → cancel_all_orders → 停止所有策略循环 → 系统进入安全模式
3. 安全模式下仅允许查询操作，禁止新开仓

**Orchestrator订阅增强**：
- 新增_system_subscriber协程，订阅system:reload、system:config_updated、system:kill_switch三个频道
- system:reload → ParamHotLoader.force_reload()
- system:kill_switch → _shutdown()
- system:config_updated → 更新_live_settings

#### 2.4.7 监控告警

**指标暴露**：
- /metrics端点输出Prometheus格式指标
- 新增指标：
  - avv_order_latency_seconds（histogram）：订单提交到OKX响应的延迟
  - avv_fill_slippage_bps（gauge）：成交滑点（basis points）
  - avv_obi_value（gauge）：当前OBI值
  - avv_risk_trigger_total（counter）：风控触发计数（按类型标签：margin/mmp/delta/vega）
  - avv_api_call_total（counter）：API调用计数（按端点标签）
  - avv_api_error_total（counter）：API错误计数（按错误码标签）
  - avv_doom_hedge_failures（gauge）：Doom Hedge连续失败天数
  - avv_margin_ratio（gauge）：当前保证金率
  - avv_portfolio_delta（gauge）：组合Delta

**告警规则**：
- 保证金率>12% → WARNING
- 组合Delta>0.25 → WARNING
- Doom Hedge连续失败>=3天 → WARNING
- OKX API错误率>10% → WARNING
- 订单延迟>1s → WARNING
- 保证金率>15% → CRITICAL
- Doom Hedge连续失败>=7天 → CRITICAL

**告警去重**：
- AlertDeduplicator基于alert_key+5min窗口去重
- alert_key格式：{alert_type}:{detail}（如"margin:0.13"）
- 5分钟内同一alert_key只发送一次

**健康检查增强**：
- /api/v1/health返回各模块状态（healthy/degraded/down/critical）
- 新增exchange_api状态：auth_failed/unavailable/healthy
- 新增ws_api状态：disconnected/connecting/healthy

#### 2.4.8 回测验证

**历史数据加载**：
- 从Parquet文件加载，使用polars的join_asof进行多表对齐
- 禁止bfill填充缺失值，NaN保留
- 数据缺失时段跳过并记录

**回测执行**：
- 模拟完整L1→L2→L3→L4链路
- L1：从Parquet读取行情数据
- L2：HMMEngine逐行推理regime
- L3：IntentGenerator生成交易意图
- L4：DryRunExchange模拟撮合
- 记录每笔交易的成交价、滑点、手续费

**红线验证**：
- 8%回撤死亡惩罚：回测中组合回撤达8%时，RL惩罚值=-100
- 15%保证金截断：保证金率超15%时强制平仓至安全水位
- 禁止KFold：使用ExpandingWindow交叉验证

**回测输出**：
- 收益曲线、最大回撤、Sharpe Ratio
- 成交明细（每笔交易的symbol, side, price, quantity, slippage, fee）
- 死亡惩罚触发点标注
- 保证金截断触发点标注

#### 2.4.9 E2E测试设计

**E2E测试覆盖**：
- 完整链路：L1数据获取→L2 HMM推理→L3意图生成→L4执行下单→Redis状态发布→持久化写入
- 验证各层输出正确性
- 验证Redis消息传递正常
- 验证SQLite记录完整

**OKX Mock**：
- MockOKXAdapter实现IOKXExchangeAPI接口
- 所有REST方法返回预设数据
- WS方法使用asyncio.Queue模拟推送
- 不发送真实请求到OKX

**Demo Trading集成测试**：
- 使用OKX Demo Trading环境
- 配置Demo Trading API Key
- 验证真实API签名和下单流程
- 测试后清理Demo环境订单

**E2E测试场景**：
1. 正常下单流程：strategy:intent→OBI判断→PeggedSOR→成交→PositionTracker更新
2. Sniper模式触发：OBI<-0.8→市价单→成交
3. 保证金超限拒绝：margin_ratio>15%→订单被拒绝
4. MMP冻结→自动重置→继续下单
5. Kill Switch→所有挂单取消→系统安全模式
6. Doom Hedge利润分配→转账→Put购买
7. ThetaGammaCut触发→Roll操作
8. 配置热加载→参数更新→下一轮生效
9. WS断线→重连→状态同步
10. Redis不可用→内存降级→恢复后自动重连