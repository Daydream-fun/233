# Real World Hardening — 实盘级硬化补丁 编码任务

> **依赖文档**：`spec.md`（需求规格）、`design.md`（技术设计）
> **TDD 纪律**：所有核心逻辑必须在实现前编写测试用例，测试覆盖率 ≥ 90%
> **命名规范**：变量 snake_case、类 PascalCase、指标大写下划线

---

## 1. 数据模型与基础设施（无外部依赖，可立即开始）

### 1.1 新增枚举类型

- [ ] 在 `src/models/enums.py` 中新增 `WaterlineLevel(str, Enum)` 枚举
  - 值：`NORMAL = "NORMAL"`、`WARNING = "WARNING"`、`CRITICAL = "CRITICAL"`
  - 验收条件：枚举可实例化且值正确，`WaterlineLevel("NORMAL")` 不抛异常
  - 涉及文件：`src/models/enums.py`

- [ ] 在 `src/models/enums.py` 中新增 `CircuitBreakerState(str, Enum)` 枚举
  - 值：`CLOSED = "CLOSED"`（熔断关闭）、`OPEN = "OPEN"`（熔断激活）
  - 验收条件：枚举可实例化且值正确
  - 涉及文件：`src/models/enums.py`

### 1.2 新增数据模型

- [ ] 在 `src/models/risk_control.py` 中新增 `MarginWaterlineSignal` 数据类
  - 字段：`timestamp: float`、`maintenance_margin: float`、`margin_balance: float`、`margin_utilization_ratio: float`、`waterline_level: WaterlineLevel`、`data_staleness: bool = False`、`pm_explosion_detected: bool = False`、`disconnect_seconds: float = 0.0`
  - 使用 `@dataclass(frozen=True)` 定义
  - 验收条件：实例化后字段不可修改，`frozen=True` 生效
  - 涉及文件：`src/models/risk_control.py`

- [ ] 在 `src/models/risk_control.py` 中新增 `LatencyPercentiles` 数据类
  - 字段：`timestamp: float`、`p50_ms: float`、`p95_ms: float`、`p99_ms: float`、`sample_count: int`、`window_seconds: int = 60`
  - 验收条件：实例化后字段不可修改
  - 涉及文件：`src/models/risk_control.py`

- [ ] 在 `src/models/risk_control.py` 中新增 `CircuitBreakerAlert` 数据类
  - 字段：`state: CircuitBreakerState`、`trigger_time: Optional[float] = None`、`recover_time: Optional[float] = None`、`trigger_latency_p95: float = 0.0`、`duration_seconds: float = 0.0`
  - 验收条件：实例化后字段不可修改
  - 涉及文件：`src/models/risk_control.py`

- [ ] 在 `src/models/risk_control.py` 中新增 `SlippageRecord` 数据类
  - 字段：`timestamp: float`、`symbol: str`、`side: str`、`intended_price: float`、`actual_fill_price: float`、`slippage_deviation: float`、`iv_quantile_bucket: str`、`is_pegged_order: bool`、`is_anomaly: bool = False`
  - 验收条件：实例化后字段不可修改
  - 涉及文件：`src/models/risk_control.py`

- [ ] 在 `src/models/risk_control.py` 中新增 `IVQuantileSlippageStats` 数据类
  - 字段：`bucket: str`、`count: int`、`mean_deviation: float`、`median_deviation: float`、`max_deviation: float`、`is_high_risk: bool = False`
  - 验收条件：实例化后字段不可修改
  - 涉及文件：`src/models/risk_control.py`

- [ ] 在 `src/models/risk_control.py` 中新增 `SlippageReport` 数据类
  - 字段：`report_date: str`、`total_orders: int`、`total_fills: int`、`avg_slippage_deviation: float`、`iv_quantile_stats: Tuple[IVQuantileSlippageStats, ...]`、`pegged_decay_miss_rate: float`、`pegged_miss_count: int`、`pegged_total_count: int`、`anomaly_count: int = 0`、`decay_suggestion: Optional[DecaySuggestion] = None`
  - 验收条件：实例化后字段不可修改
  - 涉及文件：`src/models/risk_control.py`

- [ ] 在 `src/models/risk_control.py` 中新增 `DecaySuggestion` 数据类
  - 字段：`current_factor: float`、`suggested_factor: float`、`adjustment_ratio: float`、`pegged_decay_miss_rate: float`、`test_duration_days: int`、`requires_manual_approval: bool = True`
  - 验收条件：实例化后字段不可修改
  - 涉及文件：`src/models/risk_control.py`

### 1.3 新增适配器接口（Protocol）

- [ ] 在 `src/layer4_execution/exchange_margin_adapter.py` 中新增 `IExchangeMarginAdapter` Protocol
  - 方法：`async subscribe_margin_channel() -> None`、`async get_maintenance_margin() -> float`、`async get_margin_balance() -> float`、`get_last_update_timestamp() -> float`、`is_connected() -> bool`
  - 使用 `@runtime_checkable` 装饰
  - 验收条件：`isinstance(mock_impl, IExchangeMarginAdapter)` 返回 `True`
  - 涉及文件：`src/layer4_execution/exchange_margin_adapter.py`（新增）

- [ ] 在 `src/layer4_execution/testnet_exchange_api.py` 中新增 `ITestnetExchangeAPI` Protocol
  - 方法：`async submit_order(symbol, side, quantity, price) -> str`、`async get_fill_report(order_id) -> Optional[float]`、`get_testnet_url() -> str`
  - 使用 `@runtime_checkable` 装饰
  - 验收条件：`isinstance(mock_impl, ITestnetExchangeAPI)` 返回 `True`
  - 涉及文件：`src/layer4_execution/testnet_exchange_api.py`（新增）

### 1.4 扩展配置模型

- [ ] 在 `src/infrastructure/config_loader.py` 中新增 `MarginHealthSettings(BaseModel)` 配置类
  - 字段：`waterline_normal_threshold: float = 0.60`、`waterline_warning_threshold: float = 0.80`、`disconnect_warning_seconds: float = 30.0`、`pm_explosion_ratio: float = 3.0`、`margin_update_timeout_seconds: float = 5.0`
  - 验收条件：`MarginHealthSettings()` 默认值正确
  - 涉及文件：`src/infrastructure/config_loader.py`

- [ ] 在 `src/infrastructure/config_loader.py` 中新增 `LatencyTelemetrySettings(BaseModel)` 配置类
  - 字段：`window_seconds: int = 60`、`circuit_breaker_trigger_ms: float = 200.0`、`circuit_breaker_recover_ms: float = 150.0`、`min_samples_for_trigger: int = 10`、`persistence_retention_days: int = 90`
  - 验收条件：`LatencyTelemetrySettings()` 默认值正确
  - 涉及文件：`src/infrastructure/config_loader.py`

- [ ] 在 `src/infrastructure/config_loader.py` 中新增 `PaperTradingSettings(BaseModel)` 配置类
  - 字段：`min_test_days: int = 14`、`miss_rate_threshold: float = 0.20`、`decay_adjustment_min_ratio: float = 1.10`、`decay_adjustment_max_ratio: float = 1.20`、`decay_safety_cap_ratio: float = 1.50`、`anomaly_slippage_threshold: float = 0.10`、`extreme_iv_slippage_threshold: float = 0.02`、`testnet_reconnect_interval_seconds: int = 300`、`testnet_max_reconnect_hours: int = 1`
  - 验收条件：`PaperTradingSettings()` 默认值正确
  - 涉及文件：`src/infrastructure/config_loader.py`

- [ ] 在 `Settings` 类中新增 `margin_health`、`latency_telemetry`、`paper_trading` 字段
  - `margin_health: MarginHealthSettings = Field(default_factory=MarginHealthSettings)`
  - `latency_telemetry: LatencyTelemetrySettings = Field(default_factory=LatencyTelemetrySettings)`
  - `paper_trading: PaperTradingSettings = Field(default_factory=PaperTradingSettings)`
  - 验收条件：`Settings().margin_health.waterline_normal_threshold == 0.60`
  - 涉及文件：`src/infrastructure/config_loader.py`

- [ ] 在 `config/settings.yaml` 中新增对应配置段
  - 新增 `margin_health`、`latency_telemetry`、`paper_trading` 三个顶层 key，使用默认值
  - 验收条件：`load_settings()` 可正常解析新配置段
  - 涉及文件：`config/settings.yaml`

### 1.5 数据模型单元测试

- [ ] 编写 `tests/test_real_world_hardening/test_models.py`：枚举与数据模型测试
  - 测试 `WaterlineLevel` 枚举值正确性
  - 测试 `CircuitBreakerState` 枚举值正确性
  - 测试 `MarginWaterlineSignal` frozen 特性及字段默认值
  - 测试 `LatencyPercentiles` frozen 特性及字段默认值
  - 测试 `CircuitBreakerAlert` frozen 特性及字段默认值
  - 测试 `SlippageRecord` frozen 特性及字段默认值
  - 测试 `IVQuantileSlippageStats` frozen 特性及字段默认值
  - 测试 `SlippageReport` frozen 特性及字段默认值
  - 测试 `DecaySuggestion` frozen 特性及字段默认值
  - 验收条件：所有测试通过
  - 涉及文件：`tests/test_real_world_hardening/test_models.py`（新增）

- [ ] 编写 `tests/test_real_world_hardening/test_config.py`：配置模型测试
  - 测试 `MarginHealthSettings` 默认值
  - 测试 `LatencyTelemetrySettings` 默认值
  - 测试 `PaperTradingSettings` 默认值
  - 测试 `Settings` 新增字段向后兼容
  - 验收条件：所有测试通过
  - 涉及文件：`tests/test_real_world_hardening/test_config.py`（新增）

---

## 2. MarginHealthMonitor — 保证金健康度监控（L4 层）

> **依赖**：第 1 组任务完成

### 2.1 Deribit 保证金适配器

- [ ] 先编写测试 `tests/test_real_world_hardening/test_deribit_margin_adapter.py`
  - 测试 `subscribe_margin_channel()` 成功订阅
  - 测试 `get_maintenance_margin()` 返回正确值
  - 测试 `get_margin_balance()` 返回正确值
  - 测试 `is_connected()` 状态正确
  - 测试 WebSocket 断连后 `is_connected()` 返回 `False`
  - 验收条件：所有测试通过（此时应失败，因为实现尚未编写）
  - 涉及文件：`tests/test_real_world_hardening/test_deribit_margin_adapter.py`（新增）

- [ ] 实现 `src/layer4_execution/deribit_margin_adapter.py`
  - 实现 `IExchangeMarginAdapter` Protocol
  - 通过 WSS 连接 Deribit 私有频道（`/private`），订阅 `user.portfolio.{currency}`
  - 解析推送数据中的 `maintenance_margin` 和 `margin_balance` 字段
  - 维护最近一次更新时间戳 `_last_update_timestamp`
  - 实现 `is_connected()` 基于 WebSocket 连接状态
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer4_execution/deribit_margin_adapter.py`（新增）

### 2.2 OKX 保证金适配器

- [ ] 先编写测试 `tests/test_real_world_hardening/test_okx_margin_adapter.py`
  - 测试 `subscribe_margin_channel()` 成功订阅
  - 测试 `get_maintenance_margin()` 返回正确值
  - 测试 `get_margin_balance()` 返回正确值
  - 测试 `is_connected()` 状态正确
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_real_world_hardening/test_okx_margin_adapter.py`（新增）

- [ ] 实现 `src/layer4_execution/okx_margin_adapter.py`
  - 实现 `IExchangeMarginAdapter` Protocol
  - 通过 WSS 连接 OKX 私有频道（`/users/account`），订阅账户推送
  - 解析推送数据中的 `maintMarginReq` 和 `totalEq` 字段，映射为 `maintenance_margin` 和 `margin_balance`
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer4_execution/okx_margin_adapter.py`（新增）

### 2.3 MarginHealthMonitor 核心逻辑

- [ ] 先编写测试 `tests/test_real_world_hardening/test_margin_health_monitor.py`
  - 测试 `on_margin_update()` 正常更新内部缓存
  - 测试 `check_waterline()` 返回 NORMAL（`margin_utilization_ratio < 0.60`）
  - 测试 `check_waterline()` 返回 WARNING（`0.60 ≤ ratio < 0.80`）
  - 测试 `check_waterline()` 返回 CRITICAL（`ratio ≥ 0.80`）
  - 测试 PM 爆炸检测（`maintenance_margin` 1 秒内增长 > 300% → CRITICAL）
  - 测试零值保护（`margin_balance ≤ 0` → CRITICAL + ERROR 告警）
  - 测试断线降级（WebSocket 断连 > 30 秒 → WARNING + `data_staleness=True`）
  - 测试断线 15 秒内使用最近有效值
  - 测试 `margin_balance` 持续下降趋势检测（连续 5 分钟递减 → 提前升级水位线）
  - 测试结构化遥测日志输出（JSON 格式，包含所有必需字段）
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_real_world_hardening/test_margin_health_monitor.py`（新增）

- [ ] 实现 `src/layer4_execution/margin_health_monitor.py`
  - 类 `MarginHealthMonitor`：
    - 构造函数接收 `IExchangeMarginAdapter` 和 `MarginHealthSettings`
    - `on_margin_update(maintenance_margin, margin_balance)` 更新内部缓存
    - `check_waterline() -> MarginWaterlineSignal` 核心判定逻辑
    - `_compute_utilization_ratio() -> float` 资金使用率计算
    - `_determine_waterline(ratio) -> WaterlineLevel` 三级阈值判定
    - `_check_pm_explosion(current, previous) -> bool` PM 爆炸检测
    - `_check_data_staleness() -> bool` 断线降级检查
  - 所有异常场景降级为 WARNING 或 CRITICAL，不抛异常
  - 结构化遥测日志使用 structlog 输出 JSON
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer4_execution/margin_health_monitor.py`（新增）

### 2.4 与 ExecutionEngine 集成

- [ ] 先编写测试 `tests/test_real_world_hardening/test_execution_engine_margin.py`
  - 测试水位线 CRITICAL 时 `execute_order()` 返回 `OrderResult(status="rejected")`
  - 测试水位线 WARNING 时新开仓被拒绝
  - 测试水位线 WARNING 时平仓/对冲操作正常执行
  - 测试水位线 NORMAL 时正常策略执行
  - 测试水位线优先级高于 RL 死亡惩罚
  - 测试保证金健康度检查不可绕过（无跳过路径）
  - 测试 L4 现有风控逻辑（50% 盈利平仓、21 DTE 强制轮换等）不受影响
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_real_world_hardening/test_execution_engine_margin.py`（新增）

- [ ] 修改 `src/layer4_execution/execution_engine.py`
  - 构造函数新增 `margin_monitor: Optional[MarginHealthMonitor]` 参数
  - `execute_order()` 方法中，在获取订单簿之前插入 `self._margin_monitor.check_waterline()` 调用
  - CRITICAL 时触发强制市价平仓（优先平仓最大保证金持仓），返回 `OrderResult(status="rejected")`
  - WARNING 且操作为新开仓时拒绝执行
  - WARNING 且操作为平仓/对冲时放行
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer4_execution/execution_engine.py`

- [ ] 实现强制平仓执行失败重试逻辑
  - 以 5 秒间隔重试平仓，最多重试 12 次（1 分钟内）
  - 若仍失败，触发紧急运维告警
  - 验收条件：重试逻辑正确，12 次后触发告警
  - 涉及文件：`src/layer4_execution/execution_engine.py`

---

## 3. LatencyTelemetry + LatencyCircuitBreaker — 延迟遥测与熔断（L1→L4 层）

> **依赖**：第 1 组任务完成

### 3.1 LatencyTelemetry 核心逻辑

- [ ] 先编写测试 `tests/test_real_world_hardening/test_latency_telemetry.py`
  - 测试 `record()` 正常追加延迟采样至滑动窗口
  - 测试 `record()` 负延迟值截断为 0ms 并记录 WARN 告警
  - 测试 `compute_percentiles()` 在窗口内数据 ≥ 10 条时返回正确 P50/P95/P99
  - 测试 `compute_percentiles()` 在窗口内数据 < 10 条时返回 (0.0, 0.0, 0.0)
  - 测试滑动窗口 60 秒过期淘汰逻辑
  - 测试 `get_p95()` 返回最近一次 P95 值
  - 测试单次 `record()` 耗时不超过 0.1ms（性能约束）
  - 测试遥测持续采集：单次异常不中断流水线
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_real_world_hardening/test_latency_telemetry.py`（新增）

- [ ] 实现 `src/layer1_ingestion/latency_telemetry.py`
  - 类 `LatencyTelemetry`：
    - 构造函数接收 `LatencyTelemetrySettings`
    - `_samples: deque` 存储 `(timestamp, latency_ms)` 元组
    - `record(latency_ms)` 追加采样 + 过期淘汰 + 负值截断
    - `compute_percentiles() -> LatencyPercentiles` 排序取百分位
    - `get_p95() -> float` 返回最近 P95
    - `_evict_stale(now)` 淘汰超过窗口大小的旧数据
  - 使用 `collections.deque` + 时间戳淘汰实现滑动窗口
  - `record()` 方法耗时 ≤ 0.1ms（避免 `sorted()` 全量排序，考虑增量维护）
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer1_ingestion/latency_telemetry.py`（新增）

### 3.2 与 DataIngestor 集成（延迟埋点）

- [ ] 先编写测试 `tests/test_real_world_hardening/test_data_ingestor_telemetry.py`
  - 测试 `DataIngestor.fetch_all()` 中正确计算 `tick_to_trade_latency`
  - 测试交易所时间戳缺失时跳过延迟计算并记录 WARN
  - 测试本地时钟偏移（负延迟）时截断为 0ms
  - 测试 L1 现有数据拉取功能不受影响（向后兼容）
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_real_world_hardening/test_data_ingestor_telemetry.py`（新增）

- [ ] 修改 `src/layer1_ingestion/data_ingestor.py`
  - 构造函数新增 `latency_telemetry: Optional[LatencyTelemetry]` 参数
  - `fetch_all()` 中，在接收到 WebSocket 推送消息后、数据处理前，新增延迟埋点：
    - 提取 `exchange_timestamp`（从推送消息 `timestamp` 字段）
    - 获取 `local_timestamp = time.perf_counter()`
    - 计算 `tick_to_trade_latency = (local - exchange) * 1000`（转 ms）
    - 调用 `self._latency_telemetry.record(tick_to_trade_latency)`
  - 处理时间戳缺失和时钟偏移场景
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer1_ingestion/data_ingestor.py`

### 3.3 LatencyCircuitBreaker 核心逻辑

- [ ] 先编写测试 `tests/test_real_world_hardening/test_latency_circuit_breaker.py`
  - 测试 `update()` P95 > 200ms 且样本 ≥ 10 时触发熔断（`state = OPEN`）
  - 测试 `update()` P95 > 200ms 但样本 < 10 时不触发熔断（避免误判）
  - 测试 `update()` P95 < 150ms 且当前熔断激活时解除熔断（`state = CLOSED`）
  - 测试滞后回差：P95 在 150ms-200ms 之间时状态不变
  - 测试 `is_open()` 返回正确布尔值
  - 测试熔断触发时记录结构化告警（`trigger_time`、`trigger_latency_p95`）
  - 测试熔断恢复时记录结构化告警（`recover_time`、`duration_seconds`）
  - 测试熔断指令不可被 RL 参数热加载覆盖
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_real_world_hardening/test_latency_circuit_breaker.py`（新增）

- [ ] 实现 `src/layer1_ingestion/latency_circuit_breaker.py`
  - 类 `LatencyCircuitBreaker`：
    - 构造函数接收 `LatencyTelemetrySettings`
    - `_trigger_threshold_ms: float = 200.0`
    - `_recover_threshold_ms: float = 150.0`
    - `_state: CircuitBreakerState = CLOSED`
    - `update(p95_latency, sample_count) -> CircuitBreakerState` 更新熔断状态
    - `get_state() -> CircuitBreakerState`
    - `is_open() -> bool`
    - `_trigger(latency_p95)` 触发熔断 + 记录告警
    - `_recover()` 解除熔断 + 记录告警
  - 熔断检查硬编码在 `OBISniperMode.get_execution_mode()` 中，RL 无法绕过
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer1_ingestion/latency_circuit_breaker.py`（新增）

### 3.4 与 OBISniperMode 集成（熔断信号注入）

- [ ] 先编写测试 `tests/test_real_world_hardening/test_obi_sniper_circuit_breaker.py`
  - 测试熔断激活时 `get_execution_mode()` 强制返回 `ExecutionMode.MAKER`
  - 测试熔断关闭时 `get_execution_mode()` 恢复原有 OBI 判定逻辑
  - 测试熔断激活期间 OBI ≤ -0.8 也不触发狙击手模式
  - 测试熔断检查位于 RL 参数热加载逻辑之前（不可被覆盖）
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_real_world_hardening/test_obi_sniper_circuit_breaker.py`（新增）

- [ ] 修改 `src/layer4_execution/obi_sniper.py`
  - 构造函数新增 `circuit_breaker: Optional[LatencyCircuitBreaker]` 参数
  - `get_execution_mode()` 方法中，在 `check_stale_data()` 之后、OBI 阈值判定之前，新增熔断状态检查
  - 若 `circuit_breaker.is_open()` 为 `True`，强制返回 `ExecutionMode.MAKER`
  - 熔断检查硬编码，不通过配置或参数可跳过
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer4_execution/obi_sniper.py`

### 3.5 延迟遥测持久化

- [ ] 先编写测试 `tests/test_real_world_hardening/test_latency_store.py`
  - 测试延迟序列写入 SQLite
  - 测试按时间范围查询 P50/P95/P99 延迟统计
  - 测试数据保留 90 天后自动清理
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_real_world_hardening/test_latency_store.py`（新增）

- [ ] 实现 `src/layer1_ingestion/latency_store.py`
  - 类 `LatencyStore`：
    - 使用 SQLite 持久化延迟序列（复用现有 `persistence.sqlite_path` 配置）
    - `write(latency_ms, timestamp)` 写入单条延迟记录
    - `query_percentiles(start_time, end_time) -> LatencyPercentiles` 按时间范围查询
    - `_cleanup_stale()` 清理超过 90 天的数据
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer1_ingestion/latency_store.py`（新增）

- [ ] 将 `LatencyStore` 集成到 `LatencyTelemetry`
  - `LatencyTelemetry` 构造函数接收 `LatencyStore` 实例
  - `record()` 方法中追加持久化调用
  - `compute_percentiles()` 后调用 `_persist_stats()`
  - 验收条件：延迟数据可查询
  - 涉及文件：`src/layer1_ingestion/latency_telemetry.py`

---

## 4. PaperTradingValidator — Testnet 滑点验证

> **依赖**：第 1 组任务完成

### 4.1 Testnet 适配器接口与 Deribit 实现

- [ ] 先编写测试 `tests/test_real_world_hardening/test_deribit_testnet_adapter.py`
  - 测试 `submit_order()` 成功提交至 Deribit Testnet
  - 测试 `get_fill_report()` 返回正确成交均价
  - 测试 `get_testnet_url()` 返回 Testnet URL（非生产环境域名）
  - 测试 Testnet URL 白名单验证
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_real_world_hardening/test_deribit_testnet_adapter.py`（新增）

- [ ] 实现 `src/layer4_execution/deribit_testnet_adapter.py`
  - 实现 `ITestnetExchangeAPI` Protocol
  - 使用 Deribit Testnet API 密钥认证
  - 所有订单发送至 `test.deribit.com`（非 `www.deribit.com`）
  - 实现 `_validate_testnet_url()` 白名单验证
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer4_execution/deribit_testnet_adapter.py`（新增）

### 4.2 OKX Testnet 适配器

- [ ] 先编写测试 `tests/test_real_world_hardening/test_okx_testnet_adapter.py`
  - 测试 `submit_order()` 成功提交至 OKX Testnet
  - 测试 `get_fill_report()` 返回正确成交均价
  - 测试 `get_testnet_url()` 返回 Testnet URL
  - 测试 Testnet URL 白名单验证
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_real_world_hardening/test_okx_testnet_adapter.py`（新增）

- [ ] 实现 `src/layer4_execution/okx_testnet_adapter.py`
  - 实现 `ITestnetExchangeAPI` Protocol
  - 使用 OKX Demo Trading API 密钥认证
  - 所有订单发送至 OKX Demo Trading URL（非生产环境）
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer4_execution/okx_testnet_adapter.py`（新增）

### 4.3 PaperTradingValidator 核心逻辑

- [ ] 先编写测试 `tests/test_real_world_hardening/test_paper_trading_validator.py`
  - 测试 `submit_order()` 正确提交订单并记录 `intended_price`
  - 测试 `on_fill_report()` 正确计算 `slippage_deviation`
  - 测试 `slippage_deviation > 10%` 时标记为异常数据点并排除出统计
  - 测试 IV 分位数分层统计（5 个区间，均值/中位数/最大值）
  - 测试极端 IV 滑点告警（IV > Q90 且 slippage > 2% → ERROR 告警 + 高风险区标记）
  - 测试 `pegged_decay_miss_rate` 计算（`miss_count / total_count`）
  - 测试 `compute_decay_suggestion()` 测试未满 14 天时返回 `None`
  - 测试 `compute_decay_suggestion()` 踏空率 ≤ 20% 时返回 `None`
  - 测试 `compute_decay_suggestion()` 满足条件时生成正确微调建议
  - 测试微调幅度为当前值的 10%-20%
  - 测试微调安全上限不超过当前值的 1.5 倍
  - 测试微调建议不超过 RL 护城河红线
  - 测试微调建议 `requires_manual_approval = True`（不自动注入 L5）
  - 测试 `generate_daily_report()` 输出包含所有必需字段的结构化报告
  - 测试 Testnet 与生产环境隔离（URL 白名单验证）
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_real_world_hardening/test_paper_trading_validator.py`（新增）

- [ ] 实现 `src/layer4_execution/paper_trading_validator.py`
  - 类 `PaperTradingValidator`：
    - 构造函数接收 `ITestnetExchangeAPI` 和 `PaperTradingSettings`
    - `submit_order(intended_price, symbol, side, quantity)` 提交至 Testnet
    - `on_fill_report(actual_fill_price, order_id)` 计算滑点偏离度
    - `generate_daily_report() -> SlippageReport` 生成每日报告
    - `compute_decay_suggestion() -> Optional[DecaySuggestion]` 微调建议
    - `_compute_slippage_deviation(intended, actual) -> float`
    - `_classify_iv_quantile(current_iv) -> str` IV 分位数归类
    - `_is_test_duration_sufficient() -> bool` 14 天检查
    - `_validate_testnet_url(url) -> bool` 白名单验证
  - 异常数据点（slippage > 10%）排除出统计
  - 微调建议不自动注入 L5，需人工确认
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer4_execution/paper_trading_validator.py`（新增）

### 4.4 每日报告生成与输出

- [ ] 实现每日滑点偏离度报告生成逻辑
  - 报告包含：`report_date`、`total_orders`、`total_fills`、`avg_slippage_deviation`、`iv_quantile_stats`、`pegged_decay_miss_rate`、`anomaly_count`、`decay_suggestion`
  - 报告输出为结构化 JSON 格式
  - 验收条件：报告字段完整，JSON 可解析
  - 涉及文件：`src/layer4_execution/paper_trading_validator.py`

- [ ] 实现报告持久化存储
  - 每日报告写入 `data/logs/slippage_report_{date}.json`
  - 报告保留不少于 90 天
  - 验收条件：报告文件可查询
  - 涉及文件：`src/layer4_execution/paper_trading_validator.py`

---

## 5. 集成测试与端到端验证

> **依赖**：第 2、3、4 组任务完成

### 5.1 MarginHealthMonitor 全链路集成测试

- [ ] 编写 `tests/test_real_world_hardening/test_margin_health_integration.py`
  - 测试 Deribit WebSocket 私有频道 → MarginHealthMonitor → ExecutionEngine 完整链路
  - 测试 OKX WebSocket 私有频道 → MarginHealthMonitor → ExecutionEngine 完整链路
  - 测试 PM 爆炸场景端到端（maintenance_margin 跳变 → CRITICAL → 强制平仓）
  - 测试断线降级端到端（WebSocket 断连 30 秒 → WARNING → 禁止开仓）
  - 测试保证金健康度计算延迟 ≤ 50ms
  - 验收条件：所有集成测试通过
  - 涉及文件：`tests/test_real_world_hardening/test_margin_health_integration.py`（新增）

### 5.2 LatencyTelemetry + LatencyCircuitBreaker 全链路集成测试

- [ ] 编写 `tests/test_real_world_hardening/test_latency_integration.py`
  - 测试 DataIngestor → LatencyTelemetry → LatencyCircuitBreaker → OBISniperMode 完整链路
  - 测试 P95 > 200ms → 熔断触发 → OBI 狙击手模式挂起
  - 测试 P95 < 150ms → 熔断恢复 → OBI 狙击手模式恢复
  - 测试滞后回差区间（150ms-200ms）状态不变
  - 测试延迟遥测数据持久化与查询
  - 测试 L1 现有数据拉取功能不受影响（向后兼容）
  - 验收条件：所有集成测试通过
  - 涉及文件：`tests/test_real_world_hardening/test_latency_integration.py`（新增）

### 5.3 PaperTradingValidator 全链路集成测试

- [ ] 编写 `tests/test_real_world_hardening/test_paper_trading_integration.py`
  - 测试策略意图 → Testnet 提交 → 成交回报 → 滑点统计 → 每日报告完整链路
  - 测试 Testnet 与生产环境绝对隔离
  - 测试 14 天最短测试期约束
  - 测试 decay_approach_factor 微调建议生成与人工确认流程
  - 验收条件：所有集成测试通过
  - 涉及文件：`tests/test_real_world_hardening/test_paper_trading_integration.py`（新增）

### 5.4 配置验证

- [ ] 编写 `tests/test_real_world_hardening/test_config_integration.py`
  - 测试 `settings.yaml` 中新增配置段可被 `load_settings()` 正确解析
  - 测试 `MarginHealthSettings` 阈值合理性（NORMAL < WARNING）
  - 测试 `LatencyTelemetrySettings` 阈值合理性（trigger > recover）
  - 测试 `PaperTradingSettings` 阈值合理性（min_test_days ≥ 14）
  - 测试环境变量覆盖新配置段
  - 验收条件：所有配置验证测试通过
  - 涉及文件：`tests/test_real_world_hardening/test_config_integration.py`（新增）

### 5.5 回归测试

- [ ] 运行全量现有测试套件，确保无功能退化
  - 执行 `pytest tests/ -v` 确保所有现有测试通过
  - 特别关注 `test_obi.py`、`test_pegged_sor.py`、`test_parameter_moat.py` 等受影响模块
  - 验收条件：所有现有测试通过，无回归
  - 涉及文件：`tests/`

- [ ] 验证 L4 执行风控层向后兼容
  - 50% 盈利平仓逻辑正常工作
  - 21 DTE 强制轮换逻辑正常工作
  - 末日对冲基金逻辑正常工作
  - 验收条件：L4 现有风控逻辑无功能退化
  - 涉及文件：`src/layer4_execution/execution_engine.py`

- [ ] 验证 L1 数据输入层向后兼容
  - ccxt 数据拉取功能正常
  - WebSocket 订单簿订阅功能正常
  - Redis 发布功能正常
  - 验收条件：L1 现有数据拉取功能无功能退化
  - 涉及文件：`src/layer1_ingestion/data_ingestor.py`

### 5.6 安全性验证

- [ ] 验证所有 WebSocket 私有频道通信使用 WSS 加密
  - Deribit 适配器连接 `wss://` 而非 `ws://`
  - OKX 适配器连接 `wss://` 而非 `ws://`
  - 验收条件：无明文 WS 连接
  - 涉及文件：`src/layer4_execution/deribit_margin_adapter.py`、`src/layer4_execution/okx_margin_adapter.py`

- [ ] 验证 API 密钥安全
  - API 密钥以加密形式存储
  - 日志中无明文密钥输出
  - 验收条件：日志搜索无明文密钥
  - 涉及文件：所有适配器文件

- [ ] 验证 Testnet 与生产环境隔离
  - Testnet 订单仅发送至白名单 URL
  - 无生产环境 URL 出现在 Testnet 代码路径中
  - 验收条件：代码审查通过
  - 涉及文件：`src/layer4_execution/paper_trading_validator.py`

### 5.7 代码质量与覆盖率

- [ ] 运行测试覆盖率检查
  - 核心逻辑（MarginHealthMonitor、LatencyTelemetry、LatencyCircuitBreaker、PaperTradingValidator）测试覆盖率 ≥ 90%
  - 验收条件：`pytest --cov=src/layer4_execution --cov=src/layer1_ingestion` 覆盖率达标
  - 涉及文件：所有新增与修改文件

- [ ] 代码审查：命名规范检查
  - 变量名 snake_case（如 `margin_utilization_ratio`）
  - 类名 PascalCase（如 `MarginHealthMonitor`）
  - 指标名大写下划线（如 `TICK_TO_TRADE_LATENCY_MS`）
  - 验收条件：命名规范完全一致
  - 涉及文件：所有新增与修改文件

- [ ] 代码审查：import 路径规范检查
  - 所有内部模块引用使用 `from src.xxx` 格式
  - 验收条件：import 语句均使用 `from src.xxx` 格式
  - 涉及文件：所有新增与修改文件

- [ ] Python 版本兼容性验证
  - 在 Python 3.11 环境下运行所有测试
  - 验收条件：所有模块正常工作，无版本兼容性错误
  - 涉及文件：所有新增与修改文件