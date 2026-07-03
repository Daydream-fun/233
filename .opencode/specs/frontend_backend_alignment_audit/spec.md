# **1. 组件定位**

## **1.1 核心职责**

本组件负责修复AVV2量化期权交易系统前后端对齐审计第二轮发现的6个新问题，消除独立请求函数、WS频道缺失、频道多路复用歧义及类型默认值不匹配等对齐缺陷。

## **1.2 核心输入**

1. **KillSwitch组件**：frontend/src/components/shared/KillSwitch.tsx中直接fetch调用，绕过统一API客户端
2. **StartupProgress组件**：frontend/src/components/shared/StartupProgress.tsx中直接fetch调用，绕过统一API客户端
3. **MacroStore WS订阅**：frontend/src/stores/index.ts中useMacroStore已定义但initWsSubscriptions无对应频道
4. **Metrics端点**：后端GET /api/v1/metrics返回JSON格式系统指标，前端无调用
5. **strategy:频道消息**：同一频道推送OBI和Risk两种不同语义数据，前端仅靠字段探测区分
6. **HmmState.confidence默认值**：后端get_hmm_state默认返回confidence: {}（空dict），前端已改为number类型

## **1.3 核心输出**

1. **AUDIT-P0级修复需求**：KillSwitch和StartupProgress组件绕过api封装的修复需求
2. **AUDIT-P1级缺失需求**：MacroStore WS订阅缺失、Metrics端点前端未调用的修复需求
3. **AUDIT-P2级不一致需求**：strategy:频道多路复用歧义、HmmState.confidence默认值类型不匹配的修复需求

## **1.4 职责边界**

1. **不负责**：具体技术实现方案（由design.md负责）
2. **不负责**：任务拆解和编码排期（由tasks.md负责）
3. **不负责**：第一轮对齐spec.md中已覆盖的问题（如RlParams字段名、AuditLogPage独立request、Redis psubscribe等）
4. **负责**：仅聚焦第二轮审计新发现的6个前后端交互边界对齐问题
5. **与第一轮关系**：本规格是第一轮spec.md（`.opencode/specs/frontend_backend_alignment/spec.md`）的补充，第一轮已定义的领域术语、角色边界、DFX约束在本轮继续适用，不再重复定义

# **2. 领域术语**

**独立请求函数（Orphaned Request Function）**
: 前端组件中绕过统一API客户端（client.ts）直接调用fetch的函数，缺少token注入、401自动刷新、错误码映射等统一处理。第一轮spec.md已定义此术语，本轮新增KillSwitch和StartupProgress两个实例。

**WS频道缺失（WS Channel Gap）**
: 前端Store已定义数据结构和setData方法，但initWsSubscriptions中无对应WS频道订阅，导致Store数据永远为初始空值的状态。

**频道多路复用（Channel Multiplexing）**
: 同一Redis Pub/Sub频道承载多种语义不同的数据类型，前端仅通过字段探测（如d.obi vs d.margin_ratio）区分数据类型并路由到不同Store的机制。当消息同时包含多个探测字段时，可能产生意外行为。

**默认值类型不匹配（Default Value Type Mismatch）**
: 后端API端点在无数据时返回的默认值类型与前端TypeScript接口定义的类型不一致，导致前端解析异常。区别于字段类型不匹配（如Record<string,number> vs number），默认值类型不匹配仅在边界条件（后端无Redis数据）下触发。

**API_BASE前缀缺失（Missing API_BASE Prefix）**
: 前端组件直接使用硬编码路径（如"/api/v1/kill-switch"）调用fetch，未拼接API_BASE前缀，导致生产环境路由失败。

# **3. 角色与边界**

## **3.1 核心角色**

- **前端开发者**：修复KillSwitch/StartupProgress独立fetch调用、添加MacroStore WS订阅、新增Metrics API调用、处理strategy:频道多路复用
- **后端开发者**：确认macro:频道发布机制、拆分strategy:频道或增加类型标识、修复HmmState.confidence默认值

## **3.2 外部系统**

- **Redis Pub/Sub**：后端层间数据路由的消息总线，macro:频道和strategy:频道的发布机制直接影响前端数据可达性
- **Prometheus Metrics**：后端MetricsRegistry收集的系统指标，通过GET /api/v1/metrics端点暴露JSON格式数据

## **3.3 交互上下文**

```plantuml
@startuml
left to right direction

actor "前端开发者" as fe_dev
actor "后端开发者" as be_dev

rectangle "第二轮对齐审计" as audit {
    usecase "独立请求函数消除\n(KillSwitch/StartupProgress)" as orphan
    usecase "WS频道补全\n(MacroStore/macro:)" as ws_gap
    usecase "Metrics端点对接\n(GET /api/v1/metrics)" as metrics
    usecase "频道多路复用拆分\n(strategy:→obi/risk)" as mux
    usecase "默认值类型对齐\n(confidence:{}→0.0)" as default
}

cloud "Redis Pub/Sub" as redis
database "MetricsRegistry" as metrics_reg

fe_dev --> orphan : 改用api封装
fe_dev --> ws_gap : 添加WS订阅
fe_dev --> metrics : 新增API调用
fe_dev --> mux : 增加类型判断
be_dev --> ws_gap : 确认macro:频道
be_dev --> mux : 拆分频道或增加标识
be_dev --> default : 修改默认值

audit --> redis : 频道路由
audit --> metrics_reg : 指标数据

@enduml
```

# **4. DFX约束**

## **4.1 性能**

1. KillSwitch改用api.killSwitch()不得引入额外延迟，统一客户端的token注入和401刷新逻辑对正常请求无感知
2. MacroStore WS订阅不得增加消息处理延迟，macro:频道消息处理必须与现有频道处理处于同一事件循环
3. Metrics端点调用不得阻塞前端渲染，必须异步加载并展示loading状态

## **4.2 可靠性**

1. KillSwitch和StartupProgress改用统一客户端后，必须保留原有的功能语义（KillSwitch的静默错误处理、StartupProgress的轮询机制）
2. strategy:频道多路复用修复必须保证OBI和Risk数据不丢失，拆分频道时必须确保现有数据流不断裂
3. HmmState.confidence默认值修改不得影响已有Redis数据的正常读取

## **4.3 安全性**

1. KillSwitch改用api.killSwitch()后，必须确保JWT token自动注入，消除未认证请求风险
2. StartupProgress改用api.getStartupStatus()后，必须确保token注入和401自动刷新
3. Metrics端点调用必须通过统一客户端携带认证token

## **4.4 可维护性**

1. 本轮修复后，前端组件中不得再存在绕过client.ts的直接fetch调用（与第一轮DFX 4.4.1一致，本轮新增2个违规实例）
2. WS频道订阅必须与Store定义一一对应，Store有setData则initWsSubscriptions必须有对应subscribe
3. strategy:频道的数据路由逻辑必须有明确的类型判断注释，说明OBI和Risk数据的区分机制

## **4.5 兼容性**

1. strategy:频道拆分（如strategy:obi和strategy:risk）时，必须保证过渡期内旧频道消息仍可被正确处理
2. HmmState.confidence默认值从{}改为0.0时，前端HmmState.confidence已为number类型，无需额外兼容处理
3. MacroStore WS订阅新增时，不得影响现有initWsSubscriptions中其他频道的订阅逻辑

# **5. 核心能力**

## **5.1 独立请求函数消除**

### **5.1.1 业务规则**

1. **KillSwitch统一客户端规则**：KillSwitch组件的紧急停机按钮必须通过api.killSwitch()调用POST /api/v1/kill-switch端点，禁止直接fetch调用
   - 验收条件：[用户点击KillSwitch按钮并确认] → [前端调用api.killSwitch()，请求携带JWT token，路径包含API_BASE前缀]

   具体问题：
   - 当前代码：`fetch("/api/v1/kill-switch", { method: "POST" }).catch(() => {})`
   - 缺陷1：路径"/api/v1/kill-switch"缺少API_BASE前缀，生产环境可能路由到错误地址
   - 缺陷2：无Authorization header注入，请求未携带JWT token
   - 缺陷3：无401自动刷新逻辑，token过期后请求直接失败
   - 缺陷4：错误被`.catch(() => {})`静默吞掉，无ErrorCodeMapper映射

2. **StartupProgress统一客户端规则**：StartupProgress组件的启动状态轮询必须通过api.getStartupStatus()调用GET /api/v1/startup/status端点，禁止直接fetch调用
   - 验收条件：[StartupProgress组件挂载] → [前端调用api.getStartupStatus()，请求携带JWT token，401时自动刷新]

   具体问题：
   - 当前代码：手动构造`const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000/api/v1"`，动态import authStore获取token，手动构造headers
   - 缺陷1：手动从authStore取token而非使用统一客户端自动注入，代码冗余
   - 缺陷2：无401自动刷新逻辑，token过期后请求失败但仅catch空处理
   - 缺陷3：无ErrorCodeMapper映射，错误无中文提示
   - 缺陷4：手动拼接API_BASE与统一客户端的API_BASE重复定义，可能不一致

3. **StartupProgress轮询保留规则**：改用统一客户端后，StartupProgress的10秒轮询机制必须保留
   - 验收条件：[StartupProgress组件挂载] → [每10秒调用api.getStartupStatus()刷新状态]

4. **KillSwitch错误处理规则**：改用统一客户端后，KillSwitch的错误处理语义应与原有行为一致——紧急停机操作失败时不应弹出错误提示干扰用户
   - 验收条件：[api.killSwitch()调用失败] → [错误被静默处理或仅记录日志，不弹出AlertModal]

5. **禁止项**：禁止前端组件绕过统一API客户端直接调用fetch
   - 验收条件：[全局搜索前端代码中的fetch调用] → [除client.ts和_refresh函数外无其他fetch调用]

   与第一轮关系：第一轮spec.md 5.1.1规则5和5.5.1规则1已定义此禁止项，本轮新增KillSwitch.tsx和StartupProgress.tsx两个违规实例，修复后该禁止项的覆盖范围进一步扩大。

### **5.1.2 交互流程**

```plantuml
@startuml
participant "用户" as user
participant "KillSwitch" as ks
participant "client.ts" as api
participant "API Gateway" as be

user -> ks : 点击KILL SWITCH + 确认
ks -> api : api.killSwitch()
api -> api : 注入Authorization: Bearer {token}
api -> api : 拼接API_BASE + /kill-switch
api -> be : POST {API_BASE}/kill-switch (Bearer token)
be -> be : 验证token
be -> be : PUBLISH system:kill_switch
be --> api : 200 OK {ok: true}
api --> ks : {ok: true}

note over ks,be: 修复前：fetch("/api/v1/kill-switch")无token无API_BASE\n修复后：api.killSwitch()统一处理

@enduml
```

### **5.1.3 异常场景**

1. **KillSwitch路径缺少API_BASE前缀**
   - 触发条件：生产环境前端部署在不同域名，API_BASE指向后端服务地址
   - 系统行为：fetch("/api/v1/kill-switch")请求发送到前端服务器而非后端API，返回404或被前端路由拦截
   - 用户感知：点击KillSwitch按钮无任何效果，紧急停机功能失效

2. **KillSwitch无token注入**
   - 触发条件：用户长时间未操作，token过期后点击KillSwitch
   - 系统行为：请求到达后端但无Authorization header，中间件返回401
   - 用户感知：紧急停机按钮无效果，且无任何错误提示（因catch空处理）

3. **StartupProgress无401刷新**
   - 触发条件：StartupProgress轮询期间token过期
   - 系统行为：手动构造的headers中token已失效，后端返回401，fetch仅判断res.ok为false跳过数据更新
   - 用户感知：启动状态面板显示"Startup status unavailable"，不再自动刷新

## **5.2 WS频道覆盖率补全**

### **5.2.1 业务规则**

1. **MacroStore WS订阅补全规则**：initWsSubscriptions必须包含macro:频道的订阅，将宏观数据路由到useMacroStore
   - 验收条件：[后端发布macro:频道消息] → [前端useMacroStore.data更新为MacroIndicator对象]

   具体问题：
   - useMacroStore已定义（stores/index.ts第110-117行），包含data: MacroIndicator | null和setData方法
   - MacroIndicator接口已定义（types/index.ts第133-138行），包含vix/dgs10/spx/timestamp字段
   - HudDashboard已消费macroData（HudDashboard.tsx第21行），展示VIX/DGS10/SPX指标
   - 但initWsSubscriptions（stores/index.ts第128-156行）中无macro:频道订阅
   - 后端macro_data_client.py第158行发布到"hmm:macro_data"频道而非"macro:"频道

2. **macro:频道来源确认规则**：必须确认后端宏观数据的发布频道，确定是使用WS推送还是REST轮询
   - 验收条件：[审计后端macro_data_client.py] → [确认发布频道为hmm:macro_data，前端订阅hmm:频道并路由macro_data子频道消息到MacroStore]

   后端现状分析：
   - macro_data_client.py发布到"hmm:macro_data"频道（通过Redis Pub/Sub）
   - API Gateway的REDIS_CHANNELS已包含"hmm:*"模式，psubscribe可接收hmm:macro_data消息
   - 前端已订阅"hmm:"频道，但仅路由到useHmmStore.setState(d)
   - hmm:频道消息包含多种子类型：hmm:regime（HMM状态）、hmm:market_data（市场数据）、hmm:macro_data（宏观数据）
   - 当前前端hmm:订阅将所有消息统一调用useHmmStore.setState(d)，宏观数据被错误地当作HmmState处理

3. **hmm:频道多路复用路由规则**：hmm:频道包含hmm:regime、hmm:market_data、hmm:macro_data等多种子频道消息，前端必须根据channel字段精确路由到对应Store
   - 验收条件：[后端发布hmm:macro_data消息] → [前端路由到useMacroStore.setData而非useHmmStore.setState]

4. **禁止项**：禁止前端Store有setData方法但initWsSubscriptions无对应频道订阅
   - 验收条件：[审计stores/index.ts] → [每个Store的setData方法都有对应的WS subscribe调用]

### **5.2.2 交互流程**

```plantuml
@startuml
participant "MacroDataClient" as macro
participant "Redis" as redis
participant "API Gateway" as gw
participant "前端WS" as ws
participant "HmmStore" as hmm_store
participant "MacroStore" as macro_store

macro -> redis : PUBLISH hmm:macro_data {vix, dgs10, spx, timestamp}
redis -> gw : psubscribe("hmm:*") 匹配
gw -> gw : 解析channel="hmm:macro_data"
gw -> ws : broadcast({channel: "hmm:macro_data", payload: {vix, dgs10, spx, timestamp}})
ws -> ws : channel.startsWith("hmm:") 匹配

alt 修复前：统一路由到HmmStore
    ws -> hmm_store : setState({vix, dgs10, spx, timestamp})
    note right: MacroIndicator被当作HmmState处理\n类型不匹配，数据丢失
else 修复后：根据channel精确路由
    ws -> ws : 判断channel==="hmm:macro_data"
    ws -> macro_store : setData({vix, dgs10, spx, timestamp})
    note right: 宏观数据正确路由到MacroStore
end

@enduml
```

### **5.2.3 异常场景**

1. **MacroStore永远为null**
   - 触发条件：HudDashboard渲染时读取useMacroStore.data
   - 系统行为：initWsSubscriptions无macro:频道订阅，setData无调用方，data始终为null
   - 用户感知：HudDashboard的Macro Indicators区域（VIX/DGS10/SPX）始终不显示（因macroData && 条件判断为false）

2. **hmm:频道宏观数据被错误路由到HmmStore**
   - 触发条件：后端发布hmm:macro_data消息，前端hmm:订阅统一调用useHmmStore.setState(d)
   - 系统行为：MacroIndicator对象{vix, dgs10, spx, timestamp}被当作HmmState处理，HmmStore.state被覆盖为非HmmState结构
   - 用户感知：HMM Regime Matrix显示异常（probabilities为undefined），随后被下一条hmm:regime消息覆盖

3. **后端无macro:频道发布**
   - 触发条件：如果确认后端无独立的macro:频道发布宏观数据
   - 系统行为：前端订阅macro:频道后永远收不到消息
   - 用户感知：与场景1相同，MacroStore永远为null

## **5.3 Metrics端点前端对接**

### **5.3.1 业务规则**

1. **Metrics API调用规则**：前端必须新增api.getMetrics()方法调用GET /api/v1/metrics端点，获取系统性能指标
   - 验收条件：[前端调用api.getMetrics()] → [返回MetricsRegistry.collect()的JSON数据，包含uptime_seconds/counters/gauges/histograms]

   后端现状：
   - GET /metrics（Prometheus格式，PlainTextResponse）——已在_PUBLIC_PATHS中放行
   - GET /api/v1/metrics（JSON格式，返回metrics_registry.collect()）——需要认证
   - MetricsRegistry.collect()返回结构：{uptime_seconds, counters, gauges, histograms}
   - histograms中每项包含：{count, sum, avg, p50, p95, p99}

2. **Metrics展示规则**：前端必须在SystemSettings或独立页面展示系统性能指标，包括运行时间、请求计数、延迟分布等
   - 验收条件：[用户进入系统设置页面] → [展示系统运行时间、HTTP请求总数、认证失败数、限流拒绝数、请求延迟P50/P95/P99]

3. **Metrics数据类型定义规则**：前端types/index.ts必须新增MetricsData接口，与后端MetricsRegistry.collect()返回结构对齐
   - 验收条件：[对比前端MetricsData接口与后端collect()返回值] → [字段名和类型完全一致]

4. **禁止项**：禁止前端调用GET /metrics（Prometheus格式）端点，必须使用GET /api/v1/metrics（JSON格式）端点
   - 验收条件：[检查前端API调用] → [无对/metrics端点的调用，仅有对/api/v1/metrics的调用]

### **5.3.2 交互流程**

```plantuml
@startuml
participant "用户" as user
participant "SystemSettings" as page
participant "client.ts" as api
participant "API Gateway" as be
participant "MetricsRegistry" as metrics

user -> page : 进入系统设置
page -> api : api.getMetrics()
api -> be : GET /api/v1/metrics (Bearer token)
be -> metrics : metrics_registry.collect()
metrics --> be : {uptime_seconds, counters, gauges, histograms}
be --> api : 200 OK
api --> page : MetricsData
page -> page : 渲染系统性能指标

note over page,metrics: 修复前：前端无Metrics调用\n修复后：展示运行时间/请求计数/延迟分布

@enduml
```

### **5.3.3 异常场景**

1. **Metrics端点返回空数据**
   - 触发条件：系统刚启动，MetricsRegistry中无任何指标记录
   - 系统行为：collect()返回{uptime_seconds: 0, counters: {}, gauges: {}, histograms: {}}
   - 用户感知：Metrics区域显示0值或空状态提示

2. **Metrics端点认证失败**
   - 触发条件：token过期后请求Metrics端点
   - 系统行为：统一客户端自动刷新token并重试
   - 用户感知：短暂延迟后Metrics数据正常加载

## **5.4 strategy:频道多路复用拆分**

### **5.4.1 业务规则**

1. **strategy:频道字段探测风险规则**：当前前端strategy:频道订阅通过字段探测（d.obi vs d.margin_ratio）区分OBI和Risk两种数据，当消息同时包含两个字段时两个Store都会更新，必须消除此歧义
   - 验收条件：[后端发布包含obi和margin_ratio字段的消息] → [前端仅更新对应Store，不产生跨Store污染]

   具体问题：
   - 当前代码（stores/index.ts第130-133行）：
     ```
     wsManager.subscribe("strategy:", (d) => {
       if (d.obi !== undefined) useObiStore.getState().setData(d);
       if (d.margin_ratio !== undefined) useRiskStore.getState().setData(d);
     });
     ```
   - 如果后端推送的消息同时包含obi和margin_ratio字段，ObiStore和RiskStore都会更新
   - ObiStore.setData(d)会将整个消息对象（包含margin_ratio）设置为ObiData，但ObiData接口仅定义value/sniper_mode/timestamp，多余字段被忽略
   - RiskStore.setData(d)会将整个消息对象（包含obi）设置为RiskData，但RiskData接口仅定义margin_ratio/margin_ratio_max/net_delta/net_delta_max/timestamp，多余字段被忽略
   - 当前影响有限（多余字段被TS类型系统忽略），但语义不正确，且未来字段名冲突时可能产生严重bug

2. **频道拆分规则**：后端应将OBI和Risk数据分别发布到不同频道（如strategy:obi和strategy:risk），或前端增加更严格的类型判断
   - 验收条件：[后端发布OBI数据] → [仅strategy:obi频道消息到达前端，仅ObiStore更新]；[后端发布Risk数据] → [仅strategy:risk频道消息到达前端，仅RiskStore更新]

   后端现状分析：
   - 后端L3发布到"strategy:intent"频道（main.py第229行），数据结构为{regime, intent_name, direction, confidence, panic_zone}
   - 后端L4 execution_engine发布到"execution:status"和"execution:fill_sync"等频道
   - 前端strategy:订阅中d.obi和d.margin_ratio的字段来源尚不明确——可能是Redis中存储的strategy:obi和strategy:risk数据被API Gateway转发
   - 需确认后端是否有专门的OBI/Risk数据WS推送机制

3. **类型判断增强规则**：如果后端暂无法拆分频道，前端必须增加更严格的类型判断，使用channel字段的完整名称（如strategy:obi、strategy:risk）而非字段探测来路由数据
   - 验收条件：[WS消息包含channel字段] → [前端根据channel完整名称精确路由，不依赖字段探测]

4. **禁止项**：禁止前端通过字段探测区分同一频道中不同语义的数据
   - 验收条件：[审计initWsSubscriptions] → [strategy:频道订阅使用channel名称精确路由而非字段探测]

### **5.4.2 交互流程**

```plantuml
@startuml
participant "后端L3/L4" as be
participant "Redis" as redis
participant "API Gateway" as gw
participant "前端WS" as ws
participant "ObiStore" as obi_store
participant "RiskStore" as risk_store

alt 方案A：后端拆分频道
    be -> redis : PUBLISH strategy:obi {obi, sniper_mode, timestamp}
    be -> redis : PUBLISH strategy:risk {margin_ratio, net_delta, timestamp}
    redis -> gw : psubscribe("strategy:*") 匹配
    gw -> ws : broadcast({channel: "strategy:obi", payload: ...})
    ws -> ws : channel==="strategy:obi" 精确匹配
    ws -> obi_store : setData(payload)
    gw -> ws : broadcast({channel: "strategy:risk", payload: ...})
    ws -> ws : channel==="strategy:risk" 精确匹配
    ws -> risk_store : setData(payload)
else 方案B：前端channel名称路由
    be -> redis : PUBLISH strategy:obi {obi, sniper_mode, timestamp}
    be -> redis : PUBLISH strategy:risk {margin_ratio, net_delta, timestamp}
    redis -> gw : psubscribe("strategy:*") 匹配
    gw -> ws : broadcast({channel: "strategy:obi", payload: ...})
    ws -> ws : 根据channel字段路由
    ws -> obi_store : setData(payload)
end

note over be,risk_store: 修复前：strategy:频道字段探测d.obi/d.margin_ratio\n修复后：根据channel名称精确路由

@enduml
```

### **5.4.3 异常场景**

1. **字段探测导致跨Store污染**
   - 触发条件：后端推送strategy:频道消息同时包含obi和margin_ratio字段
   - 系统行为：ObiStore.setData(d)和RiskStore.setData(d)都被调用，两个Store都收到完整消息对象
   - 用户感知：OBI和Risk数据显示可能包含对方字段的残留数据（被TS类型忽略但语义不正确）

2. **频道拆分后旧消息丢失**
   - 触发条件：后端拆分为strategy:obi和strategy:risk后，过渡期内旧代码仍发布到strategy:频道
   - 系统行为：旧频道消息无前端订阅者，数据丢失
   - 用户感知：OBI或Risk数据偶尔缺失

3. **channel字段缺失**
   - 触发条件：WS消息中channel字段为空或格式异常
   - 系统行为：前端无法根据channel名称路由，消息被丢弃
   - 用户感知：对应Store数据不更新

## **5.5 HmmState.confidence默认值类型对齐**

### **5.5.1 业务规则**

1. **confidence默认值类型对齐规则**：后端get_hmm_state端点在无Redis数据时返回的confidence默认值必须与前端HmmState.confidence: number类型一致，禁止返回空dict
   - 验收条件：[后端Redis无hmm:state数据] → [get_hmm_state返回confidence: 0.0而非confidence: {}]

   具体问题：
   - 后端api_gateway.py第415行：`"confidence": payload.get("confidence", {})`
   - 后端api_gateway.py第423行（异常默认值）：`"confidence": {}`
   - 前端types/index.ts第9行：`confidence: number`（第一轮spec已从Record<string, number>改为number）
   - 当后端无Redis数据时，返回confidence: {}（空dict），前端期望number类型，类型不匹配

2. **confidence有数据时类型一致性规则**：后端RegimeOutput.confidence为float类型时，API Gateway直接透传float值，前端HmmState.confidence: number可正确解析
   - 验收条件：[后端RegimeOutput.confidence=0.85] → [前端HmmState.confidence=0.85]

3. **confidence默认值语义规则**：confidence默认值0.0表示"无置信度信息"，与空dict{}的语义相同但类型正确
   - 验收条件：[前端收到confidence: 0.0] → [HudDashboard正确显示confidence为0或显示"无数据"提示]

4. **禁止项**：禁止后端API返回的默认值类型与前端TypeScript接口定义的类型不一致
   - 验收条件：[审计后端所有get_*端点的默认值] → [默认值类型与前端对应接口字段类型一致]

   与第一轮关系：第一轮spec.md 5.3.1规则4和P2-03已定义HmmState.confidence类型对齐需求（前端从Record<string,number>改为number），本轮发现后端默认值仍为{}（空dict），是第一轮修复的前端类型变更后遗留的后端默认值未同步问题。

### **5.5.2 交互流程**

```plantuml
@startuml
participant "前端" as fe
participant "API Gateway" as be
participant "Redis" as redis

fe -> be : GET /api/v1/hmm/state
be -> redis : GET hmm:state

alt Redis有数据
    redis --> be : {probabilities: {...}, current_regime: "bull_trend", confidence: 0.85, timestamp: ...}
    be --> fe : {confidence: 0.85, ...}
    fe -> fe : HmmState.confidence = 0.85 ✓
else Redis无数据（修复前）
    be --> fe : {confidence: {}, ...}
    fe -> fe : HmmState.confidence = {} ✗ 类型不匹配
else Redis无数据（修复后）
    be --> fe : {confidence: 0.0, ...}
    fe -> fe : HmmState.confidence = 0.0 ✓ 类型匹配
end

@enduml
```

### **5.5.3 异常场景**

1. **confidence默认值{}导致前端类型错误**
   - 触发条件：后端Redis无hmm:state数据，get_hmm_state返回confidence: {}
   - 系统行为：前端HmmState.confidence期望number但收到{}（空对象），TypeScript类型检查通过但运行时值为对象
   - 用户感知：HudDashboard中confidence相关显示异常（如.toFixed()调用报错）

2. **confidence为0.0时与"无数据"混淆**
   - 触发条件：前端收到confidence: 0.0，无法区分"置信度为0"和"无置信度数据"
   - 系统行为：前端将0.0作为有效数据处理
   - 用户感知：HMM Regime Matrix显示confidence为0%，可能误导用户认为模型置信度极低

# **6. 数据约束**

## **6.1 KillSwitch请求（前端→后端）**

1. **请求路径**：必须通过API_BASE + "/kill-switch"拼接，禁止硬编码"/api/v1/kill-switch"
2. **请求方法**：POST
3. **认证**：必须携带Authorization: Bearer {token}，由统一客户端自动注入
4. **响应**：{ok: boolean}，由api.killSwitch()返回

## **6.2 StartupStatus响应（后端→前端）**

1. **all_passed**：boolean，所有启动检查是否通过
2. **degraded_mode**：boolean，是否处于降级模式
3. **steps**：StartupStep[]，启动检查步骤列表
4. **timestamp**：number，时间戳

## **6.3 MacroIndicator（前端TypeScript接口）**

1. **vix**：number，VIX波动率指数
2. **dgs10**：number，10年期国债收益率
3. **spx**：number，标普500指数
4. **timestamp**：number，时间戳

## **6.4 MetricsData（前端TypeScript接口，待新增）**

1. **uptime_seconds**：number，系统运行时间（秒）
2. **counters**：Record<string, number>，计数器指标
3. **gauges**：Record<string, number>，仪表盘指标
4. **histograms**：Record<string, HistogramStats>，直方图指标
5. **HistogramStats.count**：number，观测次数
6. **HistogramStats.sum**：number，观测值总和
7. **HistogramStats.avg**：number，平均值
8. **HistogramStats.p50**：number，50分位数
9. **HistogramStats.p95**：number，95分位数
10. **HistogramStats.p99**：number，99分位数

## **6.5 HmmState.confidence（后端默认值）**

1. **默认值类型**：必须为number（0.0），禁止为dict（{}）
2. **默认值语义**：0.0表示无置信度信息
3. **有效值范围**：0.0-1.0（float），来自RegimeOutput.confidence

## **6.6 strategy:频道消息（后端→前端WS）**

1. **channel字段**：必须包含完整频道名称（如strategy:obi、strategy:risk、strategy:intent），前端据此路由
2. **OBI消息payload**：必须包含obi(number)、sniper_mode(boolean)、timestamp(number)字段
3. **Risk消息payload**：必须包含margin_ratio(number)、margin_ratio_max(number)、net_delta(number)、net_delta_max(number)、timestamp(number)字段
4. **禁止**：禁止OBI消息包含margin_ratio字段，禁止Risk消息包含obi字段

---

# **附录：第二轮对齐问题清单**

## 与第一轮spec.md的关系说明

第一轮spec.md（`.opencode/specs/frontend_backend_alignment/spec.md`）定义了5大类17个对齐问题（P0×5 + P1×8 + P2×6 + P3×6）。本轮spec.md是第一轮的补充，聚焦第二轮审计新发现的6个问题。

| 本轮问题编号 | 本轮优先级 | 与第一轮关系 | 说明 |
|------------|-----------|------------|------|
| AUDIT-P0-01 | P0 | 第一轮同类问题的遗漏 | 第一轮P0-03已修复AuditLogPage独立request，但遗漏了KillSwitch和StartupProgress两个同类违规实例 |
| AUDIT-P0-02 | P0 | 第一轮同类问题的遗漏 | 同上，StartupProgress是另一个绕过统一客户端的违规实例 |
| AUDIT-P1-01 | P1 | 第一轮P1-02的延伸 | 第一轮P1-02修复PricingPage数据绑定，但未发现MacroStore同样存在数据源缺失问题 |
| AUDIT-P1-02 | P1 | 第一轮P1-03/P1-08的同类 | 第一轮P1-03(Risk Config)和P1-08(Health)已定义"后端有端点前端无调用"类问题，Metrics是同类遗漏 |
| AUDIT-P2-01 | P2 | 第一轮P3-01的延伸 | 第一轮P3-01已分析system:alert双重处理，但未发现strategy:频道存在更严重的多路复用歧义 |
| AUDIT-P2-02 | P2 | 第一轮P2-03的遗留 | 第一轮P2-03已将前端HmmState.confidence从Record<string,number>改为number，但未同步修改后端默认值 |

## P0 断裂（组件绕过api封装导致功能失效或安全风险）

### AUDIT-P0-01: KillSwitch组件绕过api封装

- **文件**：frontend/src/components/shared/KillSwitch.tsx第12行
- **问题**：直接`fetch("/api/v1/kill-switch", { method: "POST" })`硬编码路径，无token注入、无401刷新、路径缺少API_BASE前缀
- **影响**：KillSwitch按钮在生产环境可能无法正确路由（缺少API_BASE前缀），且token过期后无法自动刷新
- **与第一轮关系**：第一轮P0-03已修复AuditLogPage独立request函数，KillSwitch是同类问题的遗漏实例
- **修复方向**：改用api.killSwitch()（client.ts第131-132行已定义）

### AUDIT-P0-02: StartupProgress组件绕过api封装

- **文件**：frontend/src/components/shared/StartupProgress.tsx第22-36行
- **问题**：直接fetch调用`${API_BASE}/startup/status`，手动从authStore取token，未复用api.getStartupStatus()
- **影响**：与AuditLogPage同样的问题——无统一错误处理、无ErrorCodeMapper映射、手动token注入冗余
- **与第一轮关系**：第一轮P0-03已修复AuditLogPage独立request函数，StartupProgress是同类问题的遗漏实例
- **修复方向**：改用api.getStartupStatus()（client.ts第171-172行已定义）

## P1 缺失（Store有定义但无数据源、后端有端点但前端未调用）

### AUDIT-P1-01: useMacroStore无WS订阅

- **文件**：frontend/src/stores/index.ts第110-117行（MacroStore定义）、第128-156行（initWsSubscriptions）
- **问题**：MacroIndicator store已定义但initWsSubscriptions中无对应channel，setData无调用方
- **影响**：HudDashboard的宏观数据(VIX/DGS10/SPX)永远为null，Macro Indicators区域不显示
- **与第一轮关系**：第一轮P1-02修复PricingPage数据绑定，但未发现MacroStore同样存在数据源缺失问题
- **修复方向**：后端macro_data_client.py发布到"hmm:macro_data"频道，前端hmm:订阅需增加子频道路由逻辑，将hmm:macro_data消息路由到useMacroStore.setData()

### AUDIT-P1-02: GET /api/v1/metrics无前端调用

- **文件**：frontend/src/api/client.ts（无getMetrics方法）、src/infrastructure/api_gateway.py第880-882行
- **问题**：后端有JSON格式metrics端点（GET /api/v1/metrics返回MetricsRegistry.collect()），前端无调用
- **影响**：用户无法从前端查看系统性能指标（运行时间、请求计数、延迟分布等）
- **与第一轮关系**：第一轮P1-03(Risk Config)和P1-08(Health)已定义"后端有端点前端无调用"类问题，Metrics是同类遗漏
- **修复方向**：前端新增api.getMetrics()方法，SystemSettings或独立页面展示Metrics数据

## P2 不一致（频道多路复用歧义、默认值类型不匹配）

### AUDIT-P2-01: strategy: WS频道多路复用

- **文件**：frontend/src/stores/index.ts第130-133行
- **问题**：同一频道推送OBI和Risk两种不同语义数据，仅靠字段探测区分(d.obi vs d.margin_ratio)
- **影响**：如果后端推送的消息同时包含obi和margin_ratio字段，两个store都会更新，可能产生意外行为
- **与第一轮关系**：第一轮P3-01已分析system:alert双重处理（功能正确但冗余），strategy:频道多路复用是更严重的问题（语义歧义可能导致数据污染）
- **修复方向**：后端应将OBI和Risk数据分别发布到不同频道（如strategy:obi和strategy:risk），或前端根据channel完整名称精确路由而非字段探测

### AUDIT-P2-02: HmmState.confidence后端默认返回空dict

- **文件**：src/infrastructure/api_gateway.py第415行、第423行
- **问题**：get_hmm_state默认返回`confidence: {}`（空dict），但前端HmmState.confidence已改为number类型
- **影响**：当后端无Redis数据时返回默认值，前端收到{}而非number，类型不匹配
- **与第一轮关系**：第一轮P2-03已将前端HmmState.confidence从Record<string,number>改为number，但后端默认值仍为{}，是第一轮修复的遗留问题
- **修复方向**：后端默认值改为`confidence: 0.0`