# 生产硬化（Production Hardening）— 编码任务列表

> 将AVV量化期权交易系统从"可运行原型"升级为"填入API Key即可生产运行"的完整系统。

---

## Group 0：基础设施（启动自检 + SecretStore集成 + OKXAdapter真实签名）

> 所有后续Group依赖本组任务完成。本组任务之间可并行执行。

### 0.1 实现 OKX 错误码分类处理器

- [ ] 在 `src/layer1_ingestion/okx_error_classifier.py` 中实现 `OKXErrorCodeClassifier`，包含 `classify(error_code: str) -> ErrorCategory` 和 `get_retry_policy(category: ErrorCategory) -> RetryPolicy` 两个静态方法
- [ ] 定义 `ErrorCategory` 枚举（SYSTEM/REQUEST/BUSINESS/UNKNOWN）和 `RetryPolicy` 数据类（max_retries, backoff_delays, trigger_risk_check）
- [ ] 在 `src/layer1_ingestion/okx_adapter.py` 的 `_rate_limited_call` 方法中集成 `OKXErrorCodeClassifier`：5xxxx → 指数退避重试3次；3xxxx → 记录ERROR日志不重试；1xxxx → 发布 `system:alert` 触发风控检查
- [ ] 编写测试 `tests/test_okx_error_classifier.py`：覆盖5xxxx重试、3xxxx不重试、1xxxx触发风控、未知错误码降级

**涉及文件**：`src/layer1_ingestion/okx_error_classifier.py`（新建）、`src/layer1_ingestion/okx_adapter.py`（修改）、`tests/test_okx_error_classifier.py`（新建）

**验收标准**：OKX返回51001时自动重试3次（1s/2s/4s退避）；返回3xxxx时仅记录日志；返回1xxxx时发布 `system:alert`

**依赖**：无

### 0.2 OKXAdapter 与 OKXWebSocketConnector 桥接集成

- [ ] 在 `OKXAdapter.__init__` 中新增 `ws_connector: Optional[OKXWebSocketConnector]` 参数，持有WS连接器实例
- [ ] 将 `OKXAdapter` 的6个 subscribe stub 方法（subscribe_account / subscribe_orders / subscribe_positions / subscribe_trades / subscribe_books5 / subscribe_opt_summary）委托给 `OKXWebSocketConnector` 对应方法
- [ ] 在 `OKXWebSocketConnector` 中新增 `WSRateLimiter`（4 commands/second），在 `_send_json` 前调用 acquire
- [ ] 统一 sandbox 配置：`OKXAdapter` 构造时将 sandbox 参数传递给 `OKXWebSocketConnector`
- [ ] 编写测试 `tests/test_okx_adapter_ws_bridge.py`：验证subscribe方法委托调用、WS限流4cmd/s、sandbox统一传递

**涉及文件**：`src/layer1_ingestion/okx_adapter.py`（修改）、`src/layer1_ingestion/okx_ws_connector.py`（修改）、`tests/test_okx_adapter_ws_bridge.py`（新建）

**验收标准**：调用 `OKXAdapter.subscribe_orders()` 时实际调用 `OKXWebSocketConnector.subscribe_orders()`；WS发送命令不超过4次/秒；sandbox=True 时 REST 和 WS 均指向 Demo Trading 端点

**依赖**：无

### 0.3 实现启动自检器 StartupSelfTest

- [ ] 在 `src/infrastructure/startup_self_test.py` 中实现 `StartupSelfTest` 类，接收 redis_bus / secret_store / okx_adapter / ws_connector / health_check 参数
- [ ] 实现 `run_all_checks()` 按序执行5步自检：Redis连通性 → API Key解密验证 → OKX REST连通性（get_account_config） → OKX WS连通性（connect + login） → 各层初始化状态
- [ ] 每步返回 `CheckStepResult`（step_name, passed, error_message, duration_ms），汇总为 `StartupCheckResult`
- [ ] Redis不可用时标记 degraded 并降级到 `_InMemoryFallback`；API Key缺失时拒绝实盘模式；REST/WS不可用时进入降级模式
- [ ] 编写测试 `tests/test_startup_self_test.py`：覆盖5步全通过、Redis降级、API Key缺失拒绝、REST超时降级

**涉及文件**：`src/infrastructure/startup_self_test.py`（新建）、`tests/test_startup_self_test.py`（新建）

**验收标准**：启动时任一自检步骤失败，系统输出明确错误信息并拒绝进入运行状态；Redis不可用时标记 degraded 继续运行

**依赖**：0.2（WS连通性检查依赖OKXAdapter与WS桥接）

### 0.4 API Gateway 集成 EncryptedFileStore 加密存储

- [ ] 在 `src/infrastructure/api_gateway.py` 的 `PUT /api/v1/config` 端点中，当请求包含 `exchange_api_keys` 字段时，调用 `EncryptedFileStore.set_exchange_credentials("okx", api_key, secret, passphrase)` 加密存储
- [ ] 新增 `POST /api/v1/start` 端点，通过 Redis 发布 `system:start` 信号触发 Orchestrator 启动
- [ ] 修复 API Gateway 纪律违规：移除对 `BlackScholesPricer` 的直接导入，`/api/v1/greeks` 和 `/api/v1/option-chain` 端点改为从 Redis 读取数据
- [ ] 编写测试 `tests/test_api_gateway_secrets.py`：验证API Key加密存储、start端点Redis发布、greeks端点从Redis读取

**涉及文件**：`src/infrastructure/api_gateway.py`（修改）、`tests/test_api_gateway_secrets.py`（新建）

**验收标准**：通过API输入的API Key被加密存储到 `secrets/secrets.enc`；greeks端点不再直接导入L3代码；POST /api/v1/start 发布 Redis 消息

**依赖**：无

---

## Group 1：L4执行引擎生产化（保证金预检 + MMP守卫 + 订单生命周期）

> 本组任务在 Group 0 完成后开始，任务之间可并行执行。

### 1.1 实现保证金预检器 MarginPreChecker

- [ ] 在 `src/layer4_execution/margin_pre_checker.py` 中实现 `MarginPreChecker`，接收 `exchange_api: IOKXExchangeAPI` 和 `max_margin_ratio: float = 0.15`
- [ ] 实现 `check_before_order(estimated_margin_impact: float) -> MarginCheckResult`：调用 `get_account_balance` 获取当前保证金率，计算 `estimated_post_ratio = (used_margin + impact) / total_equity`，超限时返回 `passed=False`
- [ ] 缓存最近一次 `get_account_balance` 结果（TTL=30s），避免频繁API调用
- [ ] 定义 `MarginCheckResult` 数据类（passed, current_margin_ratio, max_margin_ratio, estimated_post_ratio）
- [ ] 编写测试 `tests/test_margin_pre_checker.py`：覆盖通过/拒绝/缓存TTL/保证金率边界15%

**涉及文件**：`src/layer4_execution/margin_pre_checker.py`（新建）、`tests/test_margin_pre_checker.py`（新建）

**验收标准**：保证金率14%时下单将使保证金率升至16% → 订单被拒绝，返回"保证金超限"；30s内重复检查使用缓存

**依赖**：0.1（OKXAdapter错误码处理保证get_account_balance可靠）

### 1.2 实现 MMP 状态守卫 MMPStatusGuard

- [ ] 在 `src/layer4_execution/mmp_status_guard.py` 中实现 `MMPStatusGuard`，接收 `exchange_api: IOKXExchangeAPI`
- [ ] 实现 `is_frozen(underlying) -> bool`：调用 `get_mmp_config` 检查 frozenInterval
- [ ] 实现 `ensure_unfrozen_or_reset(underlying) -> MMPGuardResult`：若冻结则自动调用 `reset_mmp`，重置成功记录审计日志，重置失败返回 `reset_failed=True`
- [ ] 定义 `MMPGuardResult` 数据类（frozen, reset_attempted, reset_succeeded）
- [ ] 编写测试 `tests/test_mmp_status_guard.py`：覆盖未冻结通过/冻结自动重置/重置失败拒绝

**涉及文件**：`src/layer4_execution/mmp_status_guard.py`（新建）、`tests/test_mmp_status_guard.py`（新建）

**验收标准**：MMP冻结时自动调用 `reset_mmp` 并记录审计日志；重置失败时拒绝所有新订单；MMP冻结状态下所有新订单提交被拦截

**依赖**：0.1（OKXAdapter错误码处理保证MMP API调用可靠）

### 1.3 实现订单状态同步器 OrderStatusSynchronizer

- [ ] 在 `src/layer4_execution/order_status_synchronizer.py` 中实现 `OrderStatusSynchronizer`，接收 ws_connector / position_tracker / redis_bus 参数
- [ ] 实现 `start()`：通过 `OKXWebSocketConnector.subscribe_orders()` 订阅WS orders频道，注册 `_on_order_update` 回调
- [ ] 实现 `_on_order_update(data)`：收到 filled 事件 → `PositionTracker.on_fill` → 发布 `execution:fill_sync` 到 Redis；收到 canceled 事件 → `_OrderCache.mark_dispatched` → 发布 `execution:cancel`；收到 rejected 事件 → 记录审计日志 → 发布 `system:alert`
- [ ] 实现 `stop()`：取消订阅，停止同步
- [ ] 编写测试 `tests/test_order_status_synchronizer.py`：覆盖filled同步/canceled标记/rejected告警/start-stop生命周期

**涉及文件**：`src/layer4_execution/order_status_synchronizer.py`（新建）、`tests/test_order_status_synchronizer.py`（新建）

**验收标准**：OKX成交一笔订单 → WS推送order_fill事件 → 本地PositionTracker状态更新为filled → Redis发布 `execution:fill_sync`

**依赖**：0.2（OKXAdapter与WS桥接，subscribe_orders可用）

### 1.4 ExecutionEngineV2 集成三重预检

- [ ] 在 `ExecutionEngineV2.__init__` 中新增 `margin_checker: MarginPreChecker` 和 `mmp_guard: MMPStatusGuard` 参数
- [ ] 修改 `execute_order` 入口：按序执行 MarginPreChecker.check_before_order → MMPStatusGuard.ensure_unfrozen_or_reset → OBI判断执行模式
- [ ] 保证金超限时拒绝订单，返回 `OrderResult(status=rejected)`；MMP冻结且重置失败时拒绝订单
- [ ] 在 `execute_order` 中埋点 `avv_order_latency_seconds` histogram（从意图接收到OKX响应的耗时）
- [ ] 编写测试 `tests/test_execution_engine_prechecks.py`：覆盖保证金拒绝/MMP拒绝/正常通过三重预检

**涉及文件**：`src/layer4_execution/execution_engine.py`（修改）、`tests/test_execution_engine_prechecks.py`（新建）

**验收标准**：保证金率超15%时订单被拒绝；MMP冻结且重置失败时订单被拒绝；三重预检全部通过时正常执行

**依赖**：1.1（MarginPreChecker）、1.2（MMPStatusGuard）

### 1.5 实现 Roll 执行器

- [ ] 在 `src/layer4_execution/roll_executor.py` 中实现 `RollExecutor`，接收 exchange_api / order_cache / redis_bus 参数
- [ ] 实现 `execute_roll(action: dict) -> RollResult`：先调用 `_close_near_month` 平仓近月，再调用 `_open_far_month` 开仓远月
- [ ] 平仓成功但开仓失败时，写入 `_OrderCache` 安排重试（`retry_count++`），发布 `system:alert`
- [ ] 定义 `RollResult` 数据类（action, close_result, open_result, success, retry_scheduled）
- [ ] 编写测试 `tests/test_roll_executor.py`：覆盖完整Roll成功/平仓成功开仓失败/平仓失败

**涉及文件**：`src/layer4_execution/roll_executor.py`（新建）、`tests/test_roll_executor.py`（新建）

**验收标准**：ThetaGammaCut输出force_roll action → RollExecutor自动执行平近月+开远月；部分失败时写入_OrderCache重试

**依赖**：1.4（ExecutionEngineV2预检集成，Roll操作也需保证金/MMP检查）

---

## Group 2：端到端集成（Orchestrator与L4集成 + Doom Hedge完整执行）

> 本组任务在 Group 1 完成后开始，任务之间可并行执行。

### 2.1 替换 L4 守护进程空壳

- [ ] 重写 `_l4_daemon_entry(settings)` 函数：在子进程中创建独立 Redis 连接 → 创建 OKXAdapter → 创建 ExecutionEngineV2（注入 MarginPreChecker / MMPStatusGuard）→ 订阅 `strategy:intent`
- [ ] 收到 `strategy:intent` 后调用 `ExecutionEngineV2.execute_order`，执行结果发布到 `execution:status`
- [ ] 启动 ThetaGammaCutDaemon 守护循环（每 `check_interval_seconds` 检查一次持仓），检查结果委托给 `RollExecutor.execute_roll`
- [ ] 启动 OrderStatusSynchronizer，订阅WS orders频道同步订单状态
- [ ] 编写测试 `tests/test_l4_daemon.py`：验证L4进程启动、strategy:intent订阅、ThetaGammaCut守护循环

**涉及文件**：`src/main.py`（修改 `_l4_daemon_entry`）、`tests/test_l4_daemon.py`（新建）

**验收标准**：Orchestrator启动L4 → ExecutionEngineV2被正确初始化并开始监听Redis交易意图；L3发布 `strategy:intent` → L4收到意图并执行下单

**依赖**：1.4（ExecutionEngineV2预检集成）、1.3（OrderStatusSynchronizer）、1.5（RollExecutor）

### 2.2 Doom Hedge 与 Orchestrator regime 联动

- [ ] 在 L4 守护进程中从 Redis 订阅 `hmm:regime`，将 regime 参数传入 `DoomHedge.should_activate` 检查
- [ ] 当 `regime=panic` 且 `|net_delta| > max_portfolio_delta * 0.8` 时，立即触发 DoomHedgeManager 执行 Put 购买（不受利润分配周期限制）
- [ ] DoomHedgeManager 利润分配流程：`process_profit_allocation(profit_premium)` → 计算分配比例 `random(5%, 10%)` → `transfer_between_accounts` 转入hedge子账户
- [ ] Doom Put 选品：调用 `get_option_chain("BTC-USD")`，筛选 `option_type=put, |delta|<=0.02, DTE>=180, ask>0, volume>=1`，按 `|delta|` 升序取第一个
- [ ] Doom Put 购买：`submit_limit_order(side=BUY, price=ask)`，成交后更新 `held_puts` 和 `pending_cash`
- [ ] 连续失败告警：`consecutive_purchase_failures >= failure_alert_days(7)` 时发布 CRITICAL 告警
- [ ] 编写测试 `tests/test_doom_hedge_integration.py`：覆盖利润分配/Put选品/Put购买/should_activate触发/连续失败告警

**涉及文件**：`src/layer4_execution/doom_hedge.py`（修改）、`src/main.py`（修改L4守护进程）、`tests/test_doom_hedge_integration.py`（新建）

**验收标准**：regime=panic + |net_delta|>0.24 → Doom Hedge激活立即购买Put；做市利润100 USDT → 5-10 USDT转入hedge子账户；连续7天失败 → CRITICAL告警

**依赖**：2.1（L4守护进程实现）

### 2.3 Orchestrator 订阅增强（Kill Switch + 配置热加载 + 启动自检）

- [ ] 在 `AVV2Orchestrator` 中新增 `_system_subscriber` 协程，订阅 `system:kill_switch` / `system:reload` / `system:config_updated` 三个 Redis 频道
- [ ] `system:kill_switch` → 调用 `_shutdown()`：取消所有挂单、停止所有策略循环、系统进入安全模式
- [ ] `system:reload` → 调用 `ParamHotLoader.force_reload()` → `ParameterMoat.enforce()` → `RLOptimizer.set_current_params()`
- [ ] `system:config_updated` → 更新 `_live_settings` 内存配置（不影响正在执行的订单）
- [ ] 在 `run()` 的 `_init_infrastructure()` 后调用 `StartupSelfTest.run_all_checks()`，自检失败则拒绝进入运行状态
- [ ] 编写测试 `tests/test_orchestrator_subscriptions.py`：覆盖Kill Switch停止/配置热加载/启动自检集成

**涉及文件**：`src/main.py`（修改 `AVV2Orchestrator`）、`tests/test_orchestrator_subscriptions.py`（新建）

**验收标准**：触发Kill Switch → 所有挂单被取消、策略循环停止、系统进入安全模式；RL参数热加载5秒内生效；启动自检失败拒绝运行

**依赖**：0.3（StartupSelfTest）、2.1（L4守护进程，Kill Switch需取消L4挂单）

### 2.4 _OrderCache 崩溃恢复与审计日志集成

- [ ] 在 `_OrderCache` 中新增 `recover_pending()` 方法：系统启动时查询 `dispatched=0 AND retry_count < max_retries` 的记录，自动重试派发
- [ ] 在 `AVV2Orchestrator.run()` 的L4初始化阶段调用 `_OrderCache.recover_pending()`
- [ ] 在 ExecutionEngineV2 的关键操作点（下单、撤单、MMP重置、Roll操作）写入审计日志，调用 `AuditLogger.log()`
- [ ] 审计日志必须包含：timestamp、operation_type、parameters、result、operator
- [ ] 编写测试 `tests/test_order_cache_recovery.py`：覆盖崩溃后恢复/重试次数耗尽/审计日志完整性

**涉及文件**：`src/layer4_execution/execution_engine.py`（修改）、`src/main.py`（修改）、`tests/test_order_cache_recovery.py`（新建）

**验收标准**：系统崩溃重启后自动恢复并重试未派发的缓存订单；关键操作均写入审计日志

**依赖**：2.1（L4守护进程启动时触发恢复）

---

## Group 3：数据持久化与配置热加载

> 本组任务在 Group 2 完成后开始，任务之间可并行执行。

### 3.1 PersistenceStore Parquet 切换 polars + 原子写入

- [ ] 将 `PersistenceStore.save_timeseries` 从 pandas 切换为 polars：使用 `pl.DataFrame.write_parquet` 写入，同日数据去重使用 `pl.concat([existing, new]).unique()`
- [ ] 多表对齐使用 `polars.join_asof`，禁止 bfill 填充缺失值，NaN 保留
- [ ] 在写入前显式检查无 bfill 操作（代码审查 + 运行时断言）
- [ ] 编写测试 `tests/test_persistence_polars.py`：覆盖polars写入/去重/join_asof对齐/bfill禁止断言

**涉及文件**：`src/infrastructure/persistence.py`（修改）、`tests/test_persistence_polars.py`（新建）

**验收标准**：Parquet文件使用polars写入；多表通过join_asof对齐；NaN保留不使用bfill；同日数据自动去重

**依赖**：无

### 3.2 审计日志原子写入 + 数据保留清理

- [ ] 将 `PersistenceStore.append_audit_log` 从 `open("a")` 追加改为 tempfile + os.replace 原子写入
- [ ] 审计日志按天轮转：`audit_{YYYYMMDD}.jsonl`
- [ ] 超过 `audit_retention_days`（默认90天）的日志自动 gzip 压缩归档
- [ ] `cleanup_expired_data` 删除超期 SQLite 记录和 Parquet 文件，按 `data_retention_days`（默认180天）清理
- [ ] 编写测试 `tests/test_persistence_atomic.py`：覆盖原子写入/日志轮转/gzip归档/过期清理

**涉及文件**：`src/infrastructure/persistence.py`（修改）、`tests/test_persistence_atomic.py`（新建）

**验收标准**：审计日志使用原子写入，崩溃时不出现半行记录；超期日志自动gzip归档；180天前数据被清理

**依赖**：无

### 3.3 SQLite schema 扩展 + 版本管理

- [ ] 新增 `doom_hedge_puts` 表：id, symbol, strike, delta, cost, purchase_time, schema_version
- [ ] 新增 `startup_checks` 表：id, timestamp, step_name, passed, error_message, duration_ms
- [ ] 所有表新增 `schema_version` 字段，新版本读取旧数据时向后兼容
- [ ] 所有 SQLite 写入操作使用 tempfile + os.replace 原子操作
- [ ] 编写测试 `tests/test_persistence_schema.py`：覆盖新表写入/读取/schema_version向后兼容

**涉及文件**：`src/infrastructure/persistence.py`（修改）、`tests/test_persistence_schema.py`（新建）

**验收标准**：doom_hedge_puts 表记录 Doom Put 持仓；startup_checks 表记录自检结果；schema_version 支持版本迁移

**依赖**：3.2（原子写入基础设施）

### 3.4 配置热加载端到端闭环

- [ ] 验证 API Gateway `POST /api/v1/config/rl` → tempfile 原子写入 `rl_params.json` → Redis publish `system:reload` 链路完整
- [ ] 验证 Orchestrator 订阅 `system:reload` → `ParamHotLoader.force_reload()` → `ParameterMoat.enforce()` → `RLOptimizer.set_current_params()` 链路完整
- [ ] 验证 `PUT /api/v1/config` → 更新 `_live_config` → Redis publish `system:config_updated` 链路完整
- [ ] 确保配置变更不影响正在执行的订单（新配置在下一轮生效）
- [ ] 编写集成测试 `tests/test_config_hot_reload_e2e.py`：覆盖RL参数热加载/系统配置热加载/执行中订单不受影响

**涉及文件**：`src/infrastructure/api_gateway.py`（验证）、`src/main.py`（验证）、`src/layer5_evolution/param_hot_loader.py`（验证）、`tests/test_config_hot_reload_e2e.py`（新建）

**验收标准**：通过API修改 `hmm_smoothing_coefficient` → `rl_params.json` 更新 + Redis发布 `system:reload` + ParamHotLoader 5秒内加载新参数；执行中订单不受影响

**依赖**：2.3（Orchestrator订阅system:reload）

---

## Group 4：监控告警与回测

> 本组任务在 Group 3 完成后开始，任务之间可并行执行。

### 4.1 实现告警去重器 AlertDeduplicator + 业务指标埋点

- [ ] 在 `src/infrastructure/alert_deduplicator.py` 中实现 `AlertDeduplicator`，接收 `dedup_window_seconds: float = 300.0`
- [ ] 实现 `should_send(alert_key: str) -> bool` 和 `record_sent(alert_key: str)`：基于 alert_key + 5min 窗口去重
- [ ] alert_key 格式：`{alert_type}:{detail}`（如 `margin:0.13`）
- [ ] 在 ExecutionEngineV2 中埋点 Prometheus 指标：`avv_order_latency_seconds`（histogram）、`avv_fill_slippage_bps`（gauge）、`avv_risk_trigger_total`（counter，按类型标签 margin/mmp/delta/vega）
- [ ] 在 OKXAdapter 中埋点：`avv_api_call_total`（counter，按端点标签）、`avv_api_error_total`（counter，按错误码标签）
- [ ] 新增指标：`avv_obi_value`（gauge）、`avv_doom_hedge_failures`（gauge）、`avv_margin_ratio`（gauge）、`avv_portfolio_delta`（gauge）
- [ ] 编写测试 `tests/test_alert_deduplicator.py` 和 `tests/test_metrics_instrumentation.py`

**涉及文件**：`src/infrastructure/alert_deduplicator.py`（新建）、`src/layer4_execution/execution_engine.py`（修改）、`src/layer1_ingestion/okx_adapter.py`（修改）、`tests/test_alert_deduplicator.py`（新建）、`tests/test_metrics_instrumentation.py`（新建）

**验收标准**：同一告警5分钟内不重复发送；`/metrics` 端点返回 Prometheus 格式的 avv_order_latency_seconds / avv_fill_slippage_bps / avv_risk_trigger_total 等指标

**依赖**：1.4（ExecutionEngineV2预检集成，埋点位置确定）

### 4.2 告警规则实现 + 健康检查增强

- [ ] 实现告警规则：保证金率>12% → WARNING；组合Delta>0.25 → WARNING；Doom Hedge连续失败>=3天 → WARNING；OKX API错误率>10% → WARNING；订单延迟>1s → WARNING；保证金率>15% → CRITICAL；Doom Hedge连续失败>=7天 → CRITICAL
- [ ] 所有告警通过 `AlertDeduplicator.should_send()` 去重后发布到 `system:alert`
- [ ] 增强 `/api/v1/health` 端点：返回各模块状态（healthy/degraded/down/critical）+ Redis连通性 + exchange_api状态（auth_failed/unavailable/healthy）+ ws_api状态（disconnected/connecting/healthy）
- [ ] 编写测试 `tests/test_alert_rules.py` 和 `tests/test_health_enhanced.py`

**涉及文件**：`src/infrastructure/api_gateway.py`（修改health端点）、`src/infrastructure/health_check.py`（修改）、`tests/test_alert_rules.py`（新建）、`tests/test_health_enhanced.py`（新建）

**验收标准**：保证金率升至13% → 发布 `system:alert` WARNING；同一告警3分钟内触发2次 → 只发送1次；health端点返回所有模块状态

**依赖**：4.1（AlertDeduplicator）

### 4.3 实现回测引擎 BacktestEngine

- [ ] 在 `src/layer5_evolution/backtest_engine.py` 中实现 `BacktestEngine`，接收 persistence / dry_run_exchange 参数
- [ ] 实现 `_load_and_align_data(start_date, end_date)`：从 Parquet 加载历史数据，使用 `polars.join_asof` 多表对齐，禁止 bfill
- [ ] 实现 `run(start_date, end_date) -> BacktestResult`：模拟完整 L1→L2→L3→L4 链路（L1读Parquet → L2 HMM逐行推理 → L3 IntentGenerator → L4 DryRunExchange模拟撮合）
- [ ] 记录每笔交易的成交价、滑点、手续费；计算收益曲线、最大回撤、Sharpe Ratio
- [ ] 验证红线：8%回撤死亡惩罚（RL惩罚值=-100）、15%保证金截断（强制平仓至安全水位）
- [ ] 使用 ExpandingWindow 交叉验证，禁止 KFold
- [ ] 定义 `BacktestResult` 数据类（equity_curve, max_drawdown, sharpe_ratio, trade_log, death_penalty_triggered, margin_cutoff_triggered）
- [ ] 编写测试 `tests/test_backtest_engine.py`：覆盖数据加载/链路模拟/红线触发/ExpandingWindow

**涉及文件**：`src/layer5_evolution/backtest_engine.py`（新建）、`tests/test_backtest_engine.py`（新建）

**验收标准**：回测30天历史数据 → 输出策略收益曲线、最大回撤、Sharpe Ratio、成交明细；回撤达8%时死亡惩罚触发；使用ExpandingWindow而非KFold

**依赖**：3.1（polars Parquet加载）、1.4（ExecutionEngineV2完整预检链路）

---

## Group 5：E2E测试与CI

> 本组任务在 Group 4 完成后开始，任务之间可并行执行。

### 5.1 实现 MockOKXAdapter

- [ ] 在 `tests/mocks/mock_okx_adapter.py` 中实现 `MockOKXAdapter`，实现 `IOKXExchangeAPI` 接口
- [ ] 所有 REST 方法返回预设数据（OptionChainData / OrderBookData / OrderResult / AccountBalance / PositionData 等）
- [ ] WS 方法使用 `asyncio.Queue` 模拟推送（orders / account / positions 频道）
- [ ] 支持配置预设响应（如设置特定错误码、延迟、部分成交等场景）
- [ ] 不发送真实请求到 OKX
- [ ] 编写测试验证 Mock 数据格式与 OKX 真实响应一致

**涉及文件**：`tests/mocks/mock_okx_adapter.py`（新建）、`tests/mocks/__init__.py`（新建）

**验收标准**：MockOKXAdapter 实现完整 IOKXExchangeAPI 接口；E2E测试运行时无真实OKX API请求；Mock返回数据格式与OKX响应一致

**依赖**：无

### 5.2 E2E测试场景覆盖

- [ ] 场景1：正常下单流程 — `strategy:intent` → OBI判断 → PeggedSOR → 成交 → PositionTracker更新
- [ ] 场景2：Sniper模式触发 — OBI<-0.8 → 市价单 → 成交
- [ ] 场景3：保证金超限拒绝 — margin_ratio>15% → 订单被拒绝
- [ ] 场景4：MMP冻结 → 自动重置 → 继续下单
- [ ] 场景5：Kill Switch → 所有挂单取消 → 系统安全模式
- [ ] 场景6：Doom Hedge利润分配 → 转账 → Put购买
- [ ] 场景7：ThetaGammaCut触发 → Roll操作
- [ ] 场景8：配置热加载 → 参数更新 → 下一轮生效
- [ ] 场景9：WS断线 → 重连 → 状态同步
- [ ] 场景10：Redis不可用 → 内存降级 → 恢复后自动重连
- [ ] 每个场景验证：各层输出正确、Redis消息传递正常、SQLite记录完整

**涉及文件**：`tests/e2e/test_e2e_scenarios.py`（新建）、`tests/e2e/__init__.py`（新建）

**验收标准**：10个E2E场景全部通过；无真实OKX生产环境请求；各场景验证Redis消息和SQLite记录完整性

**依赖**：5.1（MockOKXAdapter）、2.3（Orchestrator完整订阅链路）

### 5.3 Demo Trading 集成测试脚本

- [ ] 在 `scripts/test_demo_trading.py` 中创建 Demo Trading 集成测试脚本
- [ ] 脚本流程：读取 Demo Trading API Key → 构造 OKXAdapter(sandbox=True) → 验证REST签名（get_account_config）→ 验证WS认证（connect + login）→ 提交限价买单 → 验证订单状态 → 取消订单 → 清理
- [ ] 脚本必须检查 `sandbox_mode=True`，禁止向生产环境发送请求
- [ ] 添加 CI 配置：Demo Trading 测试标记为 `@pytest.mark.demo_trading`，默认跳过（需手动配置API Key）
- [ ] 编写文档说明如何配置 Demo Trading API Key 并运行测试

**涉及文件**：`scripts/test_demo_trading.py`（新建）、`tests/integration/test_demo_trading.py`（新建）

**验收标准**：配置Demo Trading API Key后运行集成测试 → 真实请求发送至OKX Demo环境 → 订单创建成功 → 测试后清理Demo环境订单

**依赖**：0.2（OKXAdapter与WS桥接）、0.3（StartupSelfTest）

### 5.4 回归测试 + CI 流水线配置

- [ ] 运行全量存量测试（499个），确保所有新增代码不破坏存量功能
- [ ] 修复因接口变更（如 OKXAdapter 构造函数新增 ws_connector 参数）导致的存量测试失败
- [ ] 新增测试的 `conftest.py` 公共 fixture：`mock_exchange` / `mock_redis_bus` / `mock_persistence` / `sample_orderbook` / `sample_option_chain`
- [ ] 配置 CI 流水线：lint（ruff）→ type check（mypy）→ unit tests → e2e tests → demo trading（手动触发）
- [ ] 确保测试覆盖率不低于存量基线

**涉及文件**：`tests/conftest.py`（修改）、`pyproject.toml` 或 CI 配置文件（修改/新建）

**验收标准**：全量499+测试通过；新增conftest fixture可复用；CI流水线配置完整

**依赖**：5.2（E2E测试）、5.3（Demo Trading测试）

---

## 任务依赖关系总览

```
Group 0（基础设施）
  0.1 OKX错误码分类 ─────────────────────┐
  0.2 OKXAdapter-WS桥接 ────────┬────────┤
  0.3 启动自检 ← 0.2           │        │
  0.4 API Gateway加密存储       │        │
                                │        │
Group 1（L4生产化）             │        │
  1.1 MarginPreChecker ← 0.1 ──┤        │
  1.2 MMPStatusGuard ← 0.1 ────┤        │
  1.3 OrderStatusSync ← 0.2 ───┘        │
  1.4 EngineV2三重预检 ← 1.1, 1.2       │
  1.5 RollExecutor ← 1.4                │
                                         │
Group 2（端到端集成）                    │
  2.1 L4守护进程 ← 1.3, 1.4, 1.5       │
  2.2 DoomHedge联动 ← 2.1              │
  2.3 Orchestrator订阅 ← 0.3, 2.1      │
  2.4 OrderCache恢复 ← 2.1             │
                                         │
Group 3（持久化与配置）                  │
  3.1 Parquet→polars                    │
  3.2 审计日志原子写入                   │
  3.3 SQLite schema ← 3.2              │
  3.4 配置热加载闭环 ← 2.3             │
                                         │
Group 4（监控与回测）                    │
  4.1 告警去重+指标埋点 ← 1.4           │
  4.2 告警规则+健康检查 ← 4.1          │
  4.3 BacktestEngine ← 3.1, 1.4        │
                                         │
Group 5（E2E测试与CI）                   │
  5.1 MockOKXAdapter                    │
  5.2 E2E场景覆盖 ← 5.1, 2.3          │
  5.3 Demo Trading ← 0.2, 0.3          │
  5.4 回归+CI ← 5.2, 5.3              │
```