# 前后端对齐 - 实现任务列表

## 任务依赖关系

```
P0-01 ──→ P2-05 (RlParams字段集对称，合并修复)
P0-03 ──→ P2-02 (LogEntry level枚举，AuditLogPage联动)
P0-04 ──→ P1-01 (exchange_api_keys与login响应格式共享)
P0-05 ──→ P1-06 (认证中间件与WS JWT认证共享AuthService)
P1-02 ──→ P3-02 (PricingPage数据绑定与加载状态合并)
P1-04 ──→ P2-06 (Onboarding调用start与useState副作用合并)
P2-04 ──→ P1-05 (PositionData接口与持仓展示组件联动)
```

---

## Phase 1: P0 断裂修复（阻塞交付）

### Task 1: ALIGN-P0-01 + P2-05: RlParams字段名对齐与字段集对称

**优先级**: P0（阻塞）
**修改文件**:
- `frontend/src/types/index.ts` — RlParams接口字段名修改
- `frontend/src/stores/index.ts` — rl:频道hmm_smoothing判断改为hmm_smoothing_coefficient
- `frontend/src/pages/command-center/CommandCenter.tsx` — RL参数表单字段名同步更新

**具体操作**:
1. `frontend/src/types/index.ts` RlParams接口：
   - `hmm_smoothing` → `hmm_smoothing_coefficient`
   - `kama_sensitivity` → `kama_efficiency_sensitivity`
   - 删除 `profit_take_threshold`
   - 删除 `obi_sniper_threshold`
   - 新增 `soft_update_tau: number`
   - 新增 `prior_strength_alpha: number`
2. `frontend/src/stores/index.ts` 第135行：`d.hmm_smoothing !== undefined` → `d.hmm_smoothing_coefficient !== undefined`
3. `frontend/src/pages/command-center/CommandCenter.tsx`：RL参数表单字段名同步更新

**验收**: 前端发送 `api.updateRlParams({hmm_smoothing_coefficient: 1.0})` 后端正确解析

---

### Task 2: ALIGN-P0-02: Redis psubscribe模式修复

**优先级**: P0（阻塞）
**修改文件**: `src/infrastructure/api_gateway.py`

**具体操作**:
1. REDIS_CHANNELS从 `("ob:", "hmm:", "strategy:", "rl:", "nlp:", "system:")` 改为 `("ob:*", "hmm:*", "strategy:*", "rl:*", "nlp:*", "system:*")`
2. `_redis_listener`中 `subscribe` 改为 `psubscribe`
3. 消息类型判断从 `message.get("type") == "message"` 改为 `message.get("type") in ("message", "pmessage")`
4. 解析pmessage消息的channel字段（非pattern字段），broadcast时使用完整channel名

**验收**: 后端L2发布 `hmm:regime` 消息到Redis → API Gateway收到并广播至前端WS → 前端HmmStore更新

---

### Task 3: ALIGN-P0-03: AuditLogPage统一客户端

**优先级**: P0（阻塞）
**修改文件**:
- `frontend/src/pages/audit/AuditLogPage.tsx` — 删除独立request函数，改用api调用
- `frontend/src/types/index.ts` — 新增AuditLogEntry接口导出

**具体操作**:
1. `frontend/src/types/index.ts` 新增AuditLogEntry接口（从AuditLogPage局部定义提升）
2. `frontend/src/pages/audit/AuditLogPage.tsx`：
   - 删除独立request函数（第115-123行）
   - 新增 `import { api } from "../../api/client"`
   - 改为 `import type { AuditLogEntry } from "../../types"`
   - `fetchLogs` 改用 `api.getAuditLogs()`
   - `handleExport` 改用 `api.exportAuditLogs()`

**验收**: 审计日志页面通过统一客户端请求数据，401自动刷新生效

---

### Task 4: ALIGN-P0-04: exchange_api_keys语义对齐

**优先级**: P0（阻塞）
**修改文件**:
- `src/infrastructure/api_gateway.py` — 新增ExchangeKeysUpdate模型，修改ConfigUpdateRequest，修改update_config处理逻辑，修改_live_config初始化和get_config返回
- `frontend/src/types/index.ts` — 新增ExchangeKeyStatus接口，修改SystemConfig字段类型
- `frontend/src/pages/system-settings/SystemSettings.tsx` — 密钥展示逻辑适配新格式
- `frontend/src/components/shared/AddExchangeKeyModal.tsx` — updateConfig调用格式修改
- `frontend/src/pages/onboarding/OnboardingPage.tsx` — updateConfig调用格式修改

**具体操作**:
1. 后端新增 `ExchangeKeysUpdate(BaseModel)`：`exchange: str, api_key: str, secret: str, passphrase: str`
2. 后端 `ConfigUpdateRequest.exchange_api_keys` 从 `Optional[Dict[str, str]]` 改为 `Optional[ExchangeKeysUpdate]`
3. 后端 `update_config` 中 `keys.get("api_key", "")` 改为 `keys.api_key` 等
4. 后端 `_live_config` 初始化 `"exchange_api_keys"` 改为 `{"okx": {"configured": False, "verified": False}}`
5. 后端 `get_config` 返回时exchange_api_keys为状态格式
6. 前端新增 `ExchangeKeyStatus { configured: boolean; verified: boolean }`
7. 前端 `SystemConfig.exchange_api_keys` 类型改为 `Record<string, ExchangeKeyStatus>`
8. 前端 `SystemSettings` 展示逻辑适配：`Object.entries(exchange_api_keys).map(([exchange, status]) => ...)` 展示status.configured/status.verified
9. 前端 `AddExchangeKeyModal` 发送格式改为 `{ exchange: "okx", api_key, secret, passphrase }`
10. 前端 `OnboardingPage` 发送格式同上

**验收**: SystemSettings正确展示交易所密钥状态（OKX: configured/verified），AddExchangeKeyModal提交后密钥正确存储

---

### Task 5: ALIGN-P0-05: Auth中间件强制认证

**优先级**: P0（阻塞）
**修改文件**: `src/infrastructure/api_gateway.py`

**具体操作**:
1. `auth_and_rate_limit_middleware` 中，在 `if auth_header.startswith("Bearer ")` 的验证token逻辑之后，增加 `else` 分支
2. `else` 分支返回 `JSONResponse(status_code=401, content={"code": "AUTH_REQUIRED", "message": "请先登录", "detail": "Authorization header required"})`
3. 确保PUBLIC_PATHS中的端点仍被放行（在Bearer检查之前已有PUBLIC_PATHS判断）

**验收**: 未携带Authorization header的请求访问非PUBLIC_PATHS端点时返回401

---

## Phase 2: P1 缺失修复

### Task 6: ALIGN-P1-01: AuthStore role字段

**优先级**: P1
**修改文件**:
- `src/infrastructure/auth.py` — _TokenEntry新增role字段，AuthToken新增role字段，authenticate设置role
- `src/infrastructure/api_gateway.py` — login端点响应新增role字段
- `frontend/src/stores/authStore.ts` — AuthState新增role + setRole
- `frontend/src/api/client.ts` — LoginResponse新增role字段，登录成功后调用setRole

**具体操作**:
1. 后端 `_TokenEntry` 新增 `role: str = "admin"`
2. 后端 `AuthToken` 新增 `role: str = "admin"`
3. 后端 `authenticate` 创建 `_TokenEntry` 时设置 `role="admin"`
4. 后端 login端点响应新增 `"role": token.role`
5. 前端 `AuthState` 新增 `role: string | null` + `setRole: (role: string) => void`
6. 前端 `LoginResponse` 新增 `role: string`
7. 前端登录成功后调用 `useAuthStore.getState().setRole(res.role)`

**验收**: 用户登录成功后AuthStore存储role="admin"

---

### Task 7: ALIGN-P1-02 + P3-02: PricingPage数据绑定与加载状态

**优先级**: P1
**修改文件**: `frontend/src/pages/pricing/PricingPage.tsx`

**具体操作**:
1. 新增useState：`options: OptionQuote[]`、`greeks: GreeksVectorized | null`、`loading: boolean`、`error: string`
2. 新增useEffect：调用 `api.getOptionChain()` 和 `api.getGreeks()` 填充state
3. DataGrid的data从 `[]` 改为 `options`
4. Greeks Summary从硬编码"—"改为绑定greeks字段值
5. 新增loading骨架屏和error提示

**验收**: Pricing页面显示真实期权链数据和Greeks值，加载中显示骨架屏

---

### Task 8: ALIGN-P1-03: Risk Config前端UI

**优先级**: P1
**修改文件**:
- `frontend/src/types/index.ts` — 新增RiskConfig接口
- `frontend/src/api/client.ts` — 新增getRiskConfig()方法
- `frontend/src/components/shared/RiskConfigSection.tsx` — 新增组件
- `frontend/src/pages/system-settings/SystemSettings.tsx` — 嵌入RiskConfigSection

**具体操作**:
1. `types/index.ts` 新增 `RiskConfig` 接口：`{strategy?: object; execution?: object; doom_hedge?: object; rl?: object}`
2. `client.ts` 新增 `getRiskConfig: () => request<RiskConfig>("/config/risk")`
3. 新增 `RiskConfigSection.tsx` 组件，展示strategy/execution/doom_hedge/rl配置
4. `SystemSettings.tsx` 嵌入RiskConfigSection

**验收**: SystemSettings页面展示风控配置

---

### Task 9: ALIGN-P1-04 + P2-06: Onboarding调用start与useState副作用修复

**优先级**: P1
**修改文件**:
- `frontend/src/api/client.ts` — 新增startSystem()方法
- `frontend/src/pages/onboarding/OnboardingPage.tsx` — Step 3调用startSystem + useState改为useEffect

**具体操作**:
1. `client.ts` 新增 `startSystem: () => request<{ok: boolean, signal: string}>("/start", {method: "POST"})`
2. `OnboardingPage.tsx` handleNext在step===STEPS.length-1时先调用 `await api.startSystem()` 再navigate
3. `OnboardingPage.tsx` 第169行 `useState(() => {api.getStatus().then(...)})` 改为 `useEffect(() => {api.getStatus().then(...).catch(...)}, [])`

**验收**: Onboarding Step 3点击START时触发系统启动，StartupCheckDisplay使用useEffect初始化

---

### Task 10: ALIGN-P1-05 + P2-04: 持仓展示组件与PositionData接口

**优先级**: P1
**修改文件**:
- `frontend/src/types/index.ts` — 新增PositionData接口
- `frontend/src/api/client.ts` — getPositions返回类型从any[]改为PositionData[]
- `frontend/src/components/shared/PositionsSection.tsx` — 新增组件
- `frontend/src/pages/hud/HudDashboard.tsx` — 嵌入PositionsSection

**具体操作**:
1. `types/index.ts` 新增PositionData接口（与后端PositionData字段对齐）
2. `client.ts` `getPositions` 返回类型从 `any[]` 改为 `PositionData[]`
3. 新增 `PositionsSection.tsx` 组件，展示持仓数据表格
4. `HudDashboard.tsx` 嵌入PositionsSection

**验收**: HUD Dashboard展示持仓数据，PositionData有明确类型定义

---

### Task 11: ALIGN-P1-06: WS JWT认证

**优先级**: P1
**修改文件**:
- `src/infrastructure/api_gateway.py` — websocket_endpoint增加JWT验证
- `frontend/src/api/websocket.ts` — connect()附加token参数，onclose处理4401

**具体操作**:
1. 后端 `websocket_endpoint` 从query参数提取token：`token = ws.query_params.get("token")`
2. 后端验证token：`username = _auth_service.validate_token(token)`
3. 后端无效时：先 `await ws.accept()` 再 `await ws.close(code=4401)` 后return
4. 前端 `WsConnectionManager.connect()` 从AuthStore获取accessToken
5. 前端连接URL：`new WebSocket(\`${WS_BASE}?token=${token}\`)`
6. 前端onclose处理：code===4401时不重连

**验收**: 未携带token的WS连接被拒绝（4401），携带有效token的连接正常建立

---

### Task 12: ALIGN-P1-07: StrategyStore数据源

**优先级**: P1
**修改文件**:
- `src/infrastructure/api_gateway.py` — 新增GET /api/v1/strategy/agents端点
- `frontend/src/api/client.ts` — 新增getStrategyAgents()方法
- `frontend/src/components/layout/AppShell.tsx` — 初始化时调用填充Store

**具体操作**:
1. 后端新增端点：
   ```python
   @app.get("/api/v1/strategy/agents")
   async def get_strategy_agents():
       return _strategy_agents
   ```
2. `client.ts` 新增 `getStrategyAgents: () => request<StrategyAgent[]>("/strategy/agents")`
3. `AppShell.tsx` useEffect初始化时调用 `api.getStrategyAgents()` 填充 `useStrategyStore`

**验收**: Command Center的Active Agents区域显示策略列表

---

### Task 13: ALIGN-P1-08: Health Check前端调用

**优先级**: P1
**修改文件**:
- `frontend/src/api/client.ts` — 新增getHealth()方法
- `frontend/src/pages/system-settings/SystemSettings.tsx` — 系统信息区域新增Redis连接状态展示

**具体操作**:
1. `client.ts` 新增 `getHealth: () => request<{status: string, redis: string}>("/health")`
2. `SystemSettings.tsx` 系统信息区域新增Redis连接状态展示

**验收**: SystemSettings页面展示Redis连接状态

---

## Phase 3: P2 不一致修复

### Task 14: ALIGN-P2-01: OrderSide枚举对齐

**优先级**: P2
**修改文件**:
- `frontend/src/types/index.ts` — ExecutionEntry.side枚举值修改
- ActivityLog中side显示逻辑适配

**具体操作**:
1. `ExecutionEntry.side` 从 `"BUY" | "SEL"` 改为 `"buy" | "sell"`
2. ActivityLog中side显示逻辑从大写判断改为小写判断

**验收**: 前端正确匹配后端返回的"buy"/"sell"枚举值

---

### Task 15: ALIGN-P2-02: LogEntry level枚举对齐

**优先级**: P2
**修改文件**:
- `frontend/src/types/index.ts` — LogEntry.level枚举值修改
- `frontend/src/pages/audit/AuditLogPage.tsx` — level显示判断适配

**具体操作**:
1. `LogEntry.level` 从 `"INFO" | "WARN" | "CRIT" | "DEBUG"` 改为 `"INFO" | "WARNING" | "CRITICAL" | "DEBUG"`
2. `AuditLogPage.tsx` level显示判断从 `"CRIT"`/`"WARN"` 改为 `"CRITICAL"`/`"WARNING"`

**验收**: ActivityLog和AlertCenter使用统一的级别命名

---

### Task 16: ALIGN-P2-03: HmmState.confidence类型修复

**优先级**: P2
**修改文件**: `frontend/src/types/index.ts`

**具体操作**:
1. `HmmState.confidence` 从 `Record<string, number>` 改为 `number`

**验收**: 前端正确解析后端返回的float confidence值

---

### Task 17: ALIGN-P3-03: ConfigStore双向绑定

**优先级**: P3
**修改文件**: `frontend/src/pages/system-settings/SystemSettings.tsx`

**具体操作**:
1. 删除localConfig useState
2. 直接使用ConfigStore读写
3. 修改时同步更新Store和API

**验收**: SystemSettings配置修改与ConfigStore同步，页面切换后配置不回退

---

## Phase 4: 测试验证

### Task 18: 运行全量测试

**操作**: 运行 `python -m pytest tests/ -x -q` 确保所有833+测试通过

### Task 19: 前端构建验证

**操作**: 运行 `npm run build` 确保前端构建成功，TypeScript类型检查通过

### Task 20: 端到端冒烟测试

**操作**: 手动验证关键流程：
1. 登录 → AuthStore存储role
2. Onboarding → 调用startSystem
3. Command Center → RL参数修改后端生效
4. Audit Log → 统一客户端请求
5. System Settings → 密钥状态正确展示
6. WS连接 → JWT认证生效