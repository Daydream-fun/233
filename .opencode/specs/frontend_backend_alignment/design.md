# 一、需求与存量功能关系分析

## 1.1 需求功能与存量功能对比

### 1.1.1 已实现功能

| 需求功能 | 存量功能 | 代码位置 | 匹配度 |
|---------|---------|---------|--------|
| JWT认证后端 | AuthService完整生命周期：register_user/authenticate/validate_token/refresh_access_token/revoke_token/change_password | `src/infrastructure/auth.py:38-196` | 100% |
| API Gateway JWT中间件 | auth_and_rate_limit_middleware校验Bearer token，_PUBLIC_PATHS白名单放行 | `src/infrastructure/api_gateway.py:808-845` | 75% |
| 登录/刷新/登出/改密端点 | POST /auth/login、POST /auth/refresh、POST /auth/logout、POST /auth/change-password | `src/infrastructure/api_gateway.py:744-799` | 100% |
| 前端统一API客户端 | client.ts request函数注入Authorization header、401自动refresh、ErrorCodeMapper映射 | `frontend/src/api/client.ts:39-89` | 100% |
| 前端AuthStore | useAuthStore管理accessToken/refreshToken/mustChangePassword | `frontend/src/stores/authStore.ts:1-21` | 75% |
| 前端WS连接管理器 | WsConnectionManager实现connect/subscribe/disconnect/指数退避重连，前缀匹配channel | `frontend/src/api/websocket.ts:7-81` | 75% |
| 前端路由与认证守卫 | App.tsx包含/login、/onboarding、AuthGuard、ErrorBoundary、CriticalAlertModal | `frontend/src/App.tsx:1-39` | 100% |
| API Key加密存储 | EncryptedFileStore + set_exchange_credentials/get_exchange_credentials | `src/infrastructure/secret_store.py` | 100% |
| API Key验证端点 | POST /api/v1/config/verify-keys调用OKXAdapter验证 | `src/infrastructure/api_gateway.py:653-673` | 100% |
| API Key状态端点 | GET /api/v1/config/keys-status返回configured/verified/exchange | `src/infrastructure/api_gateway.py:676-686` | 100% |
| Onboarding页面 | OnboardingPage 3步引导（Welcome/API Config/System Check）+ verifyKeys调用 | `frontend/src/pages/onboarding/OnboardingPage.tsx:1-194` | 75% |
| AddExchangeKeyModal | API Key三元组输入 + verifyKeys + updateConfig | `frontend/src/components/shared/AddExchangeKeyModal.tsx:1-80` | 75% |
| 审计日志端点 | GET /api/v1/audit/logs + GET /api/v1/audit/logs/export | `src/infrastructure/api_gateway.py:689-723` | 100% |
| 审计日志页面 | AuditLogPage展示日志表格 + EXPORT按钮 | `frontend/src/pages/audit/AuditLogPage.tsx:1-123` | 50% |
| Redis消息总线 | RedisStateBus + _InMemoryFallback，publish/subscribe/get，VALID_PREFIXES约束 | `src/infrastructure/redis_bus.py:1-234` | 100% |
| API Gateway Redis监听 | _redis_listener订阅REDIS_CHANNELS并广播到WS | `src/infrastructure/api_gateway.py:220-266` | 50% |
| RL参数端点 | GET /api/v1/config/rl + POST /api/v1/config/rl + POST /api/v1/rl/params | `src/infrastructure/api_gateway.py:546-605,639-641` | 100% |
| Risk Config端点 | GET /api/v1/config/risk返回strategy/execution/doom_hedge/rl配置 | `src/infrastructure/api_gateway.py:608-622` | 100% |
| 系统启动端点 | POST /api/v1/start发布system:start信号到Redis | `src/infrastructure/api_gateway.py:529-543` | 100% |
| 持仓端点 | GET /api/v1/positions从Redis读取execution:positions | `src/infrastructure/api_gateway.py:480-499` | 100% |
| Health Check端点 | GET /api/v1/health返回Redis连接状态 | `src/infrastructure/api_gateway.py:314-323` | 100% |
| 策略切换端点 | POST /api/v1/strategy/toggle | `src/infrastructure/api_gateway.py:644-650` | 100% |
| 前端AlertStore | useAlertStore实现CRITICAL/WARNING/INFO分类 + criticalModal + acknowledge | `frontend/src/stores/alertStore.ts:1-60` | 100% |
| 前端WS Store订阅 | initWsSubscriptions绑定hmm:/strategy:/rl:/nlp:/ob:/system:频道到Store | `frontend/src/stores/index.ts:128-156` | 75% |
| PricingPage | 策略定价页面UI框架（DataGrid + Greeks Summary + IV Surface） | `frontend/src/pages/pricing/PricingPage.tsx:1-66` | 25% |
| SystemSettings | 系统配置页面（网络/Exchange API Keys/终端偏好/系统信息） | `frontend/src/pages/system-settings/SystemSettings.tsx:1-150` | 75% |

### 1.1.2 需要扩展的功能

| 需求功能 | 存量功能 | 差异说明 | 扩展方向 |
|---------|---------|---------|---------|
| ALIGN-P0-01: RlParams字段名对齐 | 前端RlParams.hmm_smoothing/kama_sensitivity vs 后端RlConfigUpdate.hmm_smoothing_coefficient/kama_efficiency_sensitivity | 前端发送hmm_smoothing后端RlConfigUpdate无此字段，Pydantic exclude_none=True后该字段被忽略，参数更新静默失败；前端多余profit_take_threshold/obi_sniper_threshold，后端多余soft_update_tau/prior_strength_alpha | 1. 前端RlParams接口字段名改为与后端一致<br>2. 前端新增soft_update_tau/prior_strength_alpha字段<br>3. 前端删除profit_take_threshold/obi_sniper_threshold或后端新增对应字段<br>4. initWsSubscriptions中rl:频道的hmm_smoothing判断改为hmm_smoothing_coefficient |
| ALIGN-P0-02: Redis psubscribe模式 | _redis_listener使用subscribe订阅精确频道名（ch.rstrip(":")后为"hmm"等），但后端L1-L5发布到hmm:regime、ob:BTC-USD等子频道 | subscribe("hmm")仅匹配channel="hmm"的精确消息，hmm:regime等子频道消息全部丢失；前端wsManager.subscribe("hmm:")使用前缀匹配，但Gateway未转发子频道消息 | 1. _redis_listener改用psubscribe("hmm:*")模式订阅<br>2. 解析psubscribe消息的pattern字段<br>3. broadcast时保留完整channel名（如hmm:regime） |
| ALIGN-P0-03: AuditLogPage统一客户端 | AuditLogPage.tsx第115-123行定义独立request函数，绕过client.ts | 独立request函数：1.无401自动refresh逻辑；2.无ErrorCodeMapper映射；3.错误直接throw Error("HTTP ${status}")无中文提示；4.动态import authStore而非使用已注入的token | 1. 删除AuditLogPage独立request函数<br>2. fetchLogs改用api.getAuditLogs()<br>3. handleExport改用api.exportAuditLogs() |
| ALIGN-P0-04: exchange_api_keys语义对齐 | 后端_live_config.exchange_api_keys为Dict[str,str]但update_config中提取{api_key,secret,passphrase}结构；前端SystemSettings遍历exchange_api_keys展示exchange→key映射 | 后端ConfigUpdateRequest.exchange_api_keys: Optional[Dict[str,str]]，但update_config内部按{api_key,secret,passphrase}结构解析；前端Object.entries展示会将"api_key"显示为交易所名称；AddExchangeKeyModal发送{api_key,secret,passphrase}作为exchange_api_keys | 1. 后端exchange_api_keys改为结构化格式{okx:{configured:bool,verified:bool}}<br>2. GET /config返回格式化的exchange状态<br>3. PUT /config的exchange_api_keys改为接收{exchange:string,api_key:string,secret:string,passphrase:string}<br>4. 前端SystemSettings适配新格式 |
| ALIGN-P0-05: Auth中间件强制认证 | auth_and_rate_limit_middleware仅验证有Bearer token的请求，无token时直接放行到call_next | 中间件逻辑：if auth_header.startswith("Bearer ") → 验证token → 无效返回401；无Bearer header → 跳过验证直接放行。导致未登录用户可访问所有非PUBLIC_PATHS端点 | 1. 中间件增加else分支：无Bearer header时返回401 JSONResponse<br>2. 前端client.ts request函数在token为null时仍注入Authorization（但值为空不应发生，因AuthGuard保证已登录） |
| ALIGN-P1-01: AuthStore role字段 | 后端_TokenEntry.scope="full"硬编码，login响应无role字段；前端AuthStore无role字段 | 后端authenticate返回AuthToken无role信息；前端AuthState仅管理token，无RBAC能力 | 1. 后端_TokenEntry新增role字段（默认"admin"）<br>2. login响应新增role字段<br>3. 前端AuthStore新增role状态<br>4. 前端LoginResponse新增role字段 |
| ALIGN-P1-02: PricingPage数据绑定 | PricingPage DataGrid data={[]}硬编码，Greeks Summary显示"—"占位符 | 页面无useEffect获取数据，无loading/error状态，所有数据为静态占位 | 1. 新增useEffect调用api.getOptionChain()和api.getGreeks()<br>2. DataGrid绑定真实数据<br>3. Greeks Summary绑定真实Greeks值<br>4. 新增loading/error状态 |
| ALIGN-P1-04: Onboarding调用start | OnboardingPage Step 3仅调用api.getStatus()检查状态，点击START直接navigate("/") | client.ts无startSystem方法；OnboardingPage handleNext在最后一步直接跳转，未触发系统启动 | 1. client.ts新增startSystem()方法调用POST /start<br>2. OnboardingPage Step 3点击START时先调用api.startSystem()再跳转 |
| ALIGN-P1-06: WS JWT认证 | WS /ws端点无认证，直接ws.accept()；前端WsConnectionManager连接时不传递token | 任何人可连接ws://host/ws获取实时交易数据；ws.onopen无token验证 | 1. 后端WS端点增加JWT验证（query参数方式：ws://host/ws?token=xxx）<br>2. 前端WS连接URL附加token参数<br>3. 后端验证失败关闭连接返回4401 |
| ALIGN-P1-07: StrategyStore数据源 | _strategy_agents硬编码在api_gateway.py中，无REST端点获取；前端StrategyStore.agents初始为空 | Command Center的Active Agents区域始终显示"No agents loaded" | 1. 后端新增GET /api/v1/strategy/agents端点<br>2. client.ts新增getStrategyAgents()方法<br>3. AppShell初始化时调用填充Store |
| ALIGN-P2-01: OrderSide枚举对齐 | 后端OrderSide.BUY="buy"/SELL="sell"；前端ExecutionEntry.side:"BUY"/"SEL" | 大小写不一致+缩写不同，前端条件判断e.side==="BUY"不匹配"buy" | 1. 前端ExecutionEntry.side改为"buy"/"sell"匹配后端<br>2. ActivityLog中side显示逻辑适配 |
| ALIGN-P2-02: LogEntry level枚举对齐 | 前端LogEntry.level:"INFO"/"WARN"/"CRIT"/"DEBUG"；AlertStore.AlertLevel:"CRITICAL"/"WARNING"/"INFO" | LogEntry使用缩写，AlertStore使用全称，条件判断可能失效 | 1. LogEntry.level改为"INFO"/"WARNING"/"CRITICAL"/"DEBUG"<br>2. AuditLogPage中level显示逻辑适配 |
| ALIGN-P2-03: HmmState.confidence类型 | 后端RegimeOutput.confidence为float；前端HmmState.confidence为Record<string,number> | API Gateway get_hmm_state返回confidence:payload.get("confidence",{})，当后端返回float时前端收到number而非Record | 1. 前端HmmState.confidence改为number类型<br>2. 或后端get_hmm_state将float包装为字典 |
| ALIGN-P2-04: PositionData TS接口 | 后端PositionData有明确字段定义；前端api.getPositions()返回any[] | 前端无类型安全保证，字段名拼写错误无法编译期发现 | 1. types/index.ts新增PositionData接口<br>2. api.getPositions()返回PositionData[] |
| ALIGN-P2-05: RlParams字段集对称 | 前端多余profit_take_threshold/obi_sniper_threshold；后端多余soft_update_tau/prior_strength_alpha | 前端发送的字段后端不处理，后端有的字段前端不展示 | 1. 前端删除profit_take_threshold/obi_sniper_threshold<br>2. 前端新增soft_update_tau/prior_strength_alpha<br>3. 与P0-01合并修复 |
| ALIGN-P2-06: StartupCheckDisplay副作用 | OnboardingPage.tsx第169行useState(() => {api.getStatus().then(...)}) | React Strict Mode下可能执行两次，语义不正确 | 1. 改用useEffect初始化 |

### 1.1.3 需要新增的功能或接口

**后端API新增**
- GET /api/v1/strategy/agents：返回策略代理列表（从_strategy_agents读取）
- WS /ws JWT认证：query参数token验证

**后端API修改**
- PUT /api/v1/config的exchange_api_keys字段：从Dict[str,str]改为ExchangeKeysUpdate结构
- GET /api/v1/config的exchange_api_keys返回：从Dict[str,str]改为{okx:{configured:bool,verified:bool}}格式
- auth_and_rate_limit_middleware：增加无Bearer header时返回401逻辑
- _redis_listener：从subscribe改为psubscribe模式
- POST /api/v1/auth/login响应：新增role字段
- WS /ws端点：增加JWT验证

**前端类型新增**
- PositionData接口：与后端PositionData字段对齐
- ExchangeKeyStatus接口：{configured:boolean,verified:boolean}
- AuditLogEntry接口：从AuditLogPage局部定义提升到types/index.ts

**前端API方法新增**
- api.startSystem()：调用POST /api/v1/start
- api.getStrategyAgents()：调用GET /api/v1/strategy/agents
- api.getRiskConfig()：调用GET /api/v1/config/risk
- api.getHealth()：调用GET /api/v1/health

**前端组件新增**
- PositionsSection组件：嵌入HudDashboard展示持仓数据
- RiskConfigSection组件：嵌入SystemSettings展示风控配置

**前端类型修改**
- RlParams接口：字段名对齐后端
- ExecutionEntry.side：枚举值对齐后端
- LogEntry.level：枚举值对齐AlertStore
- HmmState.confidence：类型改为number
- SystemConfig.exchange_api_keys：类型改为Record<string,ExchangeKeyStatus>
- api.getPositions()：返回类型从any[]改为PositionData[]

## 1.2 存量功能详细分析

### API Gateway auth_and_rate_limit_middleware

**接口契约**：FastAPI HTTP中间件，拦截所有请求。_PUBLIC_PATHS（/health, /auth/login, /auth/refresh, /metrics, /docs, /openapi.json, /redoc）白名单放行。有Bearer token时验证有效性，无效返回401 JSONResponse。IP限流120req/min。

**业务规则**：当前逻辑为"有Bearer header则验证，无则放行"。这意味着未携带Authorization的请求会直接通过中间件到达端点处理函数。限流逻辑在认证之后执行。

**扩展点**：需在"无Bearer header"分支增加401返回逻辑。需注意PUBLIC_PATHS中的端点仍需放行。限流逻辑应在认证之后、路由之前执行。

**约束**：中间件返回401时必须使用JSONResponse格式{code, message, detail}，与unified_http_exception_handler保持一致。不可使用HTTPException，因为中间件返回的HTTPException不会被exception_handler捕获。

### API Gateway _redis_listener

**接口契约**：asyncio.Task协程，订阅REDIS_CHANNELS=("ob:","hmm:","strategy:","rl:","nlp:","system:")对应的频道，收到消息后通过manager.broadcast转发到WS客户端。

**业务规则**：当前使用subscribe精确订阅，channels = [ch.rstrip(":") for ch in REDIS_CHANNELS]，即订阅"ob"/"hmm"/"strategy"等精确频道名。但后端L1-L5发布到hmm:regime、ob:BTC-USD等子频道，subscribe精确匹配无法接收子频道消息。

**扩展点**：需改用psubscribe模式订阅"hmm:*"/"ob:*"等模式频道。psubscribe消息的type为"pmessage"，包含pattern字段。需解析pattern和channel字段，broadcast时使用完整channel名。

**约束**：psubscribe模式的消息格式与subscribe不同，type为"pmessage"而非"message"，需修改消息类型判断条件。psubscribe不影响消息传递延迟（Redis Pub/Sub的pattern匹配在服务端完成）。

### 前端RlParams类型

**接口契约**：TypeScript接口定义在types/index.ts第33-41行，字段为hmm_smoothing/kama_sensitivity/iv_delta_slope/max_margin_ratio/max_delta_abs/profit_take_threshold/obi_sniper_threshold。

**业务规则**：前端CommandCenter通过api.updateRlParams(params)发送POST /api/v1/rl/params请求，请求体JSON字段名必须与后端RlConfigUpdate字段名完全一致。当前hmm_smoothing→后端无此字段→Pydantic exclude_none=True后该字段被忽略→参数更新静默失败。

**扩展点**：字段名必须与后端RlConfigUpdate对齐：hmm_smoothing_coefficient/kama_efficiency_sensitivity。新增soft_update_tau/prior_strength_alpha。删除profit_take_threshold/obi_sniper_threshold（后端RlConfigUpdate无此字段）。

**约束**：修改前端字段名后，initWsSubscriptions中rl:频道的判断条件`d.hmm_smoothing !== undefined`需同步改为`d.hmm_smoothing_coefficient !== undefined`。CommandCenter的参数表单字段名需同步更新。

### 前端AuditLogPage

**接口契约**：页面组件，展示审计日志表格。定义了局部AuditLogEntry接口和独立request函数（第115-123行）。

**业务规则**：独立request函数从authStore动态import获取token，构造headers，直接fetch调用。无401自动refresh逻辑，错误直接throw Error("HTTP ${status}")。fetchLogs在useEffect中调用，handleExport调用/audit/logs/export。

**扩展点**：需删除独立request函数，改用api.getAuditLogs()和api.exportAuditLogs()。AuditLogEntry接口提升到types/index.ts。handleExport的Blob下载逻辑保留但改用api调用。

**约束**：api.getAuditLogs已支持params参数（start_ts/end_ts/module），与后端query_audit_logs的start_ts/end_ts/module/limit参数对齐。api.exportAuditLogs已定义。

### 前端SystemConfig.exchange_api_keys

**接口契约**：SystemConfig.exchange_api_keys: Record<string, string>，前端视为exchange→key的映射关系。

**业务规则**：SystemSettings第67行Object.entries(localConfig.exchange_api_keys).map(([exchange, key]) => ...)遍历展示交易所名称和密钥值。AddExchangeKeyModal第31-33行发送{exchange_api_keys: {api_key, secret, passphrase}}。后端ConfigUpdateRequest.exchange_api_keys: Optional[Dict[str, str]]，但update_config内部按{api_key, secret, passphrase}结构解析。

**扩展点**：后端exchange_api_keys需改为结构化格式。GET /config返回{exchange_api_keys: {okx: {configured: true, verified: true}}}。PUT /config接收ExchangeKeysUpdate{exchange, api_key, secret, passphrase}。前端SystemConfig.exchange_api_keys类型改为Record<string, ExchangeKeyStatus>。SystemSettings展示逻辑适配新格式。

**约束**：后端update_config中exchange_api_keys处理逻辑需重构，将EncryptedFileStore操作与配置返回格式解耦。前端AddExchangeKeyModal发送格式需与后端新格式对齐。

### 前端WsConnectionManager

**接口契约**：WebSocket连接管理器，connect()建立连接，subscribe(channel, handler)注册前缀匹配处理器，disconnect()关闭连接。指数退避重连（maxReconnect=10）。

**业务规则**：onmessage中解析{channel, payload}，对handlers进行前缀匹配channel.startsWith(prefix)。onclose触发attemptReconnect。当前连接URL为ws://host/ws，无token传递。

**扩展点**：connect()需从AuthStore获取accessToken，附加到WS URL的query参数：ws://host/ws?token=xxx。onclose需区分正常关闭和认证失败（4401），认证失败时不重连。

**约束**：WS JWT认证通过query参数传递是WebSocket标准做法（无法在握手阶段设置自定义header）。后端需在websocket_endpoint中从query参数提取token并验证。

### 后端_TokenEntry

**接口契约**：dataclass，字段username/token_hash/expires_at/scope="full"。

**业务规则**：scope字段当前硬编码为"full"，所有认证用户权限相同。authenticate方法创建_TokenEntry时未设置role信息。

**扩展点**：新增role字段（默认"admin"），authenticate返回AuthToken需包含role信息。register_user需支持role参数。login端点响应需新增role字段。

**约束**：当前仅支持单用户场景，role扩展需保持向后兼容。_TokenEntry是内部数据类，修改不影响API契约。login响应新增role字段是API变更，需同步更新前端LoginResponse接口。

# 二、增量设计方案

## 2.1 实现模型

### 2.1.1 上下文视图

```plantuml
@startuml
left to right direction

actor "前端用户" as user
actor "恶意用户" as attacker

rectangle "前端" as fe {
    component "client.ts\n(统一API客户端)" as api
    component "WsConnectionManager\n(WS连接管理)" as ws
    component "AuthStore\n(Zustand)" as auth
    component "PricingPage" as pricing
    component "AuditLogPage" as audit
    component "OnboardingPage" as onboarding
    component "SystemSettings" as settings
    component "HudDashboard" as hud
}

rectangle "API Gateway\n(FastAPI)" as gw {
    component "auth_and_rate_limit_middleware\n(JWT+限流)" as middleware
    component "_redis_listener\n(Redis→WS转发)" as listener
    component "websocket_endpoint\n(WS端点)" as ws_ep
    component "REST端点\n(28个)" as rest
}

database "Redis Pub/Sub" as redis
database "EncryptedFileStore\n(API Key加密存储)" as secret

cloud "OKX v5 API" as okx

user --> api : REST请求
user --> ws : WS连接
api --> middleware : HTTP请求
ws --> ws_ep : WebSocket连接
middleware --> rest : 认证通过
listener --> ws_ep : Redis消息转发
rest --> redis : 读写数据
rest --> secret : API Key存储
rest --> okx : Key验证
attacker ..> ws_ep : 未认证连接(需拒绝)

@enduml
```

### 2.1.2 服务/组件总体架构

```plantuml
@startuml

package "后端修复" as be_fix {
    component [P0-02: psubscribe\n模式订阅] as psub
    component [P0-05: 强制认证\n中间件] as auth_mw
    component [P1-06: WS JWT\n认证] as ws_jwt
    component [P0-04: exchange_api_keys\n结构化] as keys_fmt
    component [P1-01: login响应\n增加role] as role
    component [P1-07: strategy/agents\n端点] as agents_ep
}

package "前端修复" as fe_fix {
    component [P0-01: RlParams\n字段名对齐] as rl_fix
    component [P0-03: AuditLogPage\n统一客户端] as audit_fix
    component [P1-02: PricingPage\n数据绑定] as pricing_fix
    component [P1-04: Onboarding\n调用start] as start_fix
    component [P1-05: Positions\n展示组件] as pos_fix
    component [P1-08: Health\n状态展示] as health_fix
    component [P2: 枚举/类型\n统一] as enum_fix
}

psub --> auth_mw : 共享Redis连接
ws_jwt --> auth_mw : 复用AuthService
keys_fmt --> role : 共享login响应格式
rl_fix --> enum_fix : 共享types/index.ts
audit_fix --> pricing_fix : 共享client.ts

@enduml
```

### 2.1.3 实现设计文档

#### P0-02: Redis psubscribe模式修复流程

```plantuml
@startuml
start

:修改REDIS_CHANNELS为模式格式;
note right: REDIS_CHANNELS = ("ob:*", "hmm:*", "strategy:*", "rl:*", "nlp:*", "system:*")

:修改_redis_listener;
:使用psubscribe替代subscribe;

:修改消息类型判断;
note right
  subscribe: type == "message"
  psubscribe: type == "pmessage"
end note

:解析channel字段;
note right: pmessage消息包含pattern和channel两个字段，channel为实际发布频道名（如hmm:regime）

:broadcast时使用完整channel名;
note right: manager.broadcast({"channel": "hmm:regime", "payload": payload})

stop
@enduml
```

#### P0-05: Auth中间件强制认证流程

```plantuml
@startuml
start

:接收HTTP请求;
:检查path是否在_PUBLIC_PATHS;

if (path in PUBLIC_PATHS?) then (是)
    :放行请求;
    stop
else (否)
endif

:检查Authorization header;

if (有Bearer header?) then (是)
    :提取token;
    :validate_token(token);
    if (token有效?) then (是)
        :放行请求;
        stop
    else (否)
        :返回401 JSONResponse;
        note right: {code:"TOKEN_EXPIRED", message:"登录已过期", detail:"Invalid or expired token"}
        stop
    endif
else (否)
    :返回401 JSONResponse;
    note right: {code:"AUTH_REQUIRED", message:"请先登录", detail:"Authorization header required"}
    stop
endif

@enduml
```

#### P1-06: WS JWT认证流程

```plantuml
@startuml
start

:前端发起WS连接;
note right: ws://host/ws?token=xxx

:后端websocket_endpoint接收连接;

:从query参数提取token;
:validate_token(token);

if (token有效?) then (是)
    :ws.accept();
    :加入ConnectionManager;
    :正常通信;
    stop
else (否)
    :ws.accept()后立即ws.close(4401);
    note right: 4401 = 自定义认证失败码
    stop
endif

@enduml
```

## 2.2 接口设计

### 2.2.1 总体设计

接口变更分为4类：后端新增端点、后端修改端点、前端新增API方法、前端类型修改。

| 接口分类 | 变更类型 | 稳定性 | 关联P0/P1 |
|---------|---------|--------|-----------|
| GET /api/v1/strategy/agents | 新增 | 稳定 | P1-07 |
| POST /api/v1/auth/login响应 | 修改（新增role字段） | 稳定 | P1-01 |
| PUT /api/v1/config | 修改（exchange_api_keys格式） | 稳定 | P0-04 |
| GET /api/v1/config | 修改（exchange_api_keys返回格式） | 稳定 | P0-04 |
| WS /ws | 修改（新增JWT认证） | 稳定 | P1-06 |
| auth_and_rate_limit_middleware | 修改（强制认证） | 稳定 | P0-05 |
| _redis_listener | 修改（psubscribe模式） | 稳定 | P0-02 |
| api.startSystem() | 前端新增 | 稳定 | P1-04 |
| api.getStrategyAgents() | 前端新增 | 稳定 | P1-07 |
| api.getRiskConfig() | 前端新增 | 稳定 | P1-03 |
| api.getHealth() | 前端新增 | 稳定 | P1-08 |
| RlParams接口 | 前端修改 | 稳定 | P0-01/P2-05 |
| ExecutionEntry.side | 前端修改 | 稳定 | P2-01 |
| LogEntry.level | 前端修改 | 稳定 | P2-02 |
| HmmState.confidence | 前端修改 | 稳定 | P2-03 |
| PositionData接口 | 前端新增 | 稳定 | P2-04 |
| ExchangeKeyStatus接口 | 前端新增 | 稳定 | P0-04 |
| AuditLogEntry接口 | 前端新增（从局部提升） | 稳定 | P0-03 |

### 2.2.2 接口清单

#### GET /api/v1/strategy/agents

```
GET /api/v1/strategy/agents
Response 200: StrategyAgent[]
```

**业务说明**：返回当前系统配置的策略代理列表，供前端CommandCenter展示Active Agents。

**前置条件**：已认证（Bearer token有效）。

**后置条件**：无状态变更。

**异常映射**：401 TOKEN_EXPIRED / 429 RATE_LIMITED。

**调用示例**：
```typescript
const agents = await api.getStrategyAgents();
useStrategyStore.getState().setAgents(agents);
```

#### POST /api/v1/auth/login 响应变更

```
POST /api/v1/auth/login
Request: {username: string, password: string}
Response 200: {access_token: string, refresh_token: string, token_type: string, expires_in: number, must_change_password: boolean, role: string}
```

**业务说明**：login响应新增role字段，值来自_TokenEntry.role，默认"admin"。

**前置条件**：无。

**后置条件**：前端AuthStore存储role。

**异常映射**：401 INVALID_CREDENTIALS。

**调用示例**：
```typescript
const res = await api.login(username, password);
useAuthStore.getState().setTokens(res.access_token, res.refresh_token, res.must_change_password);
useAuthStore.getState().setRole(res.role);
```

#### PUT /api/v1/config exchange_api_keys格式变更

```
PUT /api/v1/config
Request: {exchange_api_keys: {exchange: string, api_key: string, secret: string, passphrase: string}, ...}
Response 200: {exchange_api_keys: {okx: {configured: boolean, verified: boolean}}, ...}
```

**业务说明**：exchange_api_keys从Dict[str,str]改为结构化格式。PUT请求接收{exchange, api_key, secret, passphrase}，后端调用EncryptedFileStore存储。GET请求返回{okx: {configured: true, verified: true}}格式。

**前置条件**：已认证。

**后置条件**：API Key加密存储到EncryptedFileStore，_live_config.exchange_api_keys更新为状态格式。

**异常映射**：401 TOKEN_EXPIRED / 400 INVALID_KEYS_FORMAT。

**调用示例**：
```typescript
await api.updateConfig({
  exchange_api_keys: { exchange: "okx", api_key: "xxx", secret: "yyy", passphrase: "zzz" }
});
```

#### WS /ws JWT认证

```
WS /ws?token={access_token}
成功: 连接建立，接收广播消息
失败: 连接关闭(code=4401)
```

**业务说明**：WS连接需携带JWT token作为query参数。后端在ws.accept()前验证token有效性。

**前置条件**：前端AuthStore有有效accessToken。

**后置条件**：认证通过后连接加入ConnectionManager。

**异常映射**：4401 AUTH_REQUIRED / TOKEN_EXPIRED。

**调用示例**：
```typescript
const token = useAuthStore.getState().accessToken;
this.ws = new WebSocket(`${WS_BASE}?token=${token}`);
```

#### api.startSystem()

```
POST /api/v1/start
Response 200: {ok: boolean, signal: string}
```

**业务说明**：触发系统启动信号，发布system:start到Redis。

**前置条件**：已认证，API Key已配置。

**后置条件**：Orchestrator收到system:start信号启动L4。

**调用示例**：
```typescript
const result = await api.startSystem();
if (result.ok) navigate("/", { replace: true });
```

#### api.getStrategyAgents()

```
GET /api/v1/strategy/agents
Response 200: StrategyAgent[]
```

**调用示例**：
```typescript
const agents = await api.getStrategyAgents();
useStrategyStore.getState().setAgents(agents);
```

#### api.getRiskConfig()

```
GET /api/v1/config/risk
Response 200: {strategy?: object, execution?: object, doom_hedge?: object, rl?: object}
```

**调用示例**：
```typescript
const riskConfig = await api.getRiskConfig();
```

#### api.getHealth()

```
GET /api/v1/health
Response 200: {status: string, redis: string}
```

**调用示例**：
```typescript
const health = await api.getHealth();
```

## 2.3 数据模型

### 2.3.1 设计目标

1. 前端TypeScript接口与后端Python数据类字段名完全一致，消除运行时映射
2. 枚举值前后端统一，消除大小写和缩写差异
3. exchange_api_keys语义从"密钥值映射"改为"交易所状态映射"，与实际业务含义对齐
4. 消除any类型，所有API响应有明确类型定义

### 2.3.2 模型实现

#### 前端类型变更

```plantuml
@startuml

class RlParams <<修改>> {
    hmm_smoothing_coefficient: number
    kama_efficiency_sensitivity: number
    iv_delta_slope: number
    max_margin_ratio: number
    max_delta_abs: number
    soft_update_tau: number
    prior_strength_alpha: number
}

class PositionData <<新增>> {
    schema_version: string
    symbol: string
    account_type: string
    side: "buy" | "sell"
    quantity: number
    entry_price: number
    current_price: number
    unrealized_pnl: number
    delta: number
    gamma: number
    theta: number
    vega: number
    dte: number
}

class ExchangeKeyStatus <<新增>> {
    configured: boolean
    verified: boolean
}

class AuditLogEntry <<提升>> {
    timestamp: string | number
    level: string
    module: string
    message: string
    details: any
    source: string
}

class ExecutionEntry <<修改>> {
    symbol: string
    side: "buy" | "sell"
    size: number
    price: number
    obi: number
}

class LogEntry <<修改>> {
    timestamp: string
    source: string
    level: "INFO" | "WARNING" | "CRITICAL" | "DEBUG"
    payload: string
}

class HmmState <<修改>> {
    probabilities: Record<string, number>
    current_regime: string
    confidence: number
    timestamp: number
}

class SystemConfig <<修改>> {
    redis_host: string
    redis_port: number
    redis_password: string | null
    exchange_api_keys: Record<string, ExchangeKeyStatus>
    data_density: "high" | "normal"
    contrast_level: "deep" | "dim"
    audio_alerts: boolean
}

RlParams -right-.. PositionData : 同文件types/index.ts
SystemConfig *-right- ExchangeKeyStatus : 组合

@enduml
```

#### 后端模型变更

```plantuml
@startuml

class _TokenEntry <<修改>> {
    username: str
    token_hash: str
    expires_at: float
    scope: str = "full"
    role: str = "admin"
}

class AuthToken <<修改>> {
    access_token: str
    refresh_token: str
    token_type: str
    expires_in: int
    must_change_password: bool
    role: str = "admin"
}

class ExchangeKeysUpdate <<新增>> {
    exchange: str
    api_key: str
    secret: str
    passphrase: str
}

class ConfigUpdateRequest <<修改>> {
    redis_host: Optional[str]
    redis_port: Optional[int]
    redis_password: Optional[str]
    exchange_api_keys: Optional[ExchangeKeysUpdate]
    data_density: Optional[str]
    contrast_level: Optional[str]
    audio_alerts: Optional[bool]
}

_TokenEntry -right-.. AuthToken : authenticate创建
ConfigUpdateRequest *-right- ExchangeKeysUpdate : 组合

@enduml
```

#### P0断裂问题精确修复方案

**ALIGN-P0-01: RlParams字段名不匹配**

修改文件：`frontend/src/types/index.ts` 第33-41行

| 修改项 | 修改前 | 修改后 |
|-------|-------|-------|
| 字段名 | hmm_smoothing: number | hmm_smoothing_coefficient: number |
| 字段名 | kama_sensitivity: number | kama_efficiency_sensitivity: number |
| 删除字段 | profit_take_threshold: number | （删除） |
| 删除字段 | obi_sniper_threshold: number | （删除） |
| 新增字段 | （无） | soft_update_tau: number |
| 新增字段 | （无） | prior_strength_alpha: number |

联动修改：
- `frontend/src/stores/index.ts` 第135行：`d.hmm_smoothing !== undefined` → `d.hmm_smoothing_coefficient !== undefined`
- `frontend/src/pages/command-center/CommandCenter.tsx`：RL参数表单字段名同步更新

**ALIGN-P0-02: Redis subscribe无法匹配子频道**

修改文件：`src/infrastructure/api_gateway.py`

| 修改项 | 修改位置 | 修改前 | 修改后 |
|-------|---------|-------|-------|
| REDIS_CHANNELS | 第25行 | `("ob:", "hmm:", "strategy:", "rl:", "nlp:", "system:")` | `("ob:*", "hmm:*", "strategy:*", "rl:*", "nlp:*", "system:*")` |
| 订阅方式 | 第228-229行 | `channels = [ch.rstrip(":") for ch in REDIS_CHANNELS]` + `await _redis_pubsub.subscribe(*channels)` | `patterns = list(REDIS_CHANNELS)` + `await _redis_pubsub.psubscribe(*patterns)` |
| 消息类型判断 | 第236行 | `message.get("type") == "message"` | `message.get("type") in ("message", "pmessage")` |
| 日志 | 第230行 | `channels=channels` | `patterns=patterns` |

**ALIGN-P0-03: AuditLogPage独立request函数**

修改文件：`frontend/src/pages/audit/AuditLogPage.tsx`

| 修改项 | 修改位置 | 修改前 | 修改后 |
|-------|---------|-------|-------|
| 删除独立request | 第115-123行 | `async function request<T>(path: string): Promise<T> {...}` | （删除整个函数） |
| fetchLogs | 第21行 | `const data = await request<AuditLogEntry[]>("/audit/logs")` | `const data = await api.getAuditLogs()` |
| handleExport | 第34行 | `const data = await request<AuditLogEntry[]>("/audit/logs/export")` | `const data = await api.exportAuditLogs()` |
| import | 第1行 | 无api导入 | 新增 `import { api } from "../../api/client"` |
| AuditLogEntry | 第4-11行 | 局部接口定义 | 改为 `import type { AuditLogEntry } from "../../types"` |

联动修改：
- `frontend/src/types/index.ts`：新增AuditLogEntry接口导出

**ALIGN-P0-04: exchange_api_keys语义不匹配**

修改文件：`src/infrastructure/api_gateway.py`

| 修改项 | 修改位置 | 修改前 | 修改后 |
|-------|---------|-------|-------|
| 新增Pydantic模型 | 第53行后 | （无） | 新增 `class ExchangeKeysUpdate(BaseModel): exchange: str, api_key: str, secret: str, passphrase: str` |
| ConfigUpdateRequest | 第57行 | `exchange_api_keys: Optional[Dict[str, str]] = None` | `exchange_api_keys: Optional[ExchangeKeysUpdate] = None` |
| update_config处理 | 第510-524行 | `keys = update.pop("exchange_api_keys")` + `keys.get("api_key", "")` | `keys = update.pop("exchange_api_keys")` + `keys.exchange`/`keys.api_key`/`keys.secret`/`keys.passphrase` |
| _live_config初始化 | 第149行 | `"exchange_api_keys": {}` | `"exchange_api_keys": {"okx": {"configured": False, "verified": False}}` |
| get_config返回 | 第503行 | `return _live_config` | 返回时exchange_api_keys为状态格式 |

修改文件：`frontend/src/types/index.ts`

| 修改项 | 修改前 | 修改后 |
|-------|-------|-------|
| 新增接口 | （无） | `export interface ExchangeKeyStatus { configured: boolean; verified: boolean }` |
| SystemConfig字段 | `exchange_api_keys: Record<string, string>` | `exchange_api_keys: Record<string, ExchangeKeyStatus>` |

修改文件：`frontend/src/pages/system-settings/SystemSettings.tsx`

| 修改项 | 修改位置 | 修改前 | 修改后 |
|-------|---------|-------|-------|
| 密钥展示 | 第67-78行 | `Object.entries(exchange_api_keys).map(([exchange, key]) => ...)` | `Object.entries(exchange_api_keys).map(([exchange, status]) => ...)` + 展示status.configured/status.verified |

修改文件：`frontend/src/components/shared/AddExchangeKeyModal.tsx`

| 修改项 | 修改位置 | 修改前 | 修改后 |
|-------|---------|-------|-------|
| updateConfig调用 | 第31-33行 | `exchange_api_keys: { api_key: apiKey, secret: secretKey, passphrase }` | `exchange_api_keys: { exchange: "okx", api_key: apiKey, secret: secretKey, passphrase }` |

修改文件：`frontend/src/pages/onboarding/OnboardingPage.tsx`

| 修改项 | 修改位置 | 修改前 | 修改后 |
|-------|---------|-------|-------|
| updateConfig调用 | 第41行 | `exchange_api_keys: { api_key: apiKey, secret, passphrase }` | `exchange_api_keys: { exchange: "okx", api_key: apiKey, secret, passphrase }` |

**ALIGN-P0-05: Auth中间件未强制认证**

修改文件：`src/infrastructure/api_gateway.py`

| 修改项 | 修改位置 | 修改前 | 修改后 |
|-------|---------|-------|-------|
| 中间件逻辑 | 第817-826行 | `if auth_header.startswith("Bearer "):` + 验证token | `if auth_header.startswith("Bearer "):` + 验证token + `else:` + 返回401 |

具体修改：在第826行（`if username is None:`块的右花括号后）增加else分支：

```python
else:
    return JSONResponse(
        status_code=401,
        content={"code": "AUTH_REQUIRED", "message": "请先登录", "detail": "Authorization header required"},
    )
```

#### P1缺失问题实现方案

**ALIGN-P1-01: AuthStore role字段**

后端修改：
- `src/infrastructure/auth.py` _TokenEntry新增 `role: str = "admin"` 字段
- `src/infrastructure/auth.py` AuthToken新增 `role: str = "admin"` 字段
- `src/infrastructure/auth.py` authenticate方法创建_TokenEntry时设置role="admin"
- `src/infrastructure/api_gateway.py` login端点响应新增 `"role": token.role`

前端修改：
- `frontend/src/stores/authStore.ts` AuthState新增 `role: string | null` + `setRole: (role: string) => void`
- `frontend/src/api/client.ts` LoginResponse新增 `role: string`
- 登录成功后调用 `useAuthStore.getState().setRole(res.role)`

**ALIGN-P1-02: PricingPage数据绑定**

修改文件：`frontend/src/pages/pricing/PricingPage.tsx`

- 新增useState: `options: OptionQuote[]`、`greeks: GreeksVectorized | null`、`loading: boolean`、`error: string`
- 新增useEffect: 调用`api.getOptionChain()`和`api.getGreeks()`填充state
- DataGrid的data从`[]`改为`options`
- Greeks Summary从硬编码"—"改为绑定greeks字段值
- 新增loading骨架屏和error提示

**ALIGN-P1-03: Risk Config前端UI**

- `frontend/src/types/index.ts` 新增 `RiskConfig` 接口
- `frontend/src/api/client.ts` 新增 `api.getRiskConfig()` 方法
- 新增 `frontend/src/components/shared/RiskConfigSection.tsx` 组件，展示strategy/execution/doom_hedge/rl配置
- `frontend/src/pages/system-settings/SystemSettings.tsx` 嵌入RiskConfigSection

**ALIGN-P1-04: Onboarding调用start**

- `frontend/src/api/client.ts` 新增 `startSystem: () => request<{ok: boolean, signal: string}>("/start", {method: "POST"})`
- `frontend/src/pages/onboarding/OnboardingPage.tsx` handleNext在step===STEPS.length-1时先调用`await api.startSystem()`再navigate

**ALIGN-P1-05: 持仓展示页面**

- `frontend/src/types/index.ts` 新增 `PositionData` 接口（与后端PositionData字段对齐）
- `frontend/src/api/client.ts` `getPositions` 返回类型从 `any[]` 改为 `PositionData[]`
- 新增 `frontend/src/components/shared/PositionsSection.tsx` 组件
- `frontend/src/pages/hud/HudDashboard.tsx` 嵌入PositionsSection

**ALIGN-P1-06: WS JWT认证**

后端修改：
- `src/infrastructure/api_gateway.py` websocket_endpoint从query参数提取token：`token = ws.query_params.get("token")`
- 验证token：`username = _auth_service.validate_token(token)`
- 无效时：`await ws.close(code=4401)` 后return

前端修改：
- `frontend/src/api/websocket.ts` connect()方法：`const token = useAuthStore.getState().accessToken`
- 连接URL：`new WebSocket(`${WS_BASE}?token=${token}`)`
- onclose处理：code===4401时不重连

**ALIGN-P1-07: StrategyStore数据源**

后端修改：
- `src/infrastructure/api_gateway.py` 新增端点：
```python
@app.get("/api/v1/strategy/agents")
async def get_strategy_agents():
    return _strategy_agents
```

前端修改：
- `frontend/src/api/client.ts` 新增 `getStrategyAgents: () => request<StrategyAgent[]>("/strategy/agents")`
- `frontend/src/components/layout/AppShell.tsx` useEffect初始化时调用 `api.getStrategyAgents()` 填充 `useStrategyStore`

**ALIGN-P1-08: Health Check前端调用**

- `frontend/src/api/client.ts` 新增 `getHealth: () => request<{status: string, redis: string}>("/health")`
- `frontend/src/pages/system-settings/SystemSettings.tsx` 系统信息区域新增Redis连接状态展示

#### P2不一致问题统一方案

**ALIGN-P2-01: OrderSide枚举对齐**

修改文件：`frontend/src/types/index.ts` 第98-99行

| 修改前 | 修改后 |
|-------|-------|
| `side: "BUY" \| "SEL"` | `side: "buy" \| "sell"` |

联动修改：
- `frontend/src/stores/index.ts` 第145行：system:频道的execution判断 `d.symbol && d.side` 无需修改（仅类型变更）
- ActivityLog中side显示逻辑：从大写判断改为小写判断

**ALIGN-P2-02: LogEntry level枚举对齐**

修改文件：`frontend/src/types/index.ts` 第93行

| 修改前 | 修改后 |
|-------|-------|
| `level: "INFO" \| "WARN" \| "CRIT" \| "DEBUG"` | `level: "INFO" \| "WARNING" \| "CRITICAL" \| "DEBUG"` |

联动修改：
- `frontend/src/pages/audit/AuditLogPage.tsx` 第93-98行：level显示判断从`"CRIT"`/`"WARN"`改为`"CRITICAL"`/`"WARNING"`
- `frontend/src/stores/index.ts` 第144行：system:频道的log判断 `d.level` 无需修改（仅类型变更）

**ALIGN-P2-03: HmmState.confidence类型**

修改文件：`frontend/src/types/index.ts` 第9行

| 修改前 | 修改后 |
|-------|-------|
| `confidence: Record<string, number>` | `confidence: number` |

后端get_hmm_state返回的confidence字段：当后端RegimeOutput.confidence为float时，API Gateway直接透传float值。前端HmmState.confidence改为number类型即可正确解析。

**ALIGN-P2-04: PositionData TS接口**

修改文件：`frontend/src/types/index.ts` 新增接口

```typescript
export interface PositionData {
  schema_version: string;
  symbol: string;
  account_type: string;
  side: "buy" | "sell";
  quantity: number;
  entry_price: number;
  current_price: number;
  unrealized_pnl: number;
  delta: number;
  gamma: number;
  theta: number;
  vega: number;
  dte: number;
}
```

联动修改：
- `frontend/src/api/client.ts` 第123行：`getPositions: () => request<any[]>("/positions")` → `request<PositionData[]>("/positions")`

**ALIGN-P2-05: RlParams字段集对称**

与P0-01合并修复，前端RlParams接口：
- 删除：profit_take_threshold、obi_sniper_threshold
- 新增：soft_update_tau、prior_strength_alpha
- 重命名：hmm_smoothing→hmm_smoothing_coefficient、kama_sensitivity→kama_efficiency_sensitivity

**ALIGN-P2-06: StartupCheckDisplay副作用**

修改文件：`frontend/src/pages/onboarding/OnboardingPage.tsx` 第169行

| 修改前 | 修改后 |
|-------|-------|
| `useState(() => { api.getStatus().then(...).catch(...) })` | `useEffect(() => { api.getStatus().then(...).catch(...) }, [])` |

#### P3优化问题方案

**ALIGN-P3-01: system:alert双重处理**

当前system:alert消息同时被system:和system:alert两个处理器捕获，分别进入LogStore.addLog和AlertStore.addAlert。两条记录类型不同（LogEntry vs AlertEntry），进入不同展示区域（ActivityLog vs AlertCenter），功能正确。保持现状，在代码中添加注释说明双重处理是设计意图。

**ALIGN-P3-02: PricingPage加载状态**

与P1-02合并修复，PricingPage新增loading骨架屏和error提示。

**ALIGN-P3-03: ConfigStore双向绑定**

修改文件：`frontend/src/pages/system-settings/SystemSettings.tsx`

- 删除localConfig useState
- 直接使用ConfigStore读写
- 修改时同步更新Store和API

**ALIGN-P3-04: AuditLogPage分页**

后端query_audit_logs已支持limit参数，前端getAuditLogs已支持params参数。后续可增加分页组件，当前不阻塞交付。

**ALIGN-P3-05: 全局loading状态**

AppShell初始化时增加全局loading状态，所有初始化API完成后显示页面。后续优化，当前不阻塞交付。

**ALIGN-P3-06: WS断线重连数据补偿**

WS重连后调用REST API补偿断线期间的数据。后续优化，当前不阻塞交付。