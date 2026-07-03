# 产品交付差距 — 编码任务列表

> 基于 spec.md 需求规格和 design.md 技术设计生成，覆盖 P0 阻塞交付 + P1 关键缺失需求。

---

## Group 0：P0 阻塞交付（前端认证 + 登录 + API Key + Greeks + 持仓API + 看门狗 + 错误友好化 + 密码安全）

> 8项P0需求，按依赖关系排序。前端认证基础设施先行，后续任务可并行。

### 0.1 前端 AuthStore + api/client.ts JWT 注入

- [ ] 新增 `frontend/src/stores/authStore.ts`，实现 Zustand AuthStore（accessToken / refreshToken / role / mustChangePassword / setTokens / clearTokens / isAuthenticated），token 仅内存存储，禁止 localStorage
- [ ] 改造 `frontend/src/api/client.ts` 的 request 函数：从 AuthStore 读取 accessToken 注入 `Authorization: Bearer {token}` header；401 响应拦截→调用 refresh→成功则重试原始请求→失败则 clearTokens + 跳转 `/login`
- [ ] 新增 api 方法：`login(username, password)` → POST `/api/v1/auth/login`、`refreshToken(refresh)` → POST `/api/v1/auth/refresh`、`logout()` → POST `/api/v1/auth/logout`
- [ ] 验收：未登录时所有 API 请求返回 401 并跳转 `/login`；登录后请求自动携带 Bearer token；token 过期后自动 refresh

**涉及文件**：`frontend/src/stores/authStore.ts`（新增）、`frontend/src/api/client.ts`（改造）
**依赖**：无

### 0.2 前端登录页面 + AuthGuard + 路由扩展

- [ ] 新增 `frontend/src/pages/login/LoginPage.tsx`：用户名+密码表单，调用 `api.login`，登录成功后 `AuthStore.setTokens` 并跳转原始目标页；mustChangePassword=True 时弹出 PasswordChangeModal
- [ ] 新增 `frontend/src/components/shared/AuthGuard.tsx`：包裹 AppShell，检查 `AuthStore.isAuthenticated`，未认证时重定向 `/login`；`/login` 和 `/onboarding` 路由免守卫
- [ ] 改造 `frontend/src/App.tsx`：新增 `/login` 路由→LoginPage；AppShell 外层包裹 AuthGuard
- [ ] 验收：未登录访问任意页面自动跳转 `/login`；登录成功后跳转 Dashboard；页面刷新后 token 丢失需重新登录

**涉及文件**：`frontend/src/pages/login/LoginPage.tsx`（新增）、`frontend/src/components/shared/AuthGuard.tsx`（新增）、`frontend/src/App.tsx`（改造）
**依赖**：0.1 AuthStore

### 0.3 API Key 输入可操作（AddExchangeKeyModal + 验证端点）

- [ ] 新增 `frontend/src/components/shared/AddExchangeKeyModal.tsx`：3 个输入框（API Key / Secret Key / Passphrase）+ sandbox 开关 + "验证"按钮，调用 `api.verifyKeys`；验证成功后自动调用 `api.updateConfig` 保存加密密钥；验证失败展示具体错误
- [ ] 新增 `frontend/src/api/client.ts` 方法：`verifyKeys(keys)` → POST `/api/v1/config/verify-keys`、`getKeysStatus()` → GET `/api/v1/config/keys-status`
- [ ] 新增 API Gateway 端点 `POST /api/v1/config/verify-keys`：接收 API Key 三元组 + sandbox 标志，创建临时 OKXAdapter(sandbox=True) 调用 get_account_config 验证，返回 `{valid: bool, error: str|null}`；验证请求不记录 API Key 明文到日志
- [ ] 新增 API Gateway 端点 `GET /api/v1/config/keys-status`：检查 EncryptedFileStore 中 okx.api_key 是否存在，返回 `{configured: bool, verified: bool, exchange: str}`
- [ ] 改造 `frontend/src/pages/system-settings/SystemSettings.tsx`："Add Exchange Key" 按钮 onClick 打开 AddExchangeKeyModal；API Key 展示区改为遮罩显示 + 删除按钮 + 验证状态标识
- [ ] 验收：点击"Add Exchange Key"弹出输入模态框；输入 API Key 后验证成功则加密保存并刷新展示；验证失败展示具体中文错误

**涉及文件**：`frontend/src/components/shared/AddExchangeKeyModal.tsx`（新增）、`frontend/src/pages/system-settings/SystemSettings.tsx`（改造）、`frontend/src/api/client.ts`（扩展）、`src/infrastructure/api_gateway.py`（新增 2 个端点）
**依赖**：0.1 AuthStore（前端 JWT 认证）

### 0.4 PositionTracker Greeks 真实化（GreeksProvider）

- [ ] 新增 `src/layer4_execution/greeks_provider.py`：GreeksProvider 类，`get_greeks(symbol, entry_price)` → GreeksData；内部缓存 Dict[str, Tuple[GreeksData, float]]，TTL=300s；优先级：OKX API → BlackScholesPricer 计算 → 标记 is_valid=False
- [ ] 新增 GreeksData dataclass：delta / gamma / theta / vega / dte / is_valid / source / cached_at
- [ ] 改造 `src/layer4_execution/execution_engine.py`：构造函数新增 `greeks_provider: Optional[GreeksProvider]` 参数；on_fill 前调用 `greeks_provider.get_greeks` 填充 PositionData 的 Greeks 字段；GreeksData.is_valid=False 时发布 system:alert CRITICAL 并进入安全模式（禁止新开仓）
- [ ] 改造 `src/main.py` 的 `_l4_daemon_main`：创建 GreeksProvider 实例并注入 ExecutionEngineV2
- [ ] 验收：on_fill 时 PositionData 的 delta/gamma/vega/dte 为真实值而非硬编码 0.0；OKX API 不可用时降级到 BS 计算；两者均失败时进入安全模式

**涉及文件**：`src/layer4_execution/greeks_provider.py`（新增）、`src/layer4_execution/execution_engine.py`（改造）、`src/main.py`（改造）
**依赖**：无（后端独立）

### 0.5 持仓 API 真实数据（Redis 持仓发布 + 端点改造）

- [ ] 改造 `src/main.py` 的 `_l4_daemon_main`：主循环中每 check_interval 发布 `PositionTracker.get_snapshot()` 到 Redis `execution:positions` 键
- [ ] 改造 `src/infrastructure/api_gateway.py` 的 `get_positions` 端点：从 Redis 读取 `execution:positions` 键解析返回；Redis 不可用时返回空数组 + 日志 WARNING
- [ ] 验收：GET `/api/v1/positions` 返回真实持仓列表（含 delta/gamma/vega/dte）；L4 未运行时返回空数组

**涉及文件**：`src/main.py`（改造）、`src/infrastructure/api_gateway.py`（改造）
**依赖**：0.4 GreeksProvider（持仓数据需含真实 Greeks）

### 0.6 L4 看门狗（L4Watchdog + 心跳发布）

- [ ] 新增 `src/layer4_execution/l4_heartbeat_publisher.py`：L4HeartbeatPublisher 类，每 30 秒发布 `l4:heartbeat` 到 Redis（`Redis.set("l4:heartbeat", timestamp)`）
- [ ] 新增 `src/infrastructure/l4_watchdog.py`：L4Watchdog 类，`monitor_loop(l4_process, restart_fn)` 协程每 30 秒检查 `_l4_process.is_alive()`；进程退出时检查 1 小时内重启次数 <3 则重启 + 发布 WARNING；>=3 则发布 CRITICAL + 停止自动重启；心跳超时 90s 视为不健康，终止并重启
- [ ] 改造 `src/main.py` 的 `_l4_daemon_main`：集成 L4HeartbeatPublisher，主循环中发布心跳
- [ ] 改造 `src/main.py` 的 `AVV2Orchestrator.run()`：启动 `_l4_watchdog_loop` 协程调用 L4Watchdog.monitor_loop
- [ ] 验收：L4 进程崩溃后 60 秒内自动重启并发布 system:alert；1 小时内重启超 3 次发布 CRITICAL 并停止自动重启

**涉及文件**：`src/layer4_execution/l4_heartbeat_publisher.py`（新增）、`src/infrastructure/l4_watchdog.py`（新增）、`src/main.py`（改造）
**依赖**：无（后端独立）

### 0.7 错误提示友好化（ErrorCodeMapper + ErrorBoundary + 后端结构化错误）

- [ ] 新增 `frontend/src/utils/ErrorCodeMapper.ts`：OKX 错误码映射表（51001→"账户余额不足"、51002→"API Key无效"、51003→"签名验证失败"、51401→"订单数量超出限制"、51410→"保证金不足，无法开仓"）；HTTP 状态码映射（401→"登录已过期"、403→"权限不足"、429→"请求过于频繁"、5xx→"系统繁忙"）；业务错误码映射（MARGIN_EXCEEDED→"保证金不足"、MMP_FROZEN→"做市保护已触发"）
- [ ] 新增 `frontend/src/components/shared/ErrorBoundary.tsx`：捕获子组件渲染错误，展示友好错误页面"页面加载异常，请刷新重试" + "刷新页面"按钮
- [ ] 改造 `src/infrastructure/api_gateway.py`：所有 HTTPException 统一格式 `{code: str, message: str, detail: str}`；code 为业务错误码，message 为中文业务描述
- [ ] 改造 `frontend/src/api/client.ts` 的 request 函数：解析错误响应的 code/message/detail 字段，通过 ErrorCodeMapper 映射后 throw 中文错误
- [ ] 验收：OKX 返回 51001 时前端显示"账户余额不足，请充值后重试"；渲染错误不白屏，展示友好提示；所有面向用户的错误提示为中文

**涉及文件**：`frontend/src/utils/ErrorCodeMapper.ts`（新增）、`frontend/src/components/shared/ErrorBoundary.tsx`（新增）、`src/infrastructure/api_gateway.py`（改造）、`frontend/src/api/client.ts`（改造）
**依赖**：0.1 AuthStore（401 拦截逻辑）

### 0.8 默认密码安全化（deploy.sh + AuthService + PasswordChangeModal）

- [ ] 改造 `scripts/deploy.sh`：检查 `AVV_ADMIN_PASSWORD` 环境变量，值为"admin"或空时拒绝启动并输出提示；提供交互式密码输入（read -s）
- [ ] 扩展 `src/infrastructure/auth.py`：authenticate 方法增加默认密码检测，使用默认密码登录时返回 `AuthToken(must_change_password=True)`；新增 `change_password(username, old_password, new_password)` 方法
- [ ] 新增 API Gateway 端点 `POST /api/v1/auth/change-password`：验证旧密码→更新密码哈希→EncryptedFileStore.set("password_changed", "true")；新密码不可为"admin"，长度至少 8 位
- [ ] 新增 `frontend/src/components/shared/PasswordChangeModal.tsx`：旧密码+新密码+确认密码表单；mustChangePassword=True 时不可关闭，强制修改；修改成功后跳转 Dashboard
- [ ] 验收：deploy.sh 检测到默认密码拒绝启动；首次登录使用默认密码时强制跳转修改密码页；密码修改后 password_changed 标志持久化

**涉及文件**：`scripts/deploy.sh`（改造）、`src/infrastructure/auth.py`（扩展）、`src/infrastructure/api_gateway.py`（新增端点）、`frontend/src/components/shared/PasswordChangeModal.tsx`（新增）
**依赖**：0.2 LoginPage（PasswordChangeModal 集成点）

---

## Group 1：P1 关键缺失（告警中心 + 闪崩保护 + 亏损熔断 + L4 心跳 + 内存监控）

> 5项P1需求，覆盖运维可观测性和交易安全。Group 1 内任务可并行。

### 1.1 前端告警中心页面（AlertStore + AlertCenterPage + CRITICAL 弹窗）

- [ ] 新增 `frontend/src/stores/alertStore.ts`：useAlertStore（alerts: AlertEntry[]，按 CRITICAL/WARNING/INFO 分类；addAlert / dismissAlert / clearAll 方法；CRITICAL 告警触发弹窗标志）
- [ ] 新增 `frontend/src/pages/alerts/AlertCenterPage.tsx`：告警列表 CRITICAL 置顶、按时间倒序；筛选（级别 / 模块 / 时间范围）；每条告警附带建议操作按钮；30 天前已处理告警自动归档
- [ ] 新增 `frontend/src/components/shared/CriticalAlertModal.tsx`：CRITICAL 告警到达时自动弹出；展示告警内容和建议操作；不可关闭直到用户确认
- [ ] 改造 `frontend/src/stores/index.ts` 的 `initWsSubscriptions`：增加 `system:alert` 频道订阅，告警消息路由到 useAlertStore.addAlert
- [ ] 改造 `frontend/src/App.tsx`：新增 `/alerts` 路由→AlertCenterPage
- [ ] 验收：后端发布 CRITICAL 告警→前端弹窗显示告警内容；告警列表按级别筛选；CRITICAL 告警置顶

**涉及文件**：`frontend/src/stores/alertStore.ts`（新增）、`frontend/src/pages/alerts/AlertCenterPage.tsx`（新增）、`frontend/src/components/shared/CriticalAlertModal.tsx`（新增）、`frontend/src/stores/index.ts`（改造）、`frontend/src/App.tsx`（改造）
**依赖**：0.1 AuthStore（JWT 认证）

### 1.2 闪崩保护（FlashCrashDetector）

- [ ] 新增 `src/layer4_execution/flash_crash_detector.py`：FlashCrashDetector 类，`update_price(price, timestamp)` 更新 1 分钟滑动窗口检测价格下跌超 5%；`is_flash_crash_active` 属性；`can_open_new_position()` 方法（闪崩时仅允许平仓和 Doom Hedge）；保护持续至少 5 分钟；发布 system:alert CRITICAL
- [ ] 改造 `src/layer4_execution/execution_engine.py`：execute_order 入口增加 `flash_crash_detector.can_open_new_position()` 检查；闪崩激活时拒绝新开仓（平仓和 Doom Hedge 除外）
- [ ] 改造 `src/main.py` 的 `_l4_daemon_main`：创建 FlashCrashDetector 实例，在主循环中调用 update_price 并注入 ExecutionEngineV2
- [ ] 验收：BTC 价格 1 分钟内下跌 6%→系统自动暂停新开仓；5 分钟后评估解除；前端显示"闪崩保护已激活"

**涉及文件**：`src/layer4_execution/flash_crash_detector.py`（新增）、`src/layer4_execution/execution_engine.py`（改造）、`src/main.py`（改造）
**依赖**：0.6 L4Watchdog（L4 daemon 改造基础）

### 1.3 连续亏损熔断（LossCircuitBreaker）

- [ ] 新增 `src/layer4_execution/loss_circuit_breaker.py`：LossCircuitBreaker 类，`update_daily_pnl(date, pnl)` 记录每日 PnL；连续 N 天（默认 3 天）亏损时激活熔断；`is_circuit_break_active` 属性；`get_position_reduction_ratio()` 返回降仓比例（默认 0.5）；发布 system:alert WARNING
- [ ] 改造 `src/main.py` 的 `_l4_daemon_main`：创建 LossCircuitBreaker 实例，每日结算时调用 update_daily_pnl；熔断激活时执行降仓操作
- [ ] 验收：连续 3 天组合亏损→自动降仓至 50% + 发布 WARNING 告警

**涉及文件**：`src/layer4_execution/loss_circuit_breaker.py`（新增）、`src/main.py`（改造）
**依赖**：0.6 L4Watchdog（L4 daemon 改造基础）

### 1.4 L4 心跳监控（L4HeartbeatPublisher 集成 + Orchestrator 心跳检测）

- [ ] 改造 `src/main.py` 的 `_l4_daemon_main`：集成 L4HeartbeatPublisher，主循环中每 30 秒发布 `l4:heartbeat` 到 Redis（`Redis.set("l4:heartbeat", timestamp)`）
- [ ] 改造 `src/infrastructure/l4_watchdog.py`：L4Watchdog.monitor_loop 增加心跳超时检测，90 秒无心跳视为不健康，终止并重启 L4 进程
- [ ] 验收：L4 daemon 每 30 秒发布心跳；90 秒无心跳→Orchestrator 自动重启 L4 + 发布 WARNING

**涉及文件**：`src/main.py`（改造）、`src/infrastructure/l4_watchdog.py`（改造）
**依赖**：0.6 L4Watchdog（看门狗基础）

### 1.5 内存监控与自动降级（MemoryMonitor）

- [ ] 新增 `src/infrastructure/memory_monitor.py`：MemoryMonitor 类，`check()` 返回 MemoryStatus（used_gb / total_gb / percent / level / should_degrade）；超 1.5GB 发布 system:alert WARNING；超 2GB 发布 system:alert CRITICAL + should_degrade=True
- [ ] 改造 `src/main.py` 的 `AVV2Orchestrator`：`_system_subscriber` 增加 `memory:degrade` 频道订阅；收到降级信号后停止 L5 RL 训练循环；内存恢复后自动恢复 L5
- [ ] 验收：内存占用达 1.8GB→发布 WARNING 告警 + 停止 L5 RL 训练；内存恢复后自动恢复 L5

**涉及文件**：`src/infrastructure/memory_monitor.py`（新增）、`src/main.py`（改造）
**依赖**：0.6 L4Watchdog（Orchestrator 改造基础）

---

## Group 2：P1 数据可靠性（数据回填 + 质量校验）

> 2项P1需求，覆盖数据可靠性。Group 2 内任务可并行。

### 2.1 数据质量校验（DataValidator）

- [ ] 新增 `src/layer1_ingestion/data_validator.py`：DataValidator 类，`validate(data_point)` 校验价格非负、时间戳递增、无异常跳变（价格变动超 50% 标记）；`check_continuity(last_timestamp, current_timestamp, expected_interval)` 检查时序连续性；校验失败发布 system:alert WARNING
- [ ] 新增 ValidationResult dataclass：is_valid / errors / warnings
- [ ] 改造 DataIngestor：fetch_all 后调用 DataValidator.validate，校验失败拒绝入库
- [ ] 验收：收到价格为负的数据→数据被拒绝入库 + 发布 WARNING 告警；时间戳不递增的数据被拒绝

**涉及文件**：`src/layer1_ingestion/data_validator.py`（新增）、DataIngestor（改造）
**依赖**：无（后端独立）

### 2.2 历史数据回填（DataBackfiller）

- [ ] 新增 `src/layer1_ingestion/data_backfiller.py`：DataBackfiller 类，`detect_and_fill_gaps(symbol, last_timestamp)` 检测缺口并回填；`backfill(symbol, start_time, end_time)` 从 OKX REST API 回填缺失数据；遵守 OKX REST API 限流（20req/2s），回填请求排队；回填数据经 DataValidator 校验后入库；与实时数据重叠时保留实时数据
- [ ] 改造 DataIngestor：定期（每 5 分钟）调用 DataBackfiller.detect_and_fill_gaps
- [ ] 验收：系统启动后发现最近 1 小时数据缺失→自动从 OKX REST API 拉取缺失数据；回填请求不阻塞实时数据请求

**涉及文件**：`src/layer1_ingestion/data_backfiller.py`（新增）、DataIngestor（改造）
**依赖**：2.1 DataValidator（回填数据需校验）

---

## Group 3：P1 用户体验（Onboarding + 审计日志端点 + 启动状态可视化）

> 3项P1需求，覆盖用户体验和合规。Group 3 内任务可并行。

### 3.1 Onboarding 引导流程（OnboardingPage + keys-status 端点）

- [ ] 新增 `frontend/src/pages/onboarding/OnboardingPage.tsx`：3 步引导（Step 1: 欢迎页 + API Key 输入复用 AddExchangeKeyModal；Step 2: API Key 验证 + 加密保存；Step 3: 启动系统 + 自检进度展示复用 StartupProgress）
- [ ] 改造 `frontend/src/components/layout/AppShell.tsx`：useEffect 中调用 `GET /api/v1/config/keys-status`；configured=False 时重定向 `/onboarding`
- [ ] 改造 `frontend/src/App.tsx`：新增 `/onboarding` 路由→OnboardingPage
- [ ] 验收：首次启动未配置 API Key→自动跳转 Onboarding 页面；3 步引导完成后跳转 Dashboard

**涉及文件**：`frontend/src/pages/onboarding/OnboardingPage.tsx`（新增）、`frontend/src/components/layout/AppShell.tsx`（改造）、`frontend/src/App.tsx`（改造）
**依赖**：0.3 AddExchangeKeyModal（复用）、3.3 StartupProgress（复用）

### 3.2 审计日志查询端点 + 前端审计日志页面

- [ ] 扩展 `src/infrastructure/persistence.py`：新增 `query_audit_logs(start_time, end_time, operation_type, page, page_size)` 方法，读取 JSONL 文件按条件筛选返回分页结果
- [ ] 新增 API Gateway 端点 `GET /api/v1/audit/logs`：调用 PersistenceStore.query_audit_logs；RBAC 校验 admin/observer 可访问；查询范围超 30 天返回 400
- [ ] 新增 API Gateway 端点 `GET /api/v1/audit/logs/export`：调用 PersistenceStore.query_audit_logs 转换为 CSV 格式返回；RBAC 校验仅 admin 可访问
- [ ] 新增 `frontend/src/pages/audit/AuditLogPage.tsx`：审计日志列表 + 时间范围/操作类型筛选 + 分页 + 导出 CSV 按钮
- [ ] 改造 `frontend/src/App.tsx`：新增 `/audit` 路由→AuditLogPage
- [ ] 验收：用户进入审计日志页面→展示审计记录列表，支持筛选和分页；导出 CSV 下载成功

**涉及文件**：`src/infrastructure/persistence.py`（扩展）、`src/infrastructure/api_gateway.py`（新增 2 个端点）、`frontend/src/pages/audit/AuditLogPage.tsx`（新增）、`frontend/src/App.tsx`（改造）
**依赖**：0.1 AuthStore（JWT 认证）

### 3.3 启动状态可视化（StartupProgress + startup/status 端点）

- [ ] 新增 API Gateway 端点 `GET /api/v1/startup/status`：从 Redis 读取 `startup:check_result` 键，返回 `{steps: List[CheckStepResult], all_passed: bool, degraded_mode: bool}`
- [ ] 改造 `src/infrastructure/startup_self_test.py`：自检完成后将结果写入 Redis `startup:check_result` 键
- [ ] 新增 `frontend/src/components/shared/StartupProgress.tsx`：展示 5 步自检进度，每步通过/失败状态，失败步骤标红并显示原因
- [ ] 验收：系统启动中→前端显示 5 步自检进度，失败步骤标红并显示原因

**涉及文件**：`src/infrastructure/api_gateway.py`（新增端点）、`src/infrastructure/startup_self_test.py`（改造）、`frontend/src/components/shared/StartupProgress.tsx`（新增）
**依赖**：0.1 AuthStore（JWT 认证）

---

## Group 4：集成验证与回归测试

> 确保所有新增功能不破坏存量 751 测试，端到端链路验证。

### 4.1 P0 功能端到端验证

- [ ] 验证前端 JWT 认证完整链路：未登录→跳转 `/login`→登录成功→API 请求携带 token→token 过期自动 refresh→refresh 失败跳转登录
- [ ] 验证 API Key 输入验证链路：SystemSettings→AddExchangeKeyModal→验证成功→加密保存→刷新展示
- [ ] 验证持仓真实数据链路：L4 daemon 发布持仓到 Redis→API Gateway 读取返回→前端展示真实 Greeks
- [ ] 验证 L4 看门狗链路：手动终止 L4 进程→60 秒内自动重启→1 小时内重启超 3 次停止自动重启
- [ ] 验证错误友好化：模拟 OKX 51001 错误→前端显示"账户余额不足"；模拟渲染错误→ErrorBoundary 展示友好提示
- [ ] 验证默认密码安全化：deploy.sh 检测默认密码拒绝启动；首次登录强制修改密码

**涉及文件**：全部 P0 相关文件
**依赖**：Group 0 全部完成

### 4.2 P1 功能端到端验证

- [ ] 验证告警中心：后端发布 CRITICAL 告警→前端弹窗 + 告警列表新增记录
- [ ] 验证闪崩保护：模拟价格 1 分钟下跌 6%→系统暂停新开仓 + 前端显示"闪崩保护已激活"
- [ ] 验证连续亏损熔断：模拟连续 3 天亏损→系统降仓至 50% + 发布 WARNING
- [ ] 验证数据质量校验：发送价格为负的数据→数据被拒绝 + 发布 WARNING
- [ ] 验证 Onboarding 引导：首次启动→跳转 Onboarding→3 步引导完成→跳转 Dashboard
- [ ] 验证审计日志查询：进入审计日志页面→筛选+分页+导出 CSV

**涉及文件**：全部 P1 相关文件
**依赖**：Group 1-3 全部完成

### 4.3 存量回归测试

- [ ] 运行全量测试套件，确保 751 测试全部通过
- [ ] 确认 API Gateway 纪律：零导入 L1-L5 代码，仅通过 redis.asyncio 交互
- [ ] 确认红线约束：禁止 bfill、8% 回撤死亡惩罚、15% 保证金截断未受影响
- [ ] 确认前端设计规范：0px 圆角、Background #12131a、Primary #a4c9ff

**涉及文件**：全项目
**依赖**：Group 0-3 全部完成