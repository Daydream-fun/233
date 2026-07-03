# **1. 组件定位**

## **1.1 核心职责**

本组件负责识别AVV量化期权交易系统前端与后端之间的所有不对齐问题，定义修复需求，实现前后端接口、数据类型、交互流程的完全一致。

## **1.2 核心输入**

1. **后端API端点清单**：api_gateway.py中28个REST端点+1个WS端点的完整签名、请求体、响应体
2. **前端API调用清单**：client.ts中20个API调用方法的路径、参数、返回类型
3. **前端页面清单**：App.tsx中9个路由页面的数据消费和操作触发
4. **前端Store清单**：8个Zustand Store的数据源映射和WS订阅
5. **后端数据模型**：models/目录下PositionData、RLParams、RegimeOutput等核心数据结构
6. **前端类型定义**：types/index.ts中所有TypeScript接口定义

## **1.3 核心输出**

1. **P0断裂需求**：前端调用后端无法正确响应、或后端返回数据前端无法正确解析的对齐问题
2. **P1缺失需求**：后端有功能但前端无对应UI、或前端有UI但后端无数据支撑的对齐问题
3. **P2不一致需求**：数据格式/字段名/枚举值不匹配的对齐问题
4. **P3优化需求**：缓存策略、加载状态、重复处理等体验优化

## **1.4 职责边界**

1. **不负责**：具体技术实现方案（由design.md负责）
2. **不负责**：任务拆解和编码排期（由tasks.md负责）
3. **不负责**：product_delivery_gaps规格中已覆盖的非对齐类需求（如Greeks硬编码、L4看门狗等后端内部问题）
4. **负责**：仅聚焦前后端交互边界的对齐问题——API契约、WS消息、数据类型、认证流程

# **2. 领域术语**

**前后端对齐（Frontend-Backend Alignment）**
: 前端API调用与后端REST端点在路径、方法、请求体、响应体上完全匹配，数据类型字段名和枚举值一致，WS频道订阅与发布对应，认证流程端到端闭环的状态。

**API契约（API Contract）**
: 前后端约定的REST端点规范，包括HTTP方法、路径、请求体Schema、响应体Schema、错误码。契约不一致将导致前端调用失败或数据解析错误。

**WS频道映射（WS Channel Mapping）**
: 后端Redis Pub/Sub频道→API Gateway WS转发→前端WS订阅的完整链路。频道名不匹配将导致前端收不到实时数据。

**字段名映射（Field Name Mapping）**
: 后端Python数据类字段名（snake_case）与前端TypeScript接口字段名的一致性。字段名不匹配将导致前端读取undefined值。

**枚举值映射（Enum Value Mapping）**
: 后端Python枚举值与前端TypeScript字面量联合类型的一致性。枚举值不匹配将导致前端条件判断失效。

**独立请求函数（Orphaned Request Function）**
: 前端页面中绕过统一API客户端（client.ts）直接调用fetch的函数，缺少401自动刷新、错误码映射、token注入等统一处理。

# **3. 角色与边界**

## **3.1 核心角色**

- **前端开发者**：根据对齐需求修复前端API调用、类型定义、WS订阅、Store映射
- **后端开发者**：根据对齐需求修复后端端点签名、响应格式、Redis频道命名、认证中间件

## **3.2 外部系统**

- **OKX v5 API**：后端通过OKXAdapter获取的数据，前端通过后端API间接消费，需确保数据格式端到端一致
- **Redis Pub/Sub**：后端层间数据路由的消息总线，API Gateway订阅并转发至前端WS，频道命名必须对齐

## **3.3 交互上下文**

```plantuml
@startuml
left to right direction

actor "前端开发者" as fe_dev
actor "后端开发者" as be_dev

rectangle "前后端对齐" as alignment {
    usecase "API契约对齐\n(路径/方法/请求/响应)" as api
    usecase "WS频道对齐\n(Redis→WS→Store)" as ws
    usecase "数据类型对齐\n(字段名/枚举值/精度)" as dtype
    usecase "认证流程对齐\n(JWT/刷新/登出)" as auth
    usecase "错误处理对齐\n(错误码/中文映射)" as err
}

cloud "OKX v5 API" as okx
database "Redis" as redis

fe_dev --> api : 修复前端调用
fe_dev --> ws : 修复WS订阅
fe_dev --> dtype : 修复TS类型
be_dev --> api : 修复端点签名
be_dev --> ws : 修复频道命名
be_dev --> auth : 修复认证中间件

alignment --> okx : 数据源头
alignment --> redis : 消息路由

@enduml
```

# **4. DFX约束**

## **4.1 性能**

1. 前后端对齐修复不得引入额外网络往返（如字段名映射应在编译期完成，不得运行时转换）
2. WS频道对齐修复不得增加消息延迟（psubscribe替代subscribe不得影响消息传递速度）

## **4.2 可靠性**

1. 字段名/枚举值修复必须保证向后兼容，不得破坏已有的751个通过测试
2. API契约变更必须同时更新前端类型定义和后端Pydantic模型

## **4.3 安全性**

1. WS端点对齐修复必须增加JWT认证，未认证WS连接必须被拒绝
2. AuditLogPage独立request函数修复必须使用统一客户端，确保token注入和401处理

## **4.4 可维护性**

1. 前端所有API调用必须通过client.ts统一入口，禁止页面级独立request函数
2. 后端所有新增/变更端点必须同步更新前端TypeScript类型定义

## **4.5 兼容性**

1. 字段名变更必须提供过渡期兼容（同时接受新旧字段名），过渡期至少一个大版本
2. 枚举值变更必须提供前端映射层，不得直接修改字面量值

# **5. 核心能力**

## **5.1 API端点覆盖率对齐**

### **5.1.1 业务规则**

1. **RlParams字段名对齐规则**：前端RlParams接口的字段名必须与后端RlConfigUpdate模型的字段名完全一致，当前存在4处不匹配必须修复
   - 验收条件：[前端调用api.updateRlParams({hmm_smoothing: 1.0})] → [后端RlConfigUpdate正确解析hmm_smoothing_coefficient字段]

2. **后端端点前端覆盖规则**：后端已实现的REST端点，前端必须有对应的API调用方法或明确的"不调用"理由
   - 验收条件：[审计GET /api/v1/config/risk端点] → [前端有对应调用或文档说明为何不需要]

3. **前端调用后端存在规则**：前端API调用方法调用的端点，后端必须已实现且签名匹配
   - 验收条件：[前端api.getAuditLogs调用] → [后端GET /api/v1/audit/logs端点存在且响应格式匹配]

4. **Onboarding启动系统规则**：OnboardingPage Step 3必须调用POST /api/v1/start端点触发系统启动
   - 验收条件：[用户完成Onboarding Step 3点击START] → [前端调用api.startSystem()，后端收到system:start信号]

5. **禁止项**：禁止前端页面绕过统一API客户端直接调用fetch
   - 验收条件：[全局搜索前端代码中的fetch调用] → [除client.ts外无其他fetch调用]

### **5.1.2 交互流程**

```plantuml
@startuml
participant "前端" as fe
participant "client.ts" as api
participant "API Gateway" as be

fe -> api : api.updateRlParams({hmm_smoothing_coefficient: 1.0})
api -> be : POST /api/v1/rl/params
be -> be : RlConfigUpdate解析
be --> api : 200 OK + 更新后的RL参数
api --> fe : RlParams对象

note over fe,be: 修复前：前端发送hmm_smoothing，后端无法解析\n修复后：字段名一致，请求成功

@enduml
```

### **5.1.3 异常场景**

1. **RlParams字段名不匹配**
   - 触发条件：前端发送hmm_smoothing字段，后端RlConfigUpdate无此字段定义
   - 系统行为：后端Pydantic模型exclude_none=True后该字段被忽略，RL参数更新静默失败
   - 用户感知：前端显示参数已更新，但后端实际未更新，参数回退到旧值

2. **AuditLogPage独立request无401处理**
   - 触发条件：用户长时间未操作，token过期后访问审计日志页面
   - 系统行为：独立request函数直接throw Error("HTTP 401")，无token刷新逻辑
   - 用户感知：审计日志页面显示"加载失败"，无自动跳转登录页

## **5.2 WebSocket频道覆盖率对齐**

### **5.2.1 业务规则**

1. **Redis订阅模式对齐规则**：API Gateway的Redis订阅必须使用psubscribe模式订阅频道前缀，确保所有子频道消息都能转发至前端WS
   - 验收条件：[后端L2发布hmm:regime消息到Redis] → [API Gateway收到消息并广播至前端WS] → [前端HmmStore更新]

2. **WS频道命名一致性规则**：后端Redis频道名、API Gateway WS转发channel字段、前端WS订阅prefix必须三方一致
   - 验收条件：[审计三方频道命名] → [后端发布hmm:regime → WS转发channel="hmm:regime" → 前端subscribe("hmm:")匹配成功]

3. **WS端点认证规则**：WS连接必须要求JWT认证，未认证连接必须被拒绝
   - 验收条件：[未携带token的WS连接请求] → [服务端关闭连接，返回4401]

4. **禁止项**：禁止API Gateway使用subscribe订阅精确频道名（如subscribe("hmm")），必须使用psubscribe订阅模式频道（如psubscribe("hmm:*")）
   - 验收条件：[检查_redis_listener代码] → [使用psubscribe而非subscribe]

### **5.2.2 交互流程**

```plantuml
@startuml
participant "L2 HMM Engine" as l2
participant "Redis" as redis
participant "API Gateway" as gw
participant "前端WS" as ws
participant "HmmStore" as store

l2 -> redis : PUBLISH hmm:regime {payload}
redis -> gw : psubscribe("hmm:*") 匹配
gw -> gw : 解析channel="hmm:regime"
gw -> ws : broadcast({channel: "hmm:regime", payload})
ws -> store : subscribe("hmm:") 前缀匹配
store -> store : setState(payload)

note over redis,gw: 修复前：subscribe("hmm")无法匹配hmm:regime\n修复后：psubscribe("hmm:*")匹配所有子频道

@enduml
```

### **5.2.3 异常场景**

1. **Redis subscribe无法匹配子频道**
   - 触发条件：API Gateway使用subscribe("hmm")订阅，后端层发布到hmm:regime子频道
   - 系统行为：Redis Pub/Sub精确匹配模式下，subscribe("hmm")仅接收channel="hmm"的消息，hmm:regime消息被丢弃
   - 用户感知：前端HMM Regime Matrix始终显示默认均匀分布(0.25/0.25/0.25/0.25)，无实时更新

2. **WS未认证连接**
   - 触发条件：恶意用户直接连接ws://host/ws获取实时交易数据
   - 系统行为：当前WS端点无认证，连接直接建立，可接收所有广播消息
   - 用户感知：无感知，但存在数据泄露风险

## **5.3 数据类型一致性对齐**

### **5.3.1 业务规则**

1. **RlParams字段名对齐规则**：前端TypeScript RlParams接口的字段名必须与后端RlConfigUpdate Pydantic模型的字段名完全一致
   - 验收条件：[对比前端RlParams与后端RlConfigUpdate] → [所有字段名一一对应，无遗漏无多余]

   具体不匹配清单：
   | 前端字段名 | 后端字段名 | 状态 |
   |-----------|-----------|------|
   | hmm_smoothing | hmm_smoothing_coefficient | 不匹配 |
   | kama_sensitivity | kama_efficiency_sensitivity | 不匹配 |
   | iv_delta_slope | iv_delta_slope | 匹配 |
   | max_margin_ratio | max_margin_ratio | 匹配 |
   | max_delta_abs | max_delta_abs | 匹配 |
   | profit_take_threshold | （后端无此字段） | 前端多余 |
   | obi_sniper_threshold | （后端无此字段） | 前端多余 |
   | （前端无此字段） | soft_update_tau | 后端多余 |
   | （前端无此字段） | prior_strength_alpha | 后端多余 |

2. **OrderSide枚举值对齐规则**：前端ExecutionEntry.side的枚举值必须与后端OrderSide枚举值一致
   - 验收条件：[后端返回side="buy"] → [前端ExecutionEntry.side类型能正确匹配]

   具体不匹配：
   | 前端值 | 后端值 | 差异 |
   |-------|-------|------|
   | "BUY" | "buy" | 大小写不一致 |
   | "SEL" | "sell" | 大小写不一致+缩写不同 |

3. **LogEntry level枚举对齐规则**：前端LogEntry.level与AlertStore.AlertLevel必须统一命名
   - 验收条件：[后端发布level="WARNING"] → [前端LogEntry.level能正确匹配]

   具体不匹配：
   | 前端LogEntry | AlertStore | 后端实际值 | 差异 |
   |-------------|-----------|-----------|------|
   | "WARN" | "WARNING" | "WARNING" | LogEntry缩写不一致 |
   | "CRIT" | "CRITICAL" | "CRITICAL" | LogEntry缩写不一致 |
   | "INFO" | "INFO" | "INFO" | 匹配 |
   | "DEBUG" | （无对应） | "DEBUG" | AlertStore缺少 |

4. **HmmState confidence字段类型对齐规则**：前端HmmState.confidence的类型定义必须与后端RegimeOutput.confidence的实际返回格式一致
   - 验收条件：[后端返回confidence=0.85（float）] → [前端HmmState.confidence: Record<string, number>能正确解析]

   具体不匹配：后端RegimeOutput.confidence为float（0.0-1.0），前端定义为Record<string, number>（字典），类型不匹配

5. **SystemConfig.exchange_api_keys语义对齐规则**：前端展示exchange→key映射，后端存储api_key→value映射，必须统一语义
   - 验收条件：[后端GET /api/v1/config返回exchange_api_keys] → [前端SystemSettings正确展示交易所密钥状态]

   具体不匹配：前端SystemSettings遍历exchange_api_keys展示exchange→key映射，但后端存储格式为{api_key: "...", secret: "...", passphrase: "..."}，前端会错误地将"api_key"显示为交易所名称

6. **Positions API响应格式对齐规则**：GET /api/v1/positions的响应格式必须与前端getPositions的返回类型any[]对齐，必须定义明确的PositionData TypeScript接口
   - 验收条件：[后端返回positions列表] → [前端有明确的TypeScript接口定义，字段名与后端PositionData一致]

7. **禁止项**：禁止前端使用any类型接收后端结构化数据
   - 验收条件：[检查前端types/index.ts] → [无any类型的API响应定义]

### **5.3.2 交互流程**

```plantuml
@startuml
start

:前端发送RL参数更新请求;
:api.updateRlParams({hmm_smoothing_coefficient: 1.0});

if (字段名与后端一致?) then (是)
    :后端正确解析并更新;
    :返回更新后的参数;
else (否)
    :后端exclude_none=True忽略未知字段;
    :参数更新静默失败;
    :前端显示旧值;
endif

stop
@enduml
```

### **5.3.3 异常场景**

1. **RlParams字段名不匹配导致静默失败**
   - 触发条件：前端发送hmm_smoothing=1.0，后端RlConfigUpdate无此字段
   - 系统行为：Pydantic model_dump(exclude_none=True)后该字段不存在，current.update(update)不包含该字段，RL参数文件未更新
   - 用户感知：CommandCenter显示参数已更新，但刷新页面后回退到旧值

2. **OrderSide枚举不匹配导致条件判断失效**
   - 触发条件：后端返回side="buy"，前端ExecutionEntry.side类型为"BUY"|"SEL"
   - 系统行为：前端条件判断`e.side === "BUY"`不匹配"buy"，方向显示错误
   - 用户感知：ActivityLog中交易方向显示异常或缺失

3. **exchange_api_keys语义不匹配导致显示错误**
   - 触发条件：后端返回exchange_api_keys: {api_key: "xxx", secret: "yyy", passphrase: "zzz"}
   - 系统行为：前端Object.entries遍历展示"api_key"→"xxx"作为交易所名称
   - 用户感知：SystemSettings显示交易所名称为"api_key"而非"OKX"

## **5.4 认证流程一致性对齐**

### **5.4.1 业务规则**

1. **AuthStore role字段规则**：AuthStore必须包含role字段，与后端_TokenEntry.scope字段对齐，支持RBAC权限控制
   - 验收条件：[用户登录成功] → [AuthStore存储role="admin"，前端可根据role控制UI可见性]

2. **WS端点JWT认证规则**：WS连接建立时必须验证JWT token，未认证连接必须被拒绝
   - 验收条件：[WS连接请求未携带有效token] → [服务端关闭连接]

3. **Auth中间件无认证放行规则**：后端auth_and_rate_limit_middleware当前对无Bearer token的请求放行（仅检查token有效性但不强制要求），必须改为强制认证
   - 验收条件：[请求未携带Authorization header] → [返回401 JSON响应]

4. **禁止项**：禁止Auth中间件对非PUBLIC_PATHS的未认证请求放行
   - 验收条件：[检查auth_and_rate_limit_middleware代码] → [无Bearer token时返回401而非放行]

### **5.4.2 交互流程**

```plantuml
@startuml
participant "前端" as fe
participant "WS Manager" as ws
participant "API Gateway" as gw

fe -> ws : new WebSocket(WS_BASE)
ws -> gw : WS连接请求（无token）
gw -> gw : 验证JWT token
alt token无效或缺失
    gw -> ws : 关闭连接(4401)
    ws -> fe : onclose事件
else token有效
    gw -> ws : 连接建立成功
    ws -> fe : onopen事件
end

@enduml
```

### **5.4.3 异常场景**

1. **Auth中间件未强制认证**
   - 触发条件：请求非PUBLIC_PATHS端点但未携带Authorization header
   - 系统行为：当前中间件仅检查"如果有Bearer token则验证"，无token时直接放行到后续处理
   - 用户感知：未登录用户可直接访问所有API端点（除login/refresh/health外）

2. **WS连接无认证**
   - 触发条件：恶意用户直接连接WS端点
   - 系统行为：ws.accept()直接建立连接，可接收所有广播消息
   - 用户感知：无感知，但存在数据泄露风险

## **5.5 错误处理一致性对齐**

### **5.5.1 业务规则**

1. **统一API客户端规则**：前端所有HTTP请求必须通过client.ts的request函数发起，禁止页面级独立request函数
   - 验收条件：[全局搜索前端代码] → [除client.ts外无其他fetch/XMLHttpRequest调用]

   具体问题：AuditLogPage.tsx第115-123行定义了独立的request函数，绕过了统一客户端

2. **后端结构化错误响应规则**：后端所有错误响应必须返回{code, message, detail}结构，前端ErrorCodeMapper必须覆盖所有后端错误码
   - 验收条件：[后端返回HTTPException] → [unified_http_exception_handler统一格式化为{code, message, detail}]

3. **Auth中间件401响应格式规则**：auth_and_rate_limit_middleware返回的401响应必须使用JSONResponse而非HTTPException，确保格式统一
   - 验收条件：[未认证请求返回401] → [响应体为{code: "TOKEN_EXPIRED", message: "登录已过期", detail: "..."}]

4. **禁止项**：禁止前端页面直接throw Error("HTTP ${status}")，必须通过ErrorCodeMapper映射为中文提示
   - 验收条件：[检查前端错误处理代码] → [所有错误消息为中文]

### **5.5.2 交互流程**

```plantuml
@startuml
participant "前端页面" as fe
participant "client.ts" as api
participant "ErrorCodeMapper" as mapper
participant "API Gateway" as be

fe -> api : api.getAuditLogs()
api -> be : GET /api/v1/audit/logs (Bearer token)
be --> api : 401 {code: "TOKEN_EXPIRED", message: "登录已过期"}
api -> api : 检测401，尝试refresh
alt refresh成功
    api -> be : 重试请求 (新token)
    be --> api : 200 OK
    api --> fe : 审计日志数据
else refresh失败
    api -> mapper : mapErrorCode("TOKEN_EXPIRED", 401)
    mapper --> api : "登录已过期"
    api -> fe : 清除token，跳转/login
end

note over fe,be: 修复前：AuditLogPage独立request无401处理\n修复后：使用统一客户端，自动刷新token

@enduml
```

### **5.5.3 异常场景**

1. **AuditLogPage独立request无token刷新**
   - 触发条件：token过期后访问审计日志页面
   - 系统行为：独立request函数直接throw Error("HTTP 401")，无refresh逻辑
   - 用户感知：审计日志页面显示"加载失败"，需手动刷新页面

2. **Auth中间件401响应格式不一致**
   - 触发条件：中间件返回JSONResponse({code, message, detail})，但某些端点使用HTTPException
   - 系统行为：unified_http_exception_handler会统一格式化，但中间件直接返回JSONResponse绕过了exception_handler
   - 用户感知：两种401响应格式可能不一致，前端解析可能出错

## **5.6 页面功能覆盖率对齐**

### **5.6.1 业务规则**

1. **PricingPage数据绑定规则**：PricingPage的OptionChain DataGrid必须绑定api.getOptionChain()返回的真实数据，Greeks Summary必须绑定api.getGreeks()返回的真实数据
   - 验收条件：[用户进入Pricing页面] → [OptionChain表格显示真实期权链数据，Greeks Summary显示真实Greeks值]

   具体问题：当前DataGrid data={[]}硬编码为空数组，Greeks Summary显示"—"占位符

2. **Positions页面规则**：前端必须有独立的持仓详情页面或组件，展示api.getPositions()返回的真实持仓数据
   - 验收条件：[用户查看持仓] → [展示合约ID、方向、数量、开仓均价、未实现盈亏、Greeks值]

   具体问题：前端有api.getPositions()调用但无对应页面展示

3. **Risk Config页面规则**：前端必须有Risk Config查看/编辑页面，调用GET /api/v1/config/risk端点
   - 验收条件：[用户进入Risk Config页面] → [展示strategy/execution/doom_hedge/rl配置]

   具体问题：后端有GET /api/v1/config/risk端点但前端无对应UI

4. **Health Check展示规则**：前端必须在SystemSettings或状态栏展示系统健康状态，调用GET /api/v1/health端点
   - 验收条件：[用户查看系统状态] → [展示Redis连接状态等健康信息]

5. **禁止项**：禁止前端页面展示硬编码占位数据
   - 验收条件：[检查PricingPage等页面] → [所有数据来自API调用或WS推送]

### **5.6.2 交互流程**

```plantuml
@startuml
participant "用户" as user
participant "PricingPage" as page
participant "client.ts" as api
participant "API Gateway" as be

user -> page : 进入Pricing页面
page -> api : api.getOptionChain()
api -> be : GET /api/v1/option-chain
be --> api : OptionQuote[]
api --> page : 期权链数据
page -> page : DataGrid渲染真实数据

page -> api : api.getGreeks()
api -> be : GET /api/v1/greeks
be --> api : GreeksVectorized
api --> page : Greeks数据
page -> page : Greeks Summary渲染真实值

note over page,be: 修复前：DataGrid data={[]}硬编码空数组\n修复后：绑定API返回的真实数据

@enduml
```

### **5.6.3 异常场景**

1. **PricingPage数据为空**
   - 触发条件：后端Redis中无strategy:option_chain或strategy:greeks数据
   - 系统行为：API返回空数组或空对象，前端显示空状态
   - 用户感知：Pricing页面显示"NO DATA AVAILABLE"

2. **Positions API返回空列表**
   - 触发条件：L4未启动或未发布execution:positions到Redis
   - 系统行为：API返回[]，前端显示"暂无持仓"
   - 用户感知：持仓区域显示空状态提示

## **5.7 状态管理一致性对齐**

### **5.7.1 业务规则**

1. **WS Store数据源映射规则**：前端Store的数据源必须与后端WS转发的Redis频道一一对应，Store字段必须与后端发布的数据结构一致
   - 验收条件：[审计stores/index.ts的initWsSubscriptions] → [每个subscribe的频道有对应后端Redis发布源]

2. **system:alert双重处理规则**：system:alert消息同时被system:和system:alert两个处理器捕获，必须确保不产生重复展示
   - 验收条件：[后端发布system:alert消息] → [ActivityLog新增一条日志 + AlertStore新增一条告警，无重复]

3. **ConfigStore双向绑定规则**：SystemSettings页面的配置修改必须实时同步到ConfigStore，ConfigStore变更必须触发API调用
   - 验收条件：[用户修改Redis Host并点击应用] → [ConfigStore更新 + api.updateConfig调用]

4. **StrategyStore数据源规则**：StrategyStore的agents列表必须从API获取而非前端硬编码
   - 验收条件：[用户进入Command Center] → [策略列表从api.getStrategyAgents()获取]

   具体问题：当前_strategy_agents在api_gateway.py中硬编码，前端无获取策略列表的API

5. **禁止项**：禁止前端Store使用过时数据覆盖WS推送的实时数据
   - 验收条件：[WS推送新数据] → [Store立即更新，不被旧的API轮询数据覆盖]

### **5.7.2 交互流程**

```plantuml
@startuml
participant "Redis" as redis
participant "API Gateway" as gw
participant "前端WS" as ws
participant "system:处理器" as sys
participant "system:alert处理器" as alert

redis -> gw : PUBLISH system:alert {level:"CRITICAL", message:"..."}
gw -> ws : broadcast({channel: "system:alert", payload: {level:"CRITICAL",...}})
ws -> sys : channel.startsWith("system:") 匹配
sys -> sys : addLog({level:"CRITICAL",...})
ws -> alert : channel.startsWith("system:alert") 匹配
alert -> alert : addAlert({level:"CRITICAL",...})

note over sys,alert: 两条记录不同：LogEntry和AlertEntry\nLogEntry进入ActivityLog，AlertEntry进入AlertCenter\n无重复展示问题

@enduml
```

### **5.7.3 异常场景**

1. **StrategyStore无数据源**
   - 触发条件：前端启动后StrategyStore.agents为空数组
   - 系统行为：Command Center的Active Agents区域显示"No agents loaded"
   - 用户感知：无法查看和切换策略，需手动刷新

2. **ConfigStore未同步**
   - 触发条件：用户在SystemSettings修改配置但未点击"应用配置"
   - 系统行为：localConfig与ConfigStore不同步，页面显示修改值但Store仍为旧值
   - 用户感知：切换页面后回来，配置回退到旧值

# **6. 数据约束**

## **6.1 RlParams（前端TypeScript接口）**

1. **hmm_smoothing_coefficient**：必须与后端RlConfigUpdate.hmm_smoothing_coefficient字段名一致，当前前端为hmm_smoothing（不匹配）
2. **kama_efficiency_sensitivity**：必须与后端RlConfigUpdate.kama_efficiency_sensitivity字段名一致，当前前端为kama_sensitivity（不匹配）
3. **iv_delta_slope**：与后端一致，float，必须<0
4. **max_margin_ratio**：与后端一致，float，范围[0, 1]
5. **max_delta_abs**：与后端一致，float，范围[0, 1]
6. **soft_update_tau**：后端有此字段，前端缺失，float，范围[0, 1]
7. **prior_strength_alpha**：后端有此字段，前端缺失，float
8. **profit_take_threshold**：前端有此字段，后端缺失，需确认是否需要添加到后端
9. **obi_sniper_threshold**：前端有此字段，后端缺失，需确认是否需要添加到后端

## **6.2 ExecutionEntry（前端TypeScript接口）**

1. **side**：必须与后端OrderSide枚举值一致，当前前端为"BUY"|"SEL"，后端为"buy"|"sell"（大小写+缩写不匹配）

## **6.3 LogEntry（前端TypeScript接口）**

1. **level**：必须与后端告警级别一致，当前前端为"INFO"|"WARN"|"CRIT"|"DEBUG"，后端/AlertStore为"INFO"|"WARNING"|"CRITICAL"（缩写不匹配）

## **6.4 SystemConfig（前端TypeScript接口）**

1. **exchange_api_keys**：语义必须对齐，当前前端视为exchange→key映射，后端存储为{api_key, secret, passphrase}结构

## **6.5 HmmState（前端TypeScript接口）**

1. **confidence**：类型必须与后端一致，当前前端为Record<string, number>，后端RegimeOutput.confidence为float

## **6.6 PositionData（后端数据类）**

1. **前端缺失对应TypeScript接口**：getPositions返回any[]，必须定义PositionData TS接口
2. **字段名一致性**：symbol, side, quantity, entry_price, current_price, unrealized_pnl, delta, gamma, theta, vega, dte必须与后端PositionData字段名一致

## **6.7 AuthToken（后端数据类）**

1. **must_change_password**：后端AuthToken有此字段，前端LoginResponse已匹配
2. **role**：后端_TokenEntry.scope="full"硬编码，前端AuthStore缺少role字段，需对齐

---

# **附录：前后端对齐问题清单**

## P0 断裂（前端调用后端无法正确响应，或后端返回数据前端无法正确解析）

### ALIGN-P0-01: RlParams字段名不匹配导致参数更新静默失败

- **后端**：RlConfigUpdate.hmm_smoothing_coefficient, RlConfigUpdate.kama_efficiency_sensitivity
- **前端**：RlParams.hmm_smoothing, RlParams.kama_sensitivity
- **影响**：CommandCenter的RL参数修改完全无效，用户修改参数后后端不更新
- **修复方案**：前端RlParams接口字段名改为hmm_smoothing_coefficient和kama_efficiency_sensitivity，CommandCenter的handleParamChange使用新字段名

### ALIGN-P0-02: Redis subscribe无法匹配子频道导致WS数据流断裂

- **后端**：_redis_listener使用subscribe("hmm")订阅精确频道
- **前端**：wsManager.subscribe("hmm:")订阅前缀匹配
- **影响**：后端L1-L5发布到hmm:regime、hmm:market_data等子频道的消息全部丢失，前端所有WS数据均为默认值
- **修复方案**：API Gateway的_redis_listener改用psubscribe("hmm:*")模式订阅，解析pattern消息

### ALIGN-P0-03: AuditLogPage独立request函数绕过统一客户端

- **后端**：GET /api/v1/audit/logs, GET /api/v1/audit/logs/export
- **前端**：AuditLogPage.tsx第115-123行独立request函数
- **影响**：审计日志页面无401自动刷新、无ErrorCodeMapper映射、无统一错误处理
- **修复方案**：删除AuditLogPage独立request函数，改用api.getAuditLogs()和api.exportAuditLogs()

### ALIGN-P0-04: SystemConfig.exchange_api_keys语义不匹配

- **后端**：exchange_api_keys为{api_key: "...", secret: "...", passphrase: "..."}结构
- **前端**：SystemSettings遍历exchange_api_keys展示exchange→key映射
- **影响**：SystemSettings交易所密钥区域显示"api_key"作为交易所名称，secret值作为密钥值
- **修复方案**：后端exchange_api_keys改为{okx: {configured: true, verified: true}}结构，或前端特殊处理该字段

### ALIGN-P0-05: Auth中间件未强制认证

- **后端**：auth_and_rate_limit_middleware仅验证有Bearer token的请求，无token时放行
- **前端**：client.ts request函数在token为null时不注入Authorization header
- **影响**：未登录用户可直接访问所有非PUBLIC_PATHS的API端点
- **修复方案**：后端中间件增加无Bearer header时返回401的逻辑

## P1 缺失（后端有功能但前端无对应UI，或前端有UI但后端无数据支撑）

### ALIGN-P1-01: AuthStore缺少role字段

- **后端**：_TokenEntry.scope="full"硬编码
- **前端**：AuthStore无role字段
- **影响**：无法实现RBAC权限控制，所有登录用户权限相同
- **修复方案**：后端_TokenEntry扩展role字段，login响应增加role字段，前端AuthStore增加role状态

### ALIGN-P1-02: PricingPage数据未绑定API

- **后端**：GET /api/v1/option-chain返回OptionQuote[]，GET /api/v1/greeks返回GreeksVectorized
- **前端**：PricingPage DataGrid data={[]}硬编码空数组，Greeks Summary显示"—"占位符
- **影响**：Pricing页面无真实数据展示
- **修复方案**：PricingPage useEffect调用api.getOptionChain()和api.getGreeks()，绑定到DataGrid和Greeks Summary

### ALIGN-P1-03: GET /api/v1/config/risk无前端UI

- **后端**：GET /api/v1/config/risk返回strategy/execution/doom_hedge/rl配置
- **前端**：无对应页面或组件
- **影响**：用户无法查看和修改风控配置
- **修复方案**：前端新增RiskConfigSection组件嵌入SystemSettings或CommandCenter

### ALIGN-P1-04: POST /api/v1/start未被Onboarding调用

- **后端**：POST /api/v1/start发布system:start信号到Redis
- **前端**：OnboardingPage Step 3仅调用api.getStatus()检查状态，未调用api.startSystem()
- **影响**：Onboarding流程无法触发系统启动
- **修复方案**：client.ts新增startSystem()方法，OnboardingPage Step 3点击START时调用

### ALIGN-P1-05: 持仓数据无前端展示页面

- **后端**：GET /api/v1/positions返回持仓列表
- **前端**：api.getPositions()已定义但无对应页面展示
- **影响**：用户无法查看持仓详情
- **修复方案**：前端新增PositionsSection组件嵌入HudDashboard或新增独立页面

### ALIGN-P1-06: WS端点缺少JWT认证

- **后端**：WS /ws端点无认证，直接accept连接
- **前端**：WsConnectionManager连接时不传递token
- **影响**：任何人可连接WS获取实时交易数据
- **修复方案**：后端WS端点增加JWT验证（通过query参数或首条消息传递token），前端WS连接时传递token

### ALIGN-P1-07: StrategyStore无API数据源

- **后端**：_strategy_agents硬编码在api_gateway.py中，无REST端点获取策略列表
- **前端**：StrategyStore.agents初始为空数组，无API调用填充
- **影响**：Command Center的Active Agents区域始终显示"No agents loaded"
- **修复方案**：后端新增GET /api/v1/strategy/agents端点，前端AppShell初始化时调用填充Store

### ALIGN-P1-08: GET /api/v1/health无前端调用

- **后端**：GET /api/v1/health返回Redis连接状态
- **前端**：无调用
- **影响**：用户无法从前端查看系统健康状态
- **修复方案**：前端SystemSettings或状态栏调用health端点展示Redis连接状态

## P2 不一致（数据格式/字段名/枚举值不匹配）

### ALIGN-P2-01: OrderSide枚举值大小写不一致

- **后端**：OrderSide.BUY="buy", OrderSide.SELL="sell"（小写）
- **前端**：ExecutionEntry.side: "BUY" | "SEL"（大写+缩写）
- **影响**：ActivityLog的Execution Feed中交易方向显示异常
- **修复方案**：前端ExecutionEntry.side改为"buy" | "sell"，或后端返回大写值，或前端增加映射层

### ALIGN-P2-02: LogEntry level枚举值不一致

- **前端LogEntry**：level: "INFO" | "WARN" | "CRIT" | "DEBUG"
- **AlertStore**：AlertLevel = "CRITICAL" | "WARNING" | "INFO"
- **影响**：ActivityLog和AlertCenter使用不同的级别命名，条件判断可能失效
- **修复方案**：统一为"INFO" | "WARNING" | "CRITICAL" | "DEBUG"

### ALIGN-P2-03: HmmState.confidence类型不匹配

- **后端**：RegimeOutput.confidence为float（0.0-1.0）
- **前端**：HmmState.confidence为Record<string, number>
- **影响**：前端无法正确解析confidence值
- **修复方案**：前端HmmState.confidence改为number类型，或后端改为返回字典

### ALIGN-P2-04: Positions API返回类型为any[]

- **后端**：PositionData dataclass有明确字段定义
- **前端**：api.getPositions()返回any[]
- **影响**：前端无类型安全保证，字段名拼写错误无法编译期发现
- **修复方案**：前端types/index.ts新增PositionData接口，api.getPositions()返回PositionData[]

### ALIGN-P2-05: RlParams前后端字段集不对称

- **前端多余**：profit_take_threshold, obi_sniper_threshold
- **后端多余**：soft_update_tau, prior_strength_alpha
- **影响**：前端发送的字段后端不处理，后端有的字段前端不展示
- **修复方案**：前后端对齐字段集，确认哪些字段需要保留

### ALIGN-P2-06: OnboardingPage StartupCheckDisplay使用useState初始化副作用

- **代码**：OnboardingPage.tsx第169行useState(() => { api.getStatus().then(...) })
- **影响**：React Strict Mode下可能执行两次，且语义不正确
- **修复方案**：改用useEffect初始化

## P3 优化（缓存策略、加载状态、重复处理等体验优化）

### ALIGN-P3-01: system:alert消息双重处理

- **现状**：system:alert消息同时被system:和system:alert两个处理器捕获
- **影响**：ActivityLog和AlertCenter各有一条记录，功能正确但处理逻辑冗余
- **优化方案**：system:处理器过滤掉alert子频道消息，或明确文档说明双重处理是设计意图

### ALIGN-P3-02: PricingPage缺少加载状态

- **现状**：PricingPage无useEffect获取数据，无loading/error状态
- **影响**：用户进入页面看到空表格，无加载反馈
- **优化方案**：增加useEffect获取数据，增加loading骨架屏和error提示

### ALIGN-P3-03: ConfigStore未实现双向绑定

- **现状**：SystemSettings使用localConfig（useState）而非直接绑定ConfigStore
- **影响**：配置修改与Store不同步，页面切换后配置回退
- **优化方案**：SystemSettings直接使用ConfigStore，修改时同步更新Store和API

### ALIGN-P3-04: AuditLogPage缺少分页

- **现状**：getAuditLogs一次加载所有日志
- **影响**：日志量大时页面卡顿
- **优化方案**：后端支持分页参数，前端增加分页组件

### ALIGN-P3-05: 前端缺少全局loading状态

- **现状**：AppShell初始化时多个API并行调用，无全局loading状态
- **影响**：页面加载时数据闪烁
- **优化方案**：增加全局loading状态，所有初始化API完成后显示页面

### ALIGN-P3-06: WS断线重连后数据补偿

- **现状**：WS断线重连后不补偿断线期间的数据
- **影响**：断线期间的告警和执行记录丢失
- **优化方案**：WS重连后调用REST API补偿断线期间的数据