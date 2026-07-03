# 一、需求与存量功能关系分析

## 1.1 需求功能与存量功能对比

### 1.1.1 已实现功能

| 需求功能 | 存量功能 | 代码位置 | 匹配度 |
|---------|---------|---------|--------|
| JWT认证后端 | AuthService实现register_user/authenticate/validate_token/refresh_access_token/revoke_token完整生命周期 | `src/infrastructure/auth.py:37-171` | 100% |
| API Gateway JWT中间件 | auth_and_rate_limit_middleware校验Bearer token，_PUBLIC_PATHS白名单放行 | `src/infrastructure/api_gateway.py:647-678` | 100% |
| 登录/刷新/登出端点 | POST /api/v1/auth/login、POST /api/v1/auth/refresh、POST /api/v1/auth/logout已实现 | `src/infrastructure/api_gateway.py:607-638` | 100% |
| API Key加密存储 | EncryptedFileStore + CryptoUtils实现完整加密存储，set_exchange_credentials/get_exchange_credentials | `src/infrastructure/secret_store.py:39-159` | 100% |
| API Key加密存储端点 | PUT /api/v1/config的exchange_api_keys字段已调用EncryptedFileStore.set_exchange_credentials | `src/infrastructure/api_gateway.py:458-477` | 100% |
| 启动自检 | StartupSelfTest实现5步自检（Redis→API Key→REST→WS→层状态），支持degraded模式 | `src/infrastructure/startup_self_test.py:31-327` | 75% |
| 告警去重 | AlertDeduplicator实现5分钟窗口去重 | `src/infrastructure/alert_deduplicator.py:5-21` | 100% |
| 告警规则 | AlertRules实现保证金/Delta/DoomHedge/API错误率/订单延迟5类规则 | `src/infrastructure/alert_rules.py:7-79` | 75% |
| L4守护进程 | _l4_daemon_main实现完整L4循环：Redis订阅→ExecutionEngineV2→ThetaGammaCut→DoomHedge | `src/main.py:499-616` | 75% |
| WS连接管理 | WsConnectionManager实现连接/重连/订阅/断开，指数退避重连 | `frontend/src/api/websocket.ts:7-81` | 75% |
| 系统配置页面 | SystemSettings展示Network/Exchange API Keys/Terminal Preferences/System Info | `frontend/src/pages/system-settings/SystemSettings.tsx:1-143` | 50% |
| Redis消息总线 | RedisStateBus + _InMemoryFallback自动降级，publish/subscribe/get完整 | `src/infrastructure/redis_bus.py` | 100% |
| HealthCheck端点 | GET /api/v1/health返回Redis连接状态 | `src/infrastructure/api_gateway.py:282-291` | 75% |
| Orchestrator系统订阅 | _system_subscriber订阅system:kill_switch/system:reload/system:config_updated | `src/main.py:362-403` | 100% |

### 1.1.2 需要扩展的功能

| 需求功能 | 存量功能 | 差异说明 | 扩展方向 |
|---------|---------|---------|---------|
| GAP-P0-01: 前端JWT认证 | client.ts的request函数未携带Authorization header，无token管理逻辑 | request函数固定headers为Content-Type，无Bearer token注入；无401拦截跳转登录页逻辑 | 1. 新增AuthStore管理access_token/refresh_token（内存存储）<br>2. request函数注入Authorization header<br>3. 401响应拦截→尝试refresh→失败则跳转/login |
| GAP-P0-02: 前端登录页面 | App.tsx无/login路由，AppShell直接展示Dashboard | 前端路由仅5个页面（/、/command、/pricing、/logs、/settings），无登录入口 | 1. 新增LoginPage组件<br>2. App.tsx添加/login路由<br>3. AppShell添加认证守卫，未登录重定向/login |
| GAP-P0-03: API Key输入可操作 | SystemSettings的"Add Exchange Key"按钮无onClick，exchange_api_keys仅展示 | 按钮为纯UI元素，无点击事件；API Key展示为readOnly input；无验证流程 | 1. 新增AddExchangeKeyModal组件（输入api_key/secret/passphrase）<br>2. 调用api.updateConfig提交<br>3. 新增验证端点POST /api/v1/config/verify-keys<br>4. 验证成功后刷新config展示 |
| GAP-P0-04: PositionTracker真实Greeks | PositionData的delta/gamma/vega/dte默认值为0.0/0.0/0.0/0.0，on_fill时传入硬编码值 | PositionData dataclass默认值delta=0, gamma=0, vega=0, dte=0；on_fill直接使用传入的PositionData，调用方未填充真实Greeks | 1. 新增GreeksProvider组件，on_fill时从OKX API获取真实Greeks<br>2. OKXAdapter新增get_positions_greeks方法<br>3. ExecutionEngineV2在on_fill前调用GreeksProvider填充<br>4. Greeks数据缺失时进入安全模式 |
| GAP-P0-05: 持仓API真实数据 | GET /api/v1/positions硬编码返回空数组`[]` | api_gateway.py:448-450直接return []，未从Redis/PositionTracker获取 | 1. L4 daemon将PositionTracker.get_snapshot()定期发布到Redis execution:positions<br>2. API Gateway从Redis读取execution:positions返回 |
| GAP-P0-06: L4看门狗 | _start_l4_daemon启动L4进程后无存活监控，_stop_l4_daemon仅终止 | Orchestrator.run()启动L4后进入主循环，不检查_l4_process.is_alive() | 1. 新增_l4_watchdog_loop协程，每30秒检查_l4_process.is_alive()<br>2. 进程退出时自动重启<br>3. 1小时内重启超3次发布CRITICAL告警并停止重启 |
| GAP-P0-07: 错误提示友好化 | client.ts的request直接throw Error(`API ${res.status}: ${res.statusText}`) | 错误信息为英文技术描述（如"API 401: Unauthorized"），无中文映射，无错误码解析 | 1. 后端返回结构化错误{code, message, detail}<br>2. 前端新增ErrorCodeMapper（OKX错误码→中文提示）<br>3. 前端新增ErrorBoundary组件捕获渲染错误<br>4. request函数解析错误码展示中文提示 |
| GAP-P0-08: 默认密码安全化 | docker-compose.yml中AVV_ADMIN_PASSWORD默认值为"admin"，on_startup直接register_user | 无首次启动强制修改密码机制，默认密码"admin"可被直接使用 | 1. 新增_password_changed标志到EncryptedFileStore<br>2. AuthService.authenticate检测默认密码登录时返回must_change_password<br>3. 前端首次登录强制跳转修改密码页<br>4. deploy.sh检测AVV_ADMIN_PASSWORD=admin时拒绝启动 |
| GAP-P1-01: Onboarding引导 | 前端无Onboarding页面，首次启动直接进入Dashboard | 无API Key配置状态检测，无引导流程 | 1. 新增OnboardingPage组件<br>2. AppShell启动时检测API Key配置状态（GET /api/v1/config/keys-status）<br>3. 未配置时重定向/onboarding |
| GAP-P1-02: 告警中心页面 | ActivityLog仅展示日志流，无告警分类/CRITICAL弹窗/可操作建议 | useLogStore的addLog仅追加日志，无级别过滤；system:频道消息仅追加到logs列表 | 1. 新增AlertCenterPage组件<br>2. 新增useAlertStore（CRITICAL/WARNING/INFO分类）<br>3. CRITICAL告警弹窗通知<br>4. 告警附带建议操作按钮 |
| GAP-P1-04: 闪崩保护 | 无FlashCrashDetector组件 | ExecutionEngineV2无价格异常检测逻辑 | 1. 新增FlashCrashDetector组件<br>2. 订阅hmm:market_data检测1分钟内价格下跌超5%<br>3. 触发时发布system:alert CRITICAL + 暂停新开仓标志 |
| GAP-P1-05: 流动性枯竭保护 | PeggedSOR无价差异常检测 | PeggedSOR仅检查OBI判断模式，不检测OrderBook价差异常 | 1. PeggedSOR新增价差异常检测<br>2. 价差超正常值3倍时暂停挂单<br>3. 发布system:alert WARNING |
| GAP-P1-06: 数据回填 | DataIngestor仅fetch当前数据，无缺口检测 | DataIngestor.fetch_all获取当前快照，无历史数据缺口检测和回填 | 1. DataIngestor新增_gap_detector方法<br>2. 检测到缺口时调用OKXAdapter REST API回填<br>3. 回填请求低优先级，遵守限流约束 |
| GAP-P1-07: 数据质量校验 | DataIngestor有data_quality枚举但无具体校验逻辑 | data_quality仅标记good/stale/missing，无价格非负/时间戳递增/异常跳变校验 | 1. 新增DataValidator组件<br>2. 入库前校验价格非负、时间戳递增、无异常跳变<br>3. 校验失败发布system:alert |
| GAP-P1-08: RBAC权限管理 | AuthService仅支持单用户认证，_TokenEntry.scope="full"硬编码 | 无角色概念，所有认证用户权限相同，无RBAC端点 | 1. AuthService扩展role字段（admin/trader/observer）<br>2. API Gateway中间件增加RBAC校验<br>3. 新增用户管理端点 |
| GAP-P1-10: 连续亏损熔断 | 无连续亏损检测逻辑 | RLOptimizer有8%回撤惩罚但无日常亏损熔断 | 1. 新增LossCircuitBreaker组件<br>2. 每日检查组合PnL，连续N天亏损时降仓50%<br>3. 发布system:alert WARNING |
| GAP-P1-12: L4心跳 | L4 daemon无心跳发布逻辑 | _l4_daemon_main无心跳机制，Orchestrator无心跳监控 | 1. L4 daemon每30秒发布l4:heartbeat到Redis<br>2. Orchestrator新增_l4_heartbeat_monitor协程<br>3. 90秒无心跳触发L4重启 |
| GAP-P1-13: 内存监控 | 无内存监控组件 | Docker限制2GB但无应用层降级策略 | 1. 新增MemoryMonitor组件<br>2. 每60秒检查内存占用<br>3. 超1.5GB告警，超2GB停止L5 RL训练 |
| GAP-P1-14: 审计日志查询端点 | API Gateway无审计日志查询端点 | 审计日志仅写入JSONL文件，无REST查询接口 | 1. 新增GET /api/v1/audit/logs端点<br>2. PersistenceStore新增query_audit_logs方法<br>3. 支持时间范围/操作类型筛选 |
| GAP-P1-15: 启动状态可视化 | 前端无启动进度展示 | StartupSelfTest在后端运行，前端无感知 | 1. API Gateway新增GET /api/v1/startup/status端点<br>2. 前端新增StartupProgress组件<br>3. WS推送启动进度 |

### 1.1.3 需要新增的功能或接口

**前端认证与路由模块**
- AuthStore（Zustand）：管理access_token/refresh_token/role，内存存储，禁止localStorage
- LoginPage组件：用户名密码表单，调用POST /api/v1/auth/login
- AuthGuard高阶组件：未认证时重定向/login
- ErrorBoundary组件：捕获渲染错误，展示友好提示
- ErrorCodeMapper：OKX错误码→中文提示映射表
- OnboardingPage组件：API Key输入+验证+系统启动引导
- AddExchangeKeyModal组件：API Key三元组输入表单
- PasswordChangeModal组件：首次登录强制修改密码

**后端安全与风控模块**
- GreeksProvider：on_fill时从OKX API/BS pricer计算真实Greeks
- FlashCrashDetector：1分钟内价格下跌超5%检测，暂停新开仓
- LiquidityDroughtDetector：OrderBook价差异常检测，PeggedSOR暂停
- LossCircuitBreaker：连续N天亏损检测，自动降仓
- MemoryMonitor：内存占用监控，超阈值降级
- RBAC扩展：AuthService增加role字段，API Gateway增加权限校验
- 强制修改密码机制：首次登录检测默认密码，强制修改

**后端API扩展**
- POST /api/v1/config/verify-keys：验证API Key有效性
- GET /api/v1/config/keys-status：查询API Key配置状态
- GET /api/v1/audit/logs：审计日志查询（时间范围/操作类型筛选）
- GET /api/v1/audit/logs/export：审计日志导出CSV
- GET /api/v1/startup/status：启动自检进度查询
- GET /api/v1/positions：从Redis读取真实持仓数据（替换空数组）
- POST /api/v1/auth/change-password：修改密码

**数据可靠性模块**
- DataValidator：入库前质量校验（价格非负、时间戳递增、异常跳变）
- DataGapDetector：时序数据缺口检测，触发回填
- DataBackfiller：从OKX REST API回填缺失数据，低优先级限流

**L4可靠性模块**
- L4WatchdogLoop：Orchestrator中监控L4进程存活，自动重启
- L4HeartbeatPublisher：L4 daemon定期发布心跳到Redis
- L4HeartbeatMonitor：Orchestrator监控L4心跳，超时重启

## 1.2 存量功能详细分析

### AuthService

**接口契约**：register_user(username, password)注册用户；authenticate(username, password)返回AuthToken(access_token, refresh_token, token_type, expires_in)；validate_token(token)返回username；refresh_access_token(refresh_token)返回新AuthToken；revoke_token(token)吊销token。

**业务规则**：密码使用PBKDF2-HMAC-SHA256+随机salt哈希存储。Token使用secrets.token_hex(32)生成，存储在内存字典中，TTL=86400s（access）/604800s（refresh）。JWT secret优先从AVV_JWT_SECRET环境变量读取，其次从jwt.secret文件读取，最后自动生成。

**扩展点**：_TokenEntry已有scope字段（默认"full"），可扩展为role字段支持RBAC。authenticate方法需增加默认密码检测逻辑。register_user需支持role参数。

**约束**：Token存储在内存字典中，进程重启后所有token失效（用户需重新登录）。当前仅支持单用户场景，多用户需扩展_users字典为持久化存储。

### API Gateway

**接口契约**：FastAPI应用，13个REST端点+1个WS端点。JWT认证+IP限流（120req/min）。CORS允许localhost:5173。

**业务规则**：完全独立进程，通过redis.asyncio与Orchestrator交互。_PUBLIC_PATHS白名单（/health, /auth/login, /auth/refresh, /metrics, /docs）免认证。RL参数更新使用tempfile原子写入。Kill Switch通过Redis system:kill_switch频道通知。

**扩展点**：auth_and_rate_limit_middleware需增加RBAC权限校验（基于role+端点映射）。get_positions需从Redis读取真实数据。缺少审计日志查询端点。缺少API Key验证端点。缺少启动状态查询端点。WS端点需增加JWT认证。

**约束**：API Gateway纪律——零导入L1-L5代码，仅通过redis.asyncio交互。当前auth_and_rate_limit_middleware中401响应使用HTTPException而非JSONResponse，导致返回HTML而非JSON。

### PositionTracker

**接口契约**：on_fill(position: PositionData)更新持仓；remove_position(symbol)移除；update_price(symbol, current_price)更新价格；net_delta/net_gamma/net_vega属性计算组合Greeks；get_snapshot()返回完整快照；get_positions_list()返回持仓列表。

**业务规则**：同symbol同side持仓累加（加权平均entry_price）；反向持仓先平仓再开仓。Delta/Vega约束检查基于组合值与阈值比较。

**扩展点**：on_fill接收的PositionData的Greeks字段由调用方填充，当前调用方传入硬编码默认值。需在ExecutionEngineV2中on_fill前调用GreeksProvider填充真实Greeks。update_price方法仅更新价格和PnL，不更新Greeks，需增加Greeks随价格变动更新逻辑。

**约束**：PositionData为frozen dataclass，更新时需创建新实例。Greeks字段有clamp约束（delta∈[-1,1], gamma∈[0,∞), vega∈[0,∞), dte∈[0,∞)），需确保真实Greeks在有效范围内。

### 前端API客户端

**接口契约**：api对象包含11个方法（getStatus/getHmmState/getGreeks/getOptionChain/getRisk/getPositions/getConfig/updateConfig/killSwitch/updateRlParams/toggleStrategy），统一调用request<T>函数。

**业务规则**：request函数固定Content-Type: application/json header，无Authorization。错误处理为throw Error(`API ${res.status}: ${res.statusText}`)。

**扩展点**：request函数需注入Authorization: Bearer {token} header。需增加401响应拦截→refresh token→重试逻辑。需增加结构化错误码解析和中文提示映射。需增加login/refresh/change-password/verify-keys等API方法。

**约束**：Token必须存储在内存（Zustand store），禁止localStorage/sessionStorage。API Base URL通过VITE_API_BASE环境变量配置。

### 前端路由与布局

**接口契约**：BrowserRouter + AppShell（侧边导航+顶部状态栏+Outlet）。5个路由（/、/command、/pricing、/logs、/settings）。

**业务规则**：AppShell在useEffect中调用api.getStatus和initWsSubscriptions。NAV_ITEMS定义5个导航项。

**扩展点**：需增加/login路由和LoginPage组件。需增加/onboarding路由和OnboardingPage组件。需增加认证守卫（未登录重定向/login）。需增加/alerts路由和AlertCenterPage组件。需增加/audit路由和AuditLogPage组件。AppShell需检测认证状态。

**约束**：设计系统为工业极简主义，0px圆角，Background #12131a, Primary #a4c9ff。新增页面需遵循此设计规范。

### L4守护进程

**接口契约**：_l4_daemon_entry(settings)为multiprocessing.Process入口，内部调用asyncio.run(_l4_daemon_main(settings))。

**业务规则**：创建独立Redis连接→解密API Key→创建OKXAdapter→创建ExecutionEngineV2→订阅strategy:intent和hmm:regime→主循环处理意图/Regime/ThetaGammaCut。

**扩展点**：需增加心跳发布逻辑（每30秒发布l4:heartbeat到Redis）。需增加GreeksProvider集成（on_fill前填充真实Greeks）。需增加FlashCrashDetector集成。需增加LossCircuitBreaker集成。需增加MemoryMonitor集成。

**约束**：L4进程与主进程通过multiprocessing通信，无法直接共享asyncio事件循环。L4需独立建立Redis连接和OKXAdapter实例。Windows平台不支持SIGINT/SIGTERM的add_signal_handler。

### docker-compose.yml

**接口契约**：4个服务（avv-gateway、avv-main、redis、avv-frontend），avv-internal网络。

**业务规则**：avv-gateway限制1GB内存，avv-main限制2GB内存。Redis限制256MB。AVV_ADMIN_PASSWORD默认值"admin"。

**扩展点**：deploy.sh需检测AVV_ADMIN_PASSWORD=admin时拒绝启动。需增加首次启动强制修改密码机制。需增加健康验证步骤。

**约束**：前端构建产物集成到nginx容器。Redis使用allkeys-lru淘汰策略。avv-main的restart策略为on-failure:5。

# 二、增量设计方案

## 2.1 实现模型

### 2.1.1 上下文视图

```plantuml
@startuml
left to right direction

actor "交易员" as trader
actor "系统管理员" as admin
actor "合规审计员" as auditor

rectangle "AVV 3.0 产品交付差距" {
    component "前端认证层\n(AuthStore/LoginPage/AuthGuard)" as fe_auth
    component "前端Onboarding\n(OnboardingPage/AddKeyModal)" as fe_onboard
    component "前端告警中心\n(AlertCenterPage/AlertStore)" as fe_alert
    component "前端审计日志\n(AuditLogPage)" as fe_audit
    component "前端错误处理\n(ErrorBoundary/ErrorCodeMapper)" as fe_err
    component "API Gateway\n(FastAPI BFF+RBAC)" as gateway
    component "AuthService\n(JWT+Role+密码策略)" as auth
    component "GreeksProvider\n(真实Greeks计算)" as greeks
    component "FlashCrashDetector\n(闪崩保护)" as flash
    component "LiquidityDroughtDetector\n(流动性枯竭保护)" as liq
    component "LossCircuitBreaker\n(连续亏损熔断)" as loss
    component "MemoryMonitor\n(内存监控降级)" as mem
    component "DataValidator\n(数据质量校验)" as validator
    component "DataBackfiller\n(数据回填)" as backfiller
    component "L4Watchdog\n(看门狗+心跳)" as watchdog
    component "PositionTracker\n(真实Greeks持仓)" as pos
}

cloud "OKX v5 API" as okx
database "Redis\n(Pub/Sub消息总线)" as redis
database "SQLite/Parquet" as db

trader --> fe_auth : 登录认证
trader --> fe_onboard : 首次配置
trader --> fe_alert : 查看告警
trader --> fe_err : 错误提示
admin --> gateway : 系统管理
auditor --> fe_audit : 审计查询

fe_auth --> gateway : Bearer token请求
fe_onboard --> gateway : API Key配置
fe_alert --> gateway : 告警查询
fe_audit --> gateway : 审计日志查询
gateway --> auth : JWT校验+RBAC
gateway --> redis : WS推送/配置/查询
gateway --> db : 审计日志查询

greeks --> okx : 获取真实Greeks
greeks --> pos : 填充PositionData
flash --> redis : 发布system:alert
watchdog --> redis : 心跳检测
mem --> redis : 内存告警
validator --> redis : 数据质量告警
backfiller --> okx : REST API回填

@enduml
```

**设计决策理由**：
1. 前端认证层独立于现有API客户端，通过AuthStore注入token，避免修改所有现有API调用
2. GreeksProvider作为独立组件注入ExecutionEngineV2，遵循单一职责，便于单元测试
3. FlashCrashDetector/LiquidityDroughtDetector/LossCircuitBreaker作为风控扩展点，不影响主执行路径
4. L4Watchdog在Orchestrator主进程中运行，利用multiprocessing.Process.is_alive()检测，无需额外通信通道

### 2.1.2 服务/组件总体架构

```plantuml
@startuml
package "前端认证与路由" {
    component [AuthStore] as auth_store
    component [LoginPage] as login
    component [AuthGuard] as guard
    component [OnboardingPage] as onboard
    component [AddExchangeKeyModal] as add_key
    component [PasswordChangeModal] as pwd_change
    component [ErrorBoundary] as err_bound
    component [ErrorCodeMapper] as err_map
    component [AlertCenterPage] as alert_page
    component [AuditLogPage] as audit_page
    component [StartupProgress] as startup_prog
}

package "API Gateway扩展" {
    component [RBACMiddleware] as rbac
    component [AuditLogEndpoint] as audit_ep
    component [VerifyKeysEndpoint] as verify_ep
    component [StartupStatusEndpoint] as startup_ep
    component [PositionsEndpoint] as pos_ep
    component [ChangePasswordEndpoint] as pwd_ep
}

package "后端安全与风控" {
    component [GreeksProvider] as greeks
    component [FlashCrashDetector] as flash
    component [LiquidityDroughtDetector] as liq
    component [LossCircuitBreaker] as loss
    component [MemoryMonitor] as mem
    component [DataValidator] as validator
    component [DataBackfiller] as backfiller
    component [L4Watchdog] as watchdog
    component [L4HeartbeatPublisher] as heartbeat
}

package "基础设施（已有）" {
    component [AuthService] as auth_svc
    component [EncryptedFileStore] as secrets
    component [AlertDeduplicator] as alert_dedup
    component [AlertRules] as alert_rules
    component [RedisStateBus] as redis
    component [PersistenceStore] as persist
    component [StartupSelfTest] as sst
    component [OKXAdapter] as okx
    component [PositionTracker] as pos
    component [ExecutionEngineV2] as exec
}

auth_store --> guard : token验证
login --> auth_store : 登录存储token
onboard --> add_key : API Key输入
add_key --> verify_ep : 验证密钥
guard --> login : 未认证重定向
err_bound --> err_map : 错误码映射
alert_page --> redis : WS接收system:alert
audit_page --> audit_ep : REST查询

rbac --> auth_svc : role+permission校验
audit_ep --> persist : 查询审计日志
verify_ep --> okx : Demo Trading验证
pos_ep --> redis : 读取execution:positions
startup_ep --> sst : 查询自检进度

greeks --> okx : 获取真实Greeks
greeks --> pos : 填充PositionData
flash --> redis : 发布system:alert
liq --> exec : 暂停PeggedSOR
loss --> exec : 降仓指令
mem --> redis : 发布system:alert
validator --> redis : 发布system:alert
backfiller --> okx : REST API回填
watchdog --> redis : 心跳监控
heartbeat --> redis : 发布l4:heartbeat

@enduml
```

### 2.1.3 实现设计文档

#### 2.1.3.1 前端JWT认证流程

```plantuml
@startuml
start

:用户访问任意页面;
:AuthGuard检查AuthStore.token;

if (token存在且有效?) then (是)
    :渲染目标页面;
    stop
else (否)
    :重定向到/login;
end if

:LoginPage展示登录表单;
:用户输入用户名密码;
:调用api.login(username, password);

if (登录成功?) then (是)
    :AuthStore.setToken(access_token, refresh_token, role);
    :重定向到原始目标页面;
    stop
else (否)
    :ErrorCodeMapper映射错误码;
    :展示中文错误提示;
end if

:后续API请求;
:request函数注入Authorization: Bearer {token};
:后端返回401;

if (refresh_token有效?) then (是)
    :调用api.refresh(refresh_token);
    :AuthStore.setToken(new_access_token);
    :重试原始请求;
else (否)
    :AuthStore.clearToken();
    :重定向/login;
end if

stop
@enduml
```

#### 2.1.3.2 Onboarding引导流程

```plantuml
@startuml
start

:用户首次访问系统;
:AppShell.useEffect检测API Key状态;
:调用GET /api/v1/config/keys-status;

if (API Key已配置?) then (是)
    :进入正常Dashboard;
    stop
else (否)
    :重定向/onboarding;
end if

:OnboardingPage展示3步引导;
:Step 1: 输入API Key三元组;
:AddExchangeKeyModal展示表单;
:用户输入api_key/secret/passphrase;

:Step 2: 验证API Key;
:调用POST /api/v1/config/verify-keys;
:后端调用OKX Demo Trading验证;

if (验证成功?) then (是)
    :调用PUT /api/v1/config保存加密密钥;
    :展示"验证成功";
else (否)
    :展示具体错误原因;
    :提供重试按钮;
    stop
end if

:Step 3: 启动系统;
:调用POST /api/v1/start;
:StartupProgress展示5步自检进度;
:系统就绪后跳转Dashboard;

stop
@enduml
```

#### 2.1.3.3 Greeks真实数据流程

```plantuml
@startuml
start

:ExecutionEngineV2收到fill事件;
:构建PositionData（symbol, side, quantity, entry_price）;

:调用GreeksProvider.get_greeks(symbol, entry_price);
:GreeksProvider检查缓存;

if (缓存命中且TTL<300s?) then (是)
    :返回缓存Greeks;
else (否)
    :调用OKXAdapter.get_positions_greeks(symbol);
    if (OKX返回有效Greeks?) then (是)
        :缓存Greeks数据;
        :返回真实delta/gamma/vega/dte;
    else (否)
        :使用BlackScholesPricer计算;
        :输入: S=现货价, K=行权价, T=DTE, sigma=IV;
        if (BS计算成功?) then (是)
            :返回计算Greeks;
        else (否)
            :标记Greeks数据缺失;
            :发布system:alert WARNING;
        end if
    end if
end if

if (Greeks数据可用?) then (是)
    :填充PositionData的delta/gamma/vega/dte;
    :调用PositionTracker.on_fill(position);
else (否)
    :系统进入安全模式;
    :禁止新开仓;
    :发布system:alert CRITICAL;
end if

stop
@enduml
```

#### 2.1.3.4 L4看门狗与心跳流程

```plantuml
@startuml
start

partition "L4 Daemon心跳发布" {
    :_l4_daemon_main启动;
    :每30秒发布l4:heartbeat到Redis;
    note right: Redis.set("l4:heartbeat", timestamp)
    :发布execution:positions到Redis;
    note right: PositionTracker.get_snapshot()
}

partition "Orchestrator看门狗监控" {
    :_l4_watchdog_loop协程启动;
    :每30秒检查_l4_process.is_alive();

    if (L4进程存活?) then (是)
        :检查l4:heartbeat时间戳;
        if (心跳超时>90s?) then (是)
            :终止当前L4进程;
            :发布system:alert WARNING;
            :重启L4进程;
            :记录重启次数;
        else (否)
            :L4正常;
        end if
    else (否)
        :L4进程已退出;
        :检查1小时内重启次数;
        if (重启<3次?) then (是)
            :重启L4进程;
            :发布system:alert WARNING;
        else (否)
            :停止自动重启;
            :发布system:alert CRITICAL;
            :系统进入安全模式;
        end if
    end if
}

stop
@enduml
```

#### 2.1.3.5 错误提示友好化流程

```plantuml
@startuml
start

:前端发起API请求;
:request函数发送fetch;
:后端返回错误响应;

if (HTTP 401?) then (是)
    :尝试refresh token;
    if (refresh成功?) then (是)
        :重试原始请求;
    else (否)
        :跳转/login;
        :提示"登录已过期，请重新登录";
    end if
else if (HTTP 403?) then (是)
    :ErrorCodeMapper映射;
    :提示"权限不足，请联系管理员";
else if (HTTP 429?) then (是)
    :提示"请求过于频繁，请稍后重试";
else if (HTTP 5xx?) then (是)
    :提示"系统繁忙，请稍后重试";
else if (业务错误码?) then (是)
    :ErrorCodeMapper按code映射;
    note right
      51001 → "账户余额不足，请充值后重试"
      51002 → "API Key无效，请检查配置"
      51003 → "签名验证失败，请检查Secret Key"
      51401 → "订单数量超出限制"
      51410 → "保证金不足，无法开仓"
    end note
    :展示中文提示;
else (未知错误)
    :展示"操作失败，请稍后重试";
end if

stop
@enduml
```

#### 2.1.3.6 默认密码安全化流程

```plantuml
@startuml
start

partition "部署阶段" {
    :deploy.sh检查AVV_ADMIN_PASSWORD;
    if (密码为"admin"或空?) then (是)
        :拒绝启动;
        :提示"请设置非默认密码";
        stop
    else (否)
        :继续部署;
    end if
}

partition "首次登录" {
    :用户登录;
    :AuthService.authenticate检测密码;
    if (使用默认密码登录?) then (是)
        :返回AuthToken + must_change_password=True;
        :前端强制跳转修改密码页;
        :用户输入新密码;
        :调用POST /api/v1/auth/change-password;
        :AuthService.register_user("admin", new_password);
        :EncryptedFileStore标记password_changed=True;
    else (否)
        :正常登录;
    end if
}

partition "后续启动" {
    :API Gateway on_startup;
    :检查EncryptedFileStore.password_changed;
    if (未修改默认密码?) then (是)
        :日志记录WARNING;
        :登录时强制修改密码;
    else (否)
        :正常启动;
    end if
}

stop
@enduml
```

## 2.2 接口设计

### 2.2.1 总体设计

接口按职责分为6类：

| 接口分类 | 包含接口 | 稳定性 |
|---------|---------|--------|
| 前端认证 | AuthStore（新增Zustand store）、api.login/refresh/logout/changePassword | 稳定 |
| API Key管理 | POST /api/v1/config/verify-keys（新增）、GET /api/v1/config/keys-status（新增） | 实验 |
| 持仓与Greeks | GreeksProvider（新增）、GET /api/v1/positions（扩展） | 稳定 |
| 审计日志 | GET /api/v1/audit/logs（新增）、GET /api/v1/audit/logs/export（新增） | 稳定 |
| 安全与风控 | FlashCrashDetector（新增）、LiquidityDroughtDetector（新增）、LossCircuitBreaker（新增）、MemoryMonitor（新增） | 实验 |
| L4可靠性 | L4Watchdog（新增）、L4HeartbeatPublisher（新增） | 稳定 |

接口变更策略：所有新增方法以新增形式加入现有类或新增独立类，不修改已有方法签名。API Gateway新增端点遵循RESTful规范，使用/api/v1前缀。

### 2.2.2 接口清单

#### AuthStore（前端Zustand Store）

```typescript
interface AuthState {
  accessToken: string | null;
  refreshToken: string | null;
  role: "admin" | "trader" | "observer" | null;
  mustChangePassword: boolean;
  setTokens: (access: string, refresh: string, role: string, mustChangePassword?: boolean) => void;
  clearTokens: () => void;
  isAuthenticated: () => boolean;
}
```

- **业务说明**：管理JWT token生命周期，token仅存储在内存中，页面刷新后需重新登录
- **前置条件**：无
- **后置条件**：setTokens后所有API请求自动携带Authorization header；clearTokens后跳转登录页
- **异常映射**：token过期→自动refresh→refresh失败→clearTokens→跳转/login

#### ErrorCodeMapper（前端）

```typescript
class ErrorCodeMapper {
  static map(errorCode: string, httpStatus: number): string;
  static getOkxMessage(okxCode: string): string;
}
```

- **业务说明**：将后端错误码和OKX错误码映射为用户可理解的中文提示
- **前置条件**：后端返回结构化错误{code, message, detail}
- **后置条件**：返回中文错误提示字符串
- **调用示例**：`ErrorCodeMapper.map("51001", 400)` → `"账户余额不足，请充值后重试"`

#### GreeksProvider

```python
class GreeksProvider:
    def __init__(self, exchange_api: IOKXExchangeAPI, cache_ttl_seconds: float = 300.0) -> None: ...

    async def get_greeks(self, symbol: str, entry_price: float) -> GreeksData:
        """获取真实Greeks数据，优先OKX API，降级到BS计算"""

    async def refresh_cache(self, symbol: str) -> None:
        """强制刷新Greeks缓存"""
```

- **业务说明**：为PositionTracker提供真实Greeks数据，替代硬编码默认值
- **前置条件**：exchange_api可用
- **后置条件**：返回GreeksData(delta, gamma, theta, vega, dte)，Greeks缺失时返回GreeksData(is_valid=False)
- **异常映射**：OKX API失败→降级到BlackScholesPricer计算→BS失败→GreeksData(is_valid=False)
- **调用示例**：`greeks_data = await greeks_provider.get_greeks("BTC-USD-240329-60000-C", 0.05)`

#### FlashCrashDetector

```python
class FlashCrashDetector:
    def __init__(
        self,
        threshold_pct: float = 0.05,
        window_seconds: float = 60.0,
        min_duration_seconds: float = 300.0,
        redis_bus: Optional[IRedisStateBus] = None,
    ) -> None: ...

    def update_price(self, price: float, timestamp: float) -> None:
        """更新价格，检测闪崩"""

    @property
    def is_flash_crash_active(self) -> bool:
        """闪崩保护是否激活"""

    def can_open_new_position(self) -> bool:
        """是否允许新开仓（闪崩时仅允许平仓和Doom Hedge）"""
```

- **业务说明**：检测1分钟内价格下跌超5%，触发闪崩保护暂停新开仓
- **前置条件**：定期调用update_price更新价格
- **后置条件**：闪崩激活时发布system:alert CRITICAL，can_open_new_position返回False
- **异常映射**：误触发时保护持续至少5分钟，5分钟后评估解除

#### LossCircuitBreaker

```python
class LossCircuitBreaker:
    def __init__(
        self,
        consecutive_loss_days: int = 3,
        position_reduction_ratio: float = 0.5,
        redis_bus: Optional[IRedisStateBus] = None,
    ) -> None: ...

    def update_daily_pnl(self, date: str, pnl: float) -> None:
        """更新每日PnL，检测连续亏损"""

    @property
    def is_circuit_break_active(self) -> bool:
        """熔断是否激活"""

    def get_position_reduction_ratio(self) -> float:
        """获取降仓比例"""
```

- **业务说明**：连续N天亏损时自动降仓至50%，发布WARNING告警
- **前置条件**：每日更新PnL数据
- **后置条件**：熔断激活时返回降仓比例，发布system:alert WARNING

#### MemoryMonitor

```python
class MemoryMonitor:
    def __init__(
        self,
        warning_threshold_gb: float = 1.5,
        critical_threshold_gb: float = 2.0,
        check_interval_seconds: float = 60.0,
        redis_bus: Optional[IRedisStateBus] = None,
    ) -> None: ...

    async def check(self) -> MemoryStatus:
        """检查内存占用，返回状态"""

    @property
    def should_degrade(self) -> bool:
        """是否需要降级（停止L5 RL训练）"""
```

- **业务说明**：监控内存占用，超1.5GB告警，超2GB触发降级
- **前置条件**：psutil可用
- **后置条件**：超阈值时发布system:alert，should_degrade返回True时停止L5 RL训练

#### L4HeartbeatPublisher

```python
class L4HeartbeatPublisher:
    def __init__(self, redis_bus: IRedisStateBus, interval_seconds: float = 30.0) -> None: ...

    async def start(self) -> None:
        """启动心跳发布循环"""

    async def stop(self) -> None:
        """停止心跳发布"""
```

- **业务说明**：L4 daemon每30秒发布心跳到Redis
- **前置条件**：redis_bus可用
- **后置条件**：Redis中l4:heartbeat键定期更新

#### L4Watchdog（Orchestrator内）

```python
class L4Watchdog:
    def __init__(
        self,
        heartbeat_timeout_seconds: float = 90.0,
        max_restart_per_hour: int = 3,
        redis_bus: Optional[IRedisStateBus] = None,
    ) -> None: ...

    async def monitor_loop(self, l4_process: multiprocessing.Process, restart_fn: Callable) -> None:
        """监控L4进程存活状态，异常退出时自动重启"""

    def should_restart(self) -> bool:
        """是否允许重启（1小时内不超过3次）"""
```

- **业务说明**：监控L4进程存活和心跳，异常时自动重启
- **前置条件**：l4_process已启动
- **后置条件**：L4崩溃后60秒内自动重启，发布system:alert WARNING；1小时内重启超3次发布CRITICAL告警

#### DataValidator

```python
class DataValidator:
    def __init__(self, price_jump_threshold: float = 0.5, redis_bus: Optional[IRedisStateBus] = None) -> None: ...

    def validate(self, data_point: dict) -> ValidationResult:
        """校验数据质量：价格非负、时间戳递增、无异常跳变"""

    def check_continuity(self, last_timestamp: float, current_timestamp: float, expected_interval: float) -> bool:
        """检查时序数据连续性"""
```

- **业务说明**：入库前数据质量校验，防止脏数据进入系统
- **前置条件**：数据点包含price/timestamp字段
- **后置条件**：校验失败时拒绝入库，发布system:alert WARNING

#### DataBackfiller

```python
class DataBackfiller:
    def __init__(
        self,
        exchange_api: IOKXExchangeAPI,
        max_days: int = 7,
        rate_limiter: Optional[_RateLimiter] = None,
        redis_bus: Optional[IRedisStateBus] = None,
    ) -> None: ...

    async def backfill(self, symbol: str, start_time: float, end_time: float) -> int:
        """回填缺失时段数据，返回回填条数"""

    async def detect_and_fill_gaps(self, symbol: str, last_timestamp: float) -> int:
        """检测数据缺口并自动回填"""
```

- **业务说明**：数据源断线恢复后自动回填缺失数据
- **前置条件**：exchange_api可用，OKX REST API可达
- **后置条件**：回填数据经DataValidator校验后入库，与实时数据重叠时保留实时数据

#### POST /api/v1/config/verify-keys

- **接口签名**：`POST /api/v1/config/verify-keys`，请求体`{api_key: str, secret: str, passphrase: str, sandbox: bool}`，返回`{valid: bool, error: str | null}`
- **业务说明**：验证API Key有效性，通过OKX Demo Trading环境验证
- **前置条件**：API Key三元组完整
- **后置条件**：验证成功返回valid=True；失败返回valid=False和具体错误原因
- **异常映射**：网络超时→"验证超时，请检查网络连接"；签名失败→"API Key无效"；权限不足→"API Key权限不足"

#### GET /api/v1/config/keys-status

- **接口签名**：`GET /api/v1/config/keys-status`，返回`{configured: bool, verified: bool, exchange: str}`
- **业务说明**：查询API Key配置状态，用于Onboarding引导判断
- **前置条件**：无（公开端点）
- **后置条件**：configured=True表示已配置API Key，verified=True表示已验证

#### GET /api/v1/audit/logs

- **接口签名**：`GET /api/v1/audit/logs?start_time=ISO8601&end_time=ISO8601&operation_type=str&page=int&page_size=int`，返回`{total: int, logs: List[AuditLogEntry]}`
- **业务说明**：审计日志查询，支持时间范围和操作类型筛选
- **前置条件**：JWT认证，role=admin或observer
- **后置条件**：返回分页审计日志列表
- **异常映射**：查询范围超30天→400"查询范围过大，请缩小至30天内"

#### GET /api/v1/audit/logs/export

- **接口签名**：`GET /api/v1/audit/logs/export?start_time=ISO8601&end_time=ISO8601&operation_type=str`，返回CSV文件流
- **业务说明**：导出审计日志为CSV格式
- **前置条件**：JWT认证，role=admin
- **后置条件**：下载CSV文件

#### GET /api/v1/startup/status

- **接口签名**：`GET /api/v1/startup/status`，返回`{steps: List[CheckStepResult], all_passed: bool, degraded_mode: bool}`
- **业务说明**：查询启动自检进度，用于前端StartupProgress组件
- **前置条件**：JWT认证
- **后置条件**：返回5步自检结果

#### GET /api/v1/positions（扩展）

- **接口签名**：`GET /api/v1/positions`，返回`List[PositionData]`（从Redis读取真实数据）
- **业务说明**：返回真实持仓数据，替代当前空数组
- **前置条件**：JWT认证
- **后置条件**：返回从Redis execution:positions读取的持仓列表

#### POST /api/v1/auth/change-password

- **接口签名**：`POST /api/v1/auth/change-password`，请求体`{old_password: str, new_password: str}`，返回`{ok: bool}`
- **业务说明**：修改密码，首次登录强制修改时使用
- **前置条件**：JWT认证
- **后置条件**：密码修改成功，EncryptedFileStore标记password_changed=True

## 2.3 数据模型

### 2.3.1 设计目标

1. 支持前端JWT认证的token生命周期管理，token仅存储在内存中
2. 支持RBAC角色权限管理，3种角色对应不同API端点访问权限
3. 支持Greeks真实数据的缓存和TTL管理
4. 支持审计日志的结构化查询和导出
5. 支持L4心跳和看门狗的状态管理
6. 与存量数据格式向后兼容

### 2.3.2 模型实现

```plantuml
@startuml

class AuthToken {
    access_token: str
    refresh_token: str
    token_type: str
    expires_in: int
    role: str
    must_change_password: bool
}

class GreeksData {
    delta: float
    gamma: float
    theta: float
    vega: float
    dte: float
    is_valid: bool
    source: str
    cached_at: float
}

class ValidationResult {
    is_valid: bool
    errors: list[str]
    warnings: list[str]
}

class MemoryStatus {
    used_gb: float
    total_gb: float
    percent: float
    level: str
    should_degrade: bool
}

class AuditLogEntry {
    timestamp: str
    operation_type: str
    operator: str
    role: str
    action: str
    target: str
    result: str
    detail: str
}

class FlashCrashState {
    is_active: bool
    trigger_price: float
    trigger_time: float
    current_price: float
    duration_seconds: float
}

class L4WatchdogState {
    is_alive: bool
    last_heartbeat: float
    restart_count: int
    last_restart_time: float
    is_auto_restart_enabled: bool
}

class PositionData {
    schema_version: str
    symbol: str
    account_type: str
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

PositionData --> GreeksData : greeks填充
AuthToken --> AuditLogEntry : operator记录

@enduml
```

**对象创建和销毁策略**：
- AuthToken：前端登录时创建，存储在AuthStore（内存），页面刷新时销毁需重新登录
- GreeksData：GreeksProvider每次查询创建，缓存TTL=300s，过期后重新获取
- ValidationResult：DataValidator每次校验创建，短期生命周期
- MemoryStatus：MemoryMonitor每次检查创建，短期生命周期
- FlashCrashState：FlashCrashDetector内部维护，通过is_flash_crash_active暴露
- L4WatchdogState：L4Watchdog内部维护，通过monitor_loop更新

**持久化策略**：
- AuthToken：不持久化，内存存储，进程重启后失效
- AuditLogEntry：写入JSONL文件（已有PersistenceStore.append_audit_log），新增query_audit_logs方法支持查询
- PositionData：L4 daemon定期发布到Redis execution:positions键，API Gateway从Redis读取
- GreeksData：GreeksProvider内存缓存，不持久化

## 2.4 各模块增量设计详细说明

### 2.4.1 P0-01/P0-02: 前端JWT认证与登录页面

**设计决策**：AuthStore作为Zustand store管理token，而非使用React Context，因为Zustand可在非组件代码（api/client.ts）中直接访问，避免prop drilling。

**实现方案**：

1. **AuthStore**：新增`frontend/src/stores/authStore.ts`
   - 状态：accessToken, refreshToken, role, mustChangePassword
   - 方法：setTokens, clearTokens, isAuthenticated
   - token存储在Zustand store内存中，不使用localStorage/sessionStorage

2. **api/client.ts改造**：
   - request函数从AuthStore读取accessToken，注入Authorization: Bearer {token} header
   - 401响应拦截：尝试refresh→成功则重试→失败则clearTokens+跳转/login
   - 错误响应解析：提取code/message/detail字段，传递给ErrorCodeMapper

3. **LoginPage**：新增`frontend/src/pages/login/LoginPage.tsx`
   - 用户名+密码表单，调用api.login
   - 登录成功后AuthStore.setTokens，跳转原始目标页
   - mustChangePassword=True时跳转修改密码模态框

4. **AuthGuard**：新增`frontend/src/components/shared/AuthGuard.tsx`
   - 包裹AppShell，检查AuthStore.isAuthenticated
   - 未认证时重定向/login
   - /login和/onboarding路由免守卫

5. **App.tsx路由扩展**：
   - 新增/login路由→LoginPage
   - 新增/onboarding路由→OnboardingPage
   - AppShell外层包裹AuthGuard

**约束**：
- token禁止存储在localStorage/sessionStorage（安全约束）
- refresh token同样仅内存存储
- WS连接需在认证后建立，WS端点需增加JWT校验

### 2.4.2 P0-03: API Key输入可操作

**设计决策**：API Key验证通过OKX Demo Trading环境，避免在实盘环境验证导致密钥泄露风险。验证成功后加密存储到EncryptedFileStore。

**实现方案**：

1. **AddExchangeKeyModal**：新增`frontend/src/components/shared/AddExchangeKeyModal.tsx`
   - 3个输入框：API Key / Secret Key / Passphrase
   - "验证"按钮调用api.verifyKeys
   - 验证成功后自动调用api.updateConfig保存
   - 验证失败展示具体错误

2. **POST /api/v1/config/verify-keys**：
   - 接收API Key三元组+sandbox标志
   - 创建临时OKXAdapter(sandbox=True)
   - 调用get_account_config验证
   - 验证成功返回{valid: True}，失败返回{valid: False, error: "具体原因"}
   - 不保存API Key到任何位置（仅验证）

3. **SystemSettings改造**：
   - "Add Exchange Key"按钮onClick打开AddExchangeKeyModal
   - API Key展示区域从readOnly input改为遮罩显示+删除按钮
   - 新增验证状态标识

**约束**：
- API Key验证请求必须通过HTTPS
- 验证端点不记录API Key明文到日志
- structlog配置redact_fields=["api_key", "secret", "passphrase"]

### 2.4.3 P0-04/P0-05: PositionTracker Greeks真实化与持仓API

**设计决策**：GreeksProvider作为独立组件注入ExecutionEngineV2，优先从OKX API获取真实Greeks，降级到BlackScholesPricer计算，最终降级到安全模式。此设计将Greeks获取逻辑与PositionTracker解耦，便于测试和替换。

**实现方案**：

1. **GreeksProvider**：新增`src/layer4_execution/greeks_provider.py`
   - get_greeks(symbol, entry_price) → GreeksData
   - 内部缓存：Dict[str, Tuple[GreeksData, float]]，TTL=300s
   - 优先级：OKX API → BS计算 → 标记is_valid=False
   - OKX API：调用OKXAdapter.get_positions获取含Greeks的持仓数据
   - BS计算：使用BlackScholesPricer，输入S/K/T/sigma从市场数据获取

2. **ExecutionEngineV2改造**：
   - 构造函数新增greeks_provider: Optional[GreeksProvider]参数
   - on_fill前调用greeks_provider.get_greeks填充PositionData的Greeks字段
   - GreeksData.is_valid=False时发布system:alert CRITICAL，进入安全模式

3. **GET /api/v1/positions改造**：
   - L4 daemon在主循环中每check_interval发布PositionTracker.get_snapshot()到Redis execution:positions键
   - API Gateway从Redis读取execution:positions键，解析返回
   - Redis不可用时返回空数组+降级提示

4. **L4 daemon心跳与持仓发布**：
   - _l4_daemon_main主循环中每30秒发布l4:heartbeat
   - 每check_interval发布execution:positions到Redis

**约束**：
- Greeks缺失时禁止执行依赖Greeks的风控判断（安全模式）
- Greeks缓存TTL=300s，超过TTL需重新获取
- OKX API返回的Greeks可能为0（深度虚值期权），需与缺失区分

### 2.4.4 P0-06: L4看门狗

**设计决策**：看门狗在Orchestrator主进程中运行，利用multiprocessing.Process.is_alive()检测进程存活，结合Redis心跳检测进程健康。双层检测机制确保进程崩溃和僵尸进程都能被发现。

**实现方案**：

1. **L4HeartbeatPublisher**：新增`src/layer4_execution/l4_heartbeat_publisher.py`
   - L4 daemon主循环中每30秒发布l4:heartbeat到Redis
   - 同时发布execution:positions到Redis

2. **L4Watchdog**：新增`src/infrastructure/l4_watchdog.py`
   - monitor_loop协程：每30秒检查_l4_process.is_alive()
   - 进程退出：检查1小时内重启次数，<3次则重启，>=3次发布CRITICAL告警
   - 心跳超时：90秒无心跳视为不健康，终止并重启
   - 重启后等待新L4进程发布心跳

3. **Orchestrator改造**：
   - run()中启动_l4_watchdog_loop协程
   - _l4_watchdog_loop调用L4Watchdog.monitor_loop
   - 重启逻辑：调用_start_l4_daemon()

**约束**：
- L4重启后需先同步OKX订单状态再恢复交易（OrderStatusSynchronizer）
- 1小时内重启超3次停止自动重启，需人工介入
- Windows平台multiprocessing.Process可能不设置is_alive()，需额外心跳检测

### 2.4.5 P0-07: 错误提示友好化

**设计决策**：后端返回结构化错误码，前端ErrorCodeMapper统一映射为中文提示。ErrorBoundary捕获渲染错误，防止白屏。双层错误处理确保API错误和渲染错误都有友好提示。

**实现方案**：

1. **后端结构化错误**：
   - API Gateway所有HTTPException统一格式：{code: str, message: str, detail: str}
   - code为业务错误码（如"AUTH_INVALID_CREDENTIALS"、"MARGIN_EXCEEDED"）
   - message为中文业务描述
   - detail为技术细节（可选）

2. **ErrorCodeMapper**：新增`frontend/src/utils/ErrorCodeMapper.ts`
   - OKX错误码映射表：51001→"账户余额不足"，51002→"API Key无效"等
   - HTTP状态码映射：401→"登录已过期"，403→"权限不足"，429→"请求过于频繁"，5xx→"系统繁忙"
   - 业务错误码映射：MARGIN_EXCEEDED→"保证金不足"，MMP_FROZEN→"做市保护已触发"

3. **ErrorBoundary**：新增`frontend/src/components/shared/ErrorBoundary.tsx`
   - 捕获子组件渲染错误
   - 展示友好错误页面："页面加载异常，请刷新重试"
   - 提供"刷新页面"按钮

4. **api/client.ts改造**：
   - request函数解析错误响应的code/message/detail
   - 401拦截→refresh→重试→失败跳转/login
   - 非401错误通过ErrorCodeMapper映射后throw

**约束**：
- 禁止直接展示技术错误信息（如"500 Internal Server Error"）
- 所有面向用户的错误提示必须为中文
- 错误提示需包含建议操作（如"请检查API Key配置"）

### 2.4.6 P0-08: 默认密码安全化

**设计决策**：三层防护确保默认密码不被使用：部署时检查、首次登录强制修改、运行时检测。EncryptedFileStore存储password_changed标志，确保跨重启持久化。

**实现方案**：

1. **deploy.sh改造**：
   - 检查AVV_ADMIN_PASSWORD环境变量
   - 值为"admin"或空时拒绝启动，输出提示
   - 提供交互式密码输入（read -s）

2. **AuthService扩展**：
   - authenticate方法增加默认密码检测
   - 使用默认密码登录时返回AuthToken(must_change_password=True)
   - 新增change_password方法

3. **POST /api/v1/auth/change-password**：
   - 验证旧密码
   - 更新密码哈希
   - EncryptedFileStore.set("password_changed", "true")

4. **PasswordChangeModal**：新增`frontend/src/components/shared/PasswordChangeModal.tsx`
   - 旧密码+新密码+确认密码表单
   - mustChangePassword=True时不可关闭，强制修改
   - 修改成功后跳转Dashboard

5. **API Gateway on_startup改造**：
   - 注册admin用户后检查password_changed标志
   - 未修改默认密码时日志记录WARNING

**约束**：
- 新密码不可为"admin"
- 新密码长度至少8位
- 密码修改后旧token不失效（当前token存储在内存字典中，可通过遍历清除）

### 2.4.7 P1-01: Onboarding引导流程

**设计决策**：Onboarding流程在AppShell初始化时检测API Key配置状态，未配置时重定向/onboarding。OnboardingPage为3步引导流程，完成后跳转Dashboard。

**实现方案**：

1. **GET /api/v1/config/keys-status**：
   - 检查EncryptedFileStore中okx.api_key是否存在
   - 返回{configured: bool, verified: bool}

2. **OnboardingPage**：新增`frontend/src/pages/onboarding/OnboardingPage.tsx`
   - Step 1: 欢迎页+API Key输入（复用AddExchangeKeyModal）
   - Step 2: API Key验证+加密保存
   - Step 3: 启动系统+自检进度展示（复用StartupProgress）

3. **AppShell认证检测**：
   - useEffect中调用GET /api/v1/config/keys-status
   - configured=False时重定向/onboarding
   - configured=True但未登录时重定向/login

### 2.4.8 P1-02: 告警中心页面

**设计决策**：告警数据通过Redis system:alert频道实时推送到前端，AlertStore按级别分类存储。CRITICAL告警弹窗通知确保不被忽略。

**实现方案**：

1. **useAlertStore**：新增`frontend/src/stores/alertStore.ts`
   - 状态：alerts: AlertEntry[], 按级别分类
   - 方法：addAlert, dismissAlert, clearAll
   - CRITICAL告警触发弹窗

2. **AlertCenterPage**：新增`frontend/src/pages/alerts/AlertCenterPage.tsx`
   - 告警列表：CRITICAL置顶，按时间倒序
   - 筛选：级别（CRITICAL/WARNING/INFO）、模块、时间范围
   - 每条告警附带建议操作按钮
   - 30天前已处理告警自动归档

3. **CRITICAL弹窗**：新增`frontend/src/components/shared/CriticalAlertModal.tsx`
   - CRITICAL告警到达时自动弹出
   - 展示告警内容和建议操作
   - 不可关闭直到用户确认

4. **WS订阅增强**：
   - initWsSubscriptions中增加system:alert频道订阅
   - 告警消息路由到useAlertStore.addAlert

### 2.4.9 P1-04/P1-05: 闪崩与流动性枯竭保护

**设计决策**：FlashCrashDetector和LiquidityDroughtDetector作为独立组件，通过Redis system:alert发布告警，通过标志位控制ExecutionEngineV2的开仓权限。不修改主执行路径代码，仅增加前置检查。

**实现方案**：

1. **FlashCrashDetector**：新增`src/layer4_execution/flash_crash_detector.py`
   - update_price(price, timestamp)更新价格窗口
   - 1分钟滑动窗口检测价格下跌超5%
   - 激活时can_open_new_position()返回False
   - 保护持续至少5分钟
   - 发布system:alert CRITICAL

2. **LiquidityDroughtDetector**：新增`src/layer4_execution/liquidity_drought_detector.py`
   - update_orderbook(orderbook)更新价差基准
   - 价差超正常值3倍时激活
   - 激活时通知PeggedSOR暂停挂单
   - 发布system:alert WARNING

3. **ExecutionEngineV2改造**：
   - execute_order入口增加flash_crash_detector.can_open_new_position()检查
   - 闪崩激活时仅允许平仓和Doom Hedge操作

### 2.4.10 P1-06/P1-07: 数据回填与质量校验

**设计决策**：DataValidator在数据入库前校验，DataBackfiller在检测到缺口时自动回填。回填请求低优先级，遵守OKX REST API限流约束。

**实现方案**：

1. **DataValidator**：新增`src/layer1_ingestion/data_validator.py`
   - validate(data_point)校验：价格非负、时间戳递增、无异常跳变（>50%标记）
   - check_continuity检测数据连续性
   - 校验失败发布system:alert WARNING

2. **DataBackfiller**：新增`src/layer1_ingestion/data_backfiller.py`
   - detect_and_fill_gaps(symbol, last_timestamp)检测缺口并回填
   - 遵守OKX REST API限流（20req/2s），回填请求排队
   - 回填数据经DataValidator校验后入库
   - 与实时数据重叠时保留实时数据

3. **DataIngestor改造**：
   - fetch_all后调用DataValidator.validate
   - 定期（每5分钟）调用DataBackfiller.detect_and_fill_gaps

### 2.4.11 P1-08: RBAC权限管理

**设计决策**：在AuthService的_TokenEntry中增加role字段，API Gateway中间件增加RBAC校验。3种角色对应不同API端点访问权限，通过角色-端点映射表控制。

**实现方案**：

1. **AuthService扩展**：
   - _TokenEntry增加role: str字段
   - register_user增加role参数，默认"admin"
   - authenticate返回AuthToken增加role字段
   - validate_token返回(username, role)元组

2. **RBAC映射表**：
   - admin：全部端点
   - trader：交易相关+查看，排除用户管理
   - observer：仅查看（GET请求），排除Kill Switch/配置修改/交易操作

3. **API Gateway中间件改造**：
   - auth_and_rate_limit_middleware增加RBAC校验
   - 从validate_token获取role
   - 检查role是否有权访问当前端点
   - 无权限返回403 Forbidden

### 2.4.12 P1-10: 连续亏损熔断

**设计决策**：LossCircuitBreaker独立于RLOptimizer，每日检查组合PnL，连续N天亏损时自动降仓。降仓通过ExecutionEngineV2执行。

**实现方案**：

1. **LossCircuitBreaker**：新增`src/layer4_execution/loss_circuit_breaker.py`
   - update_daily_pnl(date, pnl)记录每日PnL
   - 连续N天（默认3天）亏损时激活熔断
   - 激活时get_position_reduction_ratio()返回0.5
   - 发布system:alert WARNING

2. **L4 daemon集成**：
   - 每日结算时调用loss_circuit_breaker.update_daily_pnl
   - 熔断激活时执行降仓操作

### 2.4.13 P1-12/P1-13: L4心跳与内存监控

**设计决策**：L4心跳通过Redis键值对实现，Orchestrator定期检查时间戳判断超时。MemoryMonitor使用psutil检测内存占用，超阈值时通过Redis发布降级指令。

**实现方案**：

1. **L4HeartbeatPublisher**：见2.4.4节

2. **MemoryMonitor**：新增`src/infrastructure/memory_monitor.py`
   - check()返回MemoryStatus
   - 超1.5GB发布system:alert WARNING
   - 超2GB发布system:alert CRITICAL + should_degrade=True
   - Orchestrator收到降级信号后停止L5 RL训练

3. **Orchestrator集成**：
   - _system_subscriber增加memory:degrade频道订阅
   - 收到降级信号后停止L5 RL训练循环
   - 内存恢复后自动恢复L5

### 2.4.14 P1-14/P1-15: 审计日志查询与启动状态可视化

**设计决策**：审计日志查询通过新增API端点实现，PersistenceStore增加query_audit_logs方法。启动状态通过Redis键值对共享，API Gateway读取后返回前端。

**实现方案**：

1. **PersistenceStore扩展**：
   - 新增query_audit_logs(start_time, end_time, operation_type, page, page_size)方法
   - 读取JSONL文件，按条件筛选
   - 返回分页结果

2. **GET /api/v1/audit/logs**：
   - 调用PersistenceStore.query_audit_logs
   - RBAC校验：admin/observer可访问

3. **GET /api/v1/audit/logs/export**：
   - 调用PersistenceStore.query_audit_logs
   - 转换为CSV格式返回
   - RBAC校验：仅admin可访问

4. **GET /api/v1/startup/status**：
   - 从Redis读取startup:check_result键
   - StartupSelfTest完成后写入Redis

5. **StartupProgress**：新增`frontend/src/components/shared/StartupProgress.tsx`
   - 展示5步自检进度
   - 每步通过/失败状态
   - 失败步骤标红并显示原因