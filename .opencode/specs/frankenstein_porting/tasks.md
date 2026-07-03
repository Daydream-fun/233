# Frankenstein Surgical Porting — 科学缝合移植 编码任务

> **依赖文档**：`.opencode/specs/real_world_hardening/spec.md`、`design.md`、`tasks.md`（实盘硬化补丁）
> **移植纪律**：最小侵入 / Redis 隔离 / 接口适配器模式 / 测试闭环（320 原有用例）
> **TDD 纪律**：先写测试再写实现，测试覆盖率 ≥ 90%
> **命名规范**：变量 snake_case、类 PascalCase、指标大写下划线
> **语言**：中文描述 + 精确英文技术术语

---

## 0. 接口缺口清单与依赖关系总览

### 接口缺口矩阵

| 移植任务 | 缺口 ID | 缺口描述 | 涉及文件 | 依赖缺口 |
|---------|---------|---------|---------|----------|
| L1 盘口 | GAP-L1-1 | `IOKXExchangeAPI` 缺少 WebSocket 订阅方法 | `src/layer1_ingestion/okx_adapter.py` | — |
| L1 盘口 | GAP-L1-2 | 缺少 `OrderBookDelta` 增量更新模型 | `src/models/market_data.py` | — |
| L1 盘口 | GAP-L1-3 | `RedisStateBus` 缺少 `"ob:"` 前缀 Pub/Sub 契约 | `src/infrastructure/redis_bus.py` | — |
| L1 盘口 | GAP-L1-4 | 缺少连接生命周期管理 | `src/layer1_ingestion/okx_adapter.py` | GAP-L1-1 |
| L2 HMM | GAP-L2-1 | `PhysicalLabelMapper.map_labels()` 无置信度输出 | `src/ml_training/train_hmm.py` | — |
| L2 HMM | GAP-L2-2 | `HMMRandomRestarts.train()` 丢弃其他 restart 结果 | `src/ml_training/train_hmm.py` | — |
| L2 HMM | GAP-L2-3 | 无 Label Switching 检测 | `src/ml_training/train_hmm.py`（新增） | GAP-L2-2 |
| L2 HMM | GAP-L2-4 | `HMMModelArtifact` 无 `label_confidence` 字段 | `src/ml_training/models/hmm_models.py` | GAP-L2-1 |
| L5 验证 | GAP-L5-1 | `WalkForwardValidator` 无训练/验证严格隔离 | `src/ml_training/rl_optimizer.py` | — |
| L5 验证 | GAP-L5-2 | 无 Purged K-Fold / embargo gap | `src/ml_training/rl_optimizer.py`（新增） | GAP-L5-1 |
| L5 验证 | GAP-L5-3 | 无扩展窗口模式 | `src/ml_training/rl_optimizer.py`（新增） | GAP-L5-1 |
| L5 验证 | GAP-L5-4 | `WalkForwardWindow` 无 `embargo_days` 字段 | `src/ml_training/models/rl_models.py` | GAP-L5-2 |
| L3 定价 | GAP-L3-1 | Greeks 计算无向量化 | `src/layer3_strategy/bs_pricer.py` | — |
| L3 定价 | GAP-L3-2 | 无 vanna/charm/vomma 二阶 Greeks | `src/layer3_strategy/bs_pricer.py` | — |
| L3 定价 | GAP-L3-3 | IV 反算无 Jäckel 方法 | `src/layer3_strategy/bs_pricer.py` | — |
| L3 定价 | GAP-L3-4 | `self_check()` 硬编码参考值 | `src/layer3_strategy/bs_pricer.py` | GAP-L3-1, GAP-L3-2 |

### 任务依赖图

```
[1. 接口扩展] ─────────────────────────────────────────────────────┐
  │ GAP-L1-1~4  GAP-L2-1,4  GAP-L5-1,4  GAP-L3-1~4              │
  ▼                                                               │
[2. 核心逻辑移植+适配器]                                           │
  │ 2A: Hummingbot → L1 (依赖 GAP-L1-1~4)                        │
  │ 2B: Jansen → L2 (依赖 GAP-L2-1~4)                            │
  │ 2C: FreqAI → L5 (依赖 GAP-L5-1~4)                            │
  │ 2D: py_vollib → L3 (依赖 GAP-L3-1~4)                         │
  ▼                                                               │
[3. 集成测试与回归] ◄──────────────────────────────────────────────┘
  │ 全部 320 原有测试 + 移植专项测试
  ▼
[4. 交付验收]
```

---

## 1. 接口扩展（无外部依赖，可立即开始）

> **目标**：封堵所有接口缺口，为四个移植任务奠定数据模型和接口契约基础

### 1.1 L1 盘口接入 — 接口扩展

- [ ] 在 `src/models/market_data.py` 中新增 `OrderBookDelta` 数据类
  - 字段：`symbol: str`、`exchange_timestamp: float`、`local_timestamp: float`、`bids_delta: Tuple[OrderBookLevel, ...]`、`asks_delta: Tuple[OrderBookLevel, ...]`、`is_snapshot: bool = False`、`sequence: int = 0`
  - 使用 `@dataclass(frozen=True)` 定义
  - 验收条件：实例化后字段不可修改；`exchange_timestamp` 和 `local_timestamp` 经 `_clamp` 校验
  - 涉及文件：`src/models/market_data.py`

- [ ] 在 `src/layer1_ingestion/okx_adapter.py` 的 `IOKXExchangeAPI` Protocol 中新增 WebSocket 订阅方法
  - 新增方法签名：`async subscribe_orderbook(symbol: str, depth: int = 25) -> None`、`async subscribe_trades(symbol: str) -> None`、`async unsubscribe_orderbook(symbol: str) -> None`
  - 新增连接生命周期方法：`async connect() -> None`、`async disconnect() -> None`、`def is_connected() -> bool`
  - 验收条件：`isinstance(mock_impl, IOKXExchangeAPI)` 返回 `True`（`@runtime_checkable` 兼容）
  - 涉及文件：`src/layer1_ingestion/okx_adapter.py`

- [ ] 在 `src/infrastructure/redis_bus.py` 中扩展 `VALID_PREFIXES` 增加 `"ob:"` 前缀
  - 将 `VALID_PREFIXES` 从 `("nlp:", "hmm:", "strategy:", "obi:", "rl:", "system:")` 扩展为 `("nlp:", "hmm:", "strategy:", "obi:", "rl:", "system:", "ob:")`
  - 验收条件：`RedisStateBus.set("ob:BTC-USD:delta", {...})` 不抛 `ValueError`
  - 涉及文件：`src/infrastructure/redis_bus.py`

- [ ] 在 `src/infrastructure/redis_bus.py` 的 `IRedisStateBus` 接口中新增批量发布方法
  - 新增方法签名：`def publish_batch(self, channel: str, messages: List[dict]) -> None`
  - 验收条件：`IRedisStateBus` 子类可实现 `publish_batch`；默认实现循环调用 `publish`
  - 涉及文件：`src/infrastructure/redis_bus.py`

### 1.2 L2 HMM 稳健性 — 接口扩展

- [ ] 在 `src/ml_training/models/hmm_models.py` 的 `HMMModelArtifact` 中新增 `label_confidence` 字段
  - 新增字段：`label_confidence: Dict[int, float] = field(default_factory=dict)`
  - 含义：每个 HMM 状态标签的置信度分数（0.0-1.0），由 `PhysicalLabelMapper` 输出
  - 验收条件：`HMMModelArtifact(label_confidence={0: 0.95, 1: 0.88})` 可正常实例化；原有 `HMMModelArtifact()` 默认构造不受影响
  - 涉及文件：`src/ml_training/models/hmm_models.py`

- [ ] 在 `src/ml_training/models/hmm_models.py` 中新增 `LabelSwitchingReport` 数据类
  - 字段：`n_restarts: int`、`n_converged: int`、`label_consistency_score: float`、`detected_switches: List[Tuple[int, int, str]]`（from_state, to_state, direction）、`best_restart_idx: int`、`all_log_likelihoods: Tuple[float, ...]`
  - 使用 `@dataclass(frozen=True)` 定义
  - 验收条件：实例化后字段不可修改
  - 涉及文件：`src/ml_training/models/hmm_models.py`

- [ ] 在 `src/ml_training/models/hmm_models.py` 中新增 `RestartResult` 数据类
  - 字段：`seed: int`、`converged: bool`、`log_likelihood: float`、`model_params: Optional[Dict[str, Any]]`、`label_map: Optional[Dict[int, str]]`
  - 用于保存 `HMMRandomRestarts.train()` 的每次 restart 结果
  - 验收条件：实例化后字段不可修改
  - 涉及文件：`src/ml_training/models/hmm_models.py`

### 1.3 L5 滚动验证 — 接口扩展

- [ ] 在 `src/ml_training/models/rl_models.py` 的 `WalkForwardWindow` 中新增 `embargo_days` 字段
  - 新增字段：`embargo_days: int = 0`
  - 含义：训练集与验证集之间的隔离天数（embargo gap），杜绝未来函数泄露
  - 修改 `__post_init__` 中的断言：`assert self.val_start >= self.train_end` 改为考虑 embargo gap 的校验
  - 验收条件：`WalkForwardWindow(embargo_days=5)` 可正常实例化；`WalkForwardWindow()` 默认 `embargo_days=0` 向后兼容
  - 涉及文件：`src/ml_training/models/rl_models.py`

- [ ] 在 `src/ml_training/models/rl_models.py` 中新增 `PurgedKFoldConfig` 数据类
  - 字段：`n_splits: int = 5`、`embargo_days: int = 5`、`min_train_days: int = 180`
  - 验收条件：默认值正确，`PurgedKFoldConfig()` 可正常实例化
  - 涉及文件：`src/ml_training/models/rl_models.py`

- [ ] 在 `src/ml_training/models/rl_models.py` 中新增 `ValidationMode(str, Enum)` 枚举
  - 值：`ROLLING = "rolling"`、`EXPANDING = "expanding"`、`PURGED_KFOLD = "purged_kfold"`
  - 验收条件：`ValidationMode("rolling")` 不抛异常
  - 涉及文件：`src/ml_training/models/rl_models.py`

### 1.4 L3 定价引擎 — 接口扩展

- [ ] 在 `src/layer3_strategy/bs_pricer.py` 中新增二阶 Greeks 方法签名
  - 新增静态方法签名：`vanna(S, K, T, r, sigma, option_type) -> float`、`charm(S, K, T, r, sigma, option_type) -> float`、`vomma(S, K, T, r, sigma) -> float`
  - 验收条件：方法签名存在于类定义中（此时可抛 `NotImplementedError`）
  - 涉及文件：`src/layer3_strategy/bs_pricer.py`

- [ ] 在 `src/layer3_strategy/bs_pricer.py` 中新增向量化 Greeks 方法签名
  - 新增静态方法签名：`greeks_vectorized(S: np.ndarray, K: np.ndarray, T: np.ndarray, r: np.ndarray, sigma: np.ndarray, option_type: str) -> Dict[str, np.ndarray]`
  - 返回字典包含：`delta`, `gamma`, `theta`, `vega`, `rho`, `vanna`, `charm`, `vomma`
  - 验收条件：方法签名存在于类定义中（此时可抛 `NotImplementedError`）
  - 涉及文件：`src/layer3_strategy/bs_pricer.py`

- [ ] 在 `src/layer3_strategy/bs_pricer.py` 中新增 Jäckel IV 反算方法签名
  - 新增静态方法签名：`implied_volatility_jaeckel(S, K, T, r, market_price, option_type) -> float`
  - 验收条件：方法签名存在于类定义中（此时可抛 `NotImplementedError`）
  - 涉及文件：`src/layer3_strategy/bs_pricer.py`

### 1.5 接口扩展单元测试

- [ ] 编写 `tests/test_frankenstein_porting/test_interface_extensions.py`：接口扩展测试
  - 测试 `OrderBookDelta` frozen 特性及字段默认值
  - 测试 `IOKXExchangeAPI` 新增方法签名在 mock 中可调用
  - 测试 `RedisStateBus` 的 `"ob:"` 前缀不再抛 `ValueError`
  - 测试 `HMMModelArtifact` 新增 `label_confidence` 字段向后兼容
  - 测试 `LabelSwitchingReport` frozen 特性
  - 测试 `RestartResult` frozen 特性
  - 测试 `WalkForwardWindow` 新增 `embargo_days` 字段向后兼容
  - 测试 `PurgedKFoldConfig` 默认值
  - 测试 `ValidationMode` 枚举值正确性
  - 验收条件：所有测试通过
  - 涉及文件：`tests/test_frankenstein_porting/test_interface_extensions.py`（新增）

---

## 2. 核心逻辑移植 + 适配器

> **目标**：从四个开源库提取核心算法，通过适配器模式适配 AVV 2.0 接口
> **依赖**：第 1 组任务完成

### 2A. 任务1：Hummingbot 底层盘口接入（Layer 1）

> **移植源**：Hummingbot `hummingbot/connector/exchange/` 目录下的 OrderBookTracker 和数据连接器
> **性能目标**：零丢包，处理每秒数千次盘口更新

#### 2A.1 Hummingbot 适配器核心逻辑

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_hummingbot_adapter.py`
  - 测试 `HummingbotOrderBookTracker` 成功订阅 OKX WebSocket 盘口
  - 测试增量更新（delta）正确合并为完整 OrderBook
  - 测试 `exchange_timestamp` 和 `local_timestamp` 正确提取
  - 测试断线重连后自动恢复订阅
  - 测试高频更新（1000次/秒）零丢包
  - 测试 `is_connected()` 状态正确反映连接状态
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_hummingbot_adapter.py`（新增）

- [ ] 实现 `src/layer1_ingestion/hummingbot_adapter.py`
  - 类 `HummingbotOrderBookTracker`：
    - 构造函数接收 `IOKXExchangeAPI`（或 `IDeribitExchangeAPI`）和 `IRedisStateBus`
    - `async connect() -> None`：建立 WebSocket 连接，订阅订单簿频道
    - `async disconnect() -> None`：关闭 WebSocket 连接
    - `def is_connected() -> bool`：返回连接状态
    - `async subscribe_orderbook(symbol, depth) -> None`：订阅指定合约的盘口数据
    - `async unsubscribe_orderbook(symbol) -> None`：取消订阅
    - `_on_orderbook_update(raw_message)`：WebSocket 回调，解析推送数据
    - `_apply_delta(delta: OrderBookDelta) -> OrderBookData`：增量合并为完整 OrderBook
  - 核心移植逻辑：从 Hummingbot 的 `OrderBookTracker` 提取增量合并算法
  - 所有数据输出通过 `RedisStateBus.publish("ob:{symbol}", delta_dict)` 推送
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer1_ingestion/hummingbot_adapter.py`（新增）

#### 2A.2 OKX WebSocket 连接器适配

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_okx_ws_connector.py`
  - 测试 OKX WebSocket 连接建立（使用 `websockets` 库）
  - 测试 OKX 订阅/取消订阅消息格式正确
  - 测试推送数据解析为 `OrderBookDelta`
  - 测试认证流程（签名计算）
  - 测试心跳保活机制
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_okx_ws_connector.py`（新增）

- [ ] 实现 `src/layer1_ingestion/okx_ws_connector.py`
  - 类 `OKXWebSocketConnector`：
    - 实现 `IOKXExchangeAPI` 新增的 WebSocket 方法
    - 使用 `websockets` 库建立 WSS 连接
    - OKX 订阅消息格式：`{"op": "subscribe", "args": [{"channel": "books5", "instId": symbol}]}`
    - 推送数据解析：将 OKX `bids/asks` 数组转换为 `OrderBookDelta`
    - 心跳保活：每 15 秒发送 `{"op": "ping"}`
    - 断线重连：指数退避重连（1s → 2s → 4s → 8s → 16s → 30s 上限）
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer1_ingestion/okx_ws_connector.py`（新增）

#### 2A.3 Deribit WebSocket 连接器适配

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_deribit_ws_connector.py`
  - 测试 Deribit WebSocket 连接建立
  - 测试 Deribit 订阅/取消订阅消息格式正确
  - 测试推送数据解析为 `OrderBookDelta`
  - 测试 JSON-RPC 2.0 认证流程
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_deribit_ws_connector.py`（新增）

- [ ] 实现 `src/layer1_ingestion/deribit_ws_connector.py`
  - 类 `DeribitWebSocketConnector`：
    - 实现 Deribit WebSocket 连接器（JSON-RPC 2.0 协议）
    - Deribit 订阅消息格式：`{"jsonrpc": "2.0", "method": "public/subscribe", "params": {"channels": ["book.BTC-PERP.raw"]}}`
    - 推送数据解析：将 Deribit `bids/asks` 数组转换为 `OrderBookDelta`
    - 认证流程：`public/auth` 方法 + HMAC-SHA256 签名
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer1_ingestion/deribit_ws_connector.py`（新增）

#### 2A.4 与 Redis 消息总线集成

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_orderbook_redis_integration.py`
  - 测试 `OrderBookDelta` 通过 `RedisStateBus.publish("ob:{symbol}", ...)` 正确发布
  - 测试下游消费者通过 `RedisStateBus.subscribe("ob:{symbol}", callback)` 正确接收
  - 测试 `publish_batch` 批量发布性能（1000 条/批次 < 50ms）
  - 测试 Redis 断连时回退到 `_InMemoryFallback`
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_orderbook_redis_integration.py`（新增）

- [ ] 在 `HummingbotOrderBookTracker` 中集成 Redis 推送
  - `_on_orderbook_update()` 中调用 `self._redis_bus.publish(f"ob:{symbol}", delta_dict)`
  - `delta_dict` 包含：`exchange_timestamp`、`local_timestamp`、`bids_delta`、`asks_delta`、`is_snapshot`、`sequence`
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer1_ingestion/hummingbot_adapter.py`

---

### 2B. 任务2：Stefan Jansen ML HMM 稳健性代码（Layer 2）

> **移植源**：Stefan Jansen "Machine Learning for Algorithmic Trading" 第 4 章 Regime Detection 模块
> **核心目标**：Label Switching 后处理、多起点聚合、聚类一致性检验

#### 2B.1 PhysicalLabelMapper 置信度输出扩展

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_label_mapper_confidence.py`
  - 测试 `map_labels()` 返回包含置信度分数的 `Dict[int, Tuple[str, float]]`
  - 测试所有状态标签唯一时置信度为 1.0
  - 测试标签冲突（如两个状态映射到同一标签）时置信度 < 1.0
  - 测试置信度计算基于 IV/MVRV 维度与中位数的距离
  - 测试向后兼容：`map_labels()` 仍可返回 `Dict[int, str]`（通过包装方法）
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_label_mapper_confidence.py`（新增）

- [ ] 修改 `src/ml_training/train_hmm.py` 的 `PhysicalLabelMapper`
  - 新增方法 `map_labels_with_confidence(means, feature_names) -> Dict[int, Tuple[str, float]]`
  - 置信度计算逻辑：
    - 对每个状态，计算其 IV 均值与 IV 中位数的归一化距离
    - 对每个状态，计算其 MVRV 均值与 MVRV 中位数的归一化距离
    - 置信度 = `1.0 - (标签冲突惩罚 × 冲突数)`
    - 标签冲突时按距离优势分配，劣势方置信度降低
  - 保持 `map_labels()` 方法签名不变（向后兼容），内部调用 `map_labels_with_confidence()` 并丢弃置信度
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/ml_training/train_hmm.py`

#### 2B.2 HMMRandomRestarts 多起点聚合

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_hmm_restart_aggregation.py`
  - 测试 `train()` 返回结果包含所有 restart 的 `log_likelihood` 列表
  - 测试 `train()` 返回结果包含 `LabelSwitchingReport`
  - 测试聚合逻辑：选择最佳 restart 的 `model_params`，但保留所有 restart 结果供分析
  - 测试 `RestartResult` 数据类正确保存每次 restart 的 seed/converged/log_likelihood/model_params/label_map
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_hmm_restart_aggregation.py`（新增）

- [ ] 修改 `src/ml_training/train_hmm.py` 的 `HMMRandomRestarts.train()`
  - 修改返回字典，新增字段：
    - `"all_results": List[RestartResult]`：所有 restart 结果
    - `"label_switching_report": LabelSwitchingReport`：Label Switching 分析报告
  - 保持原有返回字段（`model_params`, `best_log_likelihood`, `converged`, `n_restarts`, `any_converged`）不变
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/ml_training/train_hmm.py`

#### 2B.3 Label Switching 检测

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_label_switching_detector.py`
  - 测试 `LabelSwitchingDetector.detect()` 在标签一致时返回 `label_consistency_score = 1.0`
  - 测试 `detect()` 在标签翻转时返回 `label_consistency_score < 1.0` 并记录 `detected_switches`
  - 测试聚类一致性检验：多次 restart 的标签映射是否一致
  - 测试标签翻转方向检测（如 panic ↔ bubble 翻转）
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_label_switching_detector.py`（新增）

- [ ] 实现 `src/ml_training/label_switching_detector.py`
  - 类 `LabelSwitchingDetector`：
    - `detect(all_results: List[RestartResult], n_components: int) -> LabelSwitchingReport`
    - 核心算法：
      - 对所有收敛的 restart，使用 `PhysicalLabelMapper.map_labels()` 获取标签映射
      - 比较不同 restart 之间的标签映射一致性
      - 检测标签翻转：如果 restart A 的状态 0 映射为 "panic"，restart B 的状态 0 映射为 "bubble"，则记录翻转
      - 计算 `label_consistency_score`：一致标签数 / 总标签数
      - 选择标签一致性最高的 restart 作为最终结果（而非仅按 log_likelihood 选择）
    - 移植自 Stefan Jansen 的 Regime Detection 后处理逻辑
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/ml_training/label_switching_detector.py`（新增）

#### 2B.4 HMMModelArtifact 置信度集成

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_hmm_artifact_confidence.py`
  - 测试 `HMMModelSerializer.create_artifact()` 正确写入 `label_confidence` 字段
  - 测试 `HMMModelArtifact` 的 `label_confidence` 字段可序列化/反序列化
  - 测试向后兼容：旧版 `HMMModelArtifact`（无 `label_confidence`）可正常加载
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_hmm_artifact_confidence.py`（新增）

- [ ] 修改 `src/ml_training/train_hmm.py` 的 `HMMModelSerializer.create_artifact()`
  - 新增 `label_confidence` 参数
  - 将 `label_confidence` 写入 `HMMModelArtifact` 的 `label_confidence` 字段
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/ml_training/train_hmm.py`

---

### 2C. 任务3：Freqtrade FreqAI 滚动验证架构（Layer 5）

> **移植源**：Freqtrade `freqtrade/freqai/data_kitchen.py` 和 `freqtrade/freqai/prediction_models/`
> **核心目标**：Purged K-Fold（embargo gap）、扩展窗口模式、杜绝未来函数

#### 2C.1 WalkForwardValidator 严格隔离改造

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_walk_forward_strict_isolation.py`
  - 测试 `generate_windows()` 返回的窗口中 `val_start >= train_end`（严格隔离）
  - 测试 `embargo_days > 0` 时 `val_start >= train_end + embargo_days`
  - 测试训练集与验证集无日期重叠
  - 测试向后兼容：`WalkForwardValidator()` 默认 `embargo_days=0`
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_walk_forward_strict_isolation.py`（新增）

- [ ] 修改 `src/ml_training/rl_optimizer.py` 的 `WalkForwardValidator`
  - 构造函数新增 `embargo_days: int = 0` 参数
  - `generate_windows()` 中，`val_start_dt` 从 `train_end_dt + timedelta(days=embargo_days)` 开始
  - `WalkForwardWindow` 的 `val_start` 字段反映 embargo 后的日期
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/ml_training/rl_optimizer.py`

#### 2C.2 Purged K-Fold 实现

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_purged_kfold.py`
  - 测试 `PurgedKFold.split()` 返回的训练/验证索引无重叠
  - 测试 embargo gap 正确应用：验证集前 `embargo_days` 天从训练集中排除
  - 测试 `n_splits=5` 时生成 5 个折叠
  - 测试 `min_train_days` 约束：训练集长度不足时跳过该折叠
  - 测试极端情况：数据量不足以生成任何折叠时返回空列表
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_purged_kfold.py`（新增）

- [ ] 实现 `src/ml_training/purged_kfold.py`
  - 类 `PurgedKFold`：
    - 构造函数接收 `PurgedKFoldConfig`
    - `split(dates: np.ndarray) -> List[WalkForwardWindow]`：生成 Purged K-Fold 折叠
    - 核心算法（移植自 FreqAI DataSplitter）：
      - 将时间序列按 `n_splits` 等分
      - 每个折叠的验证集为第 i 段
      - 训练集为第 i 段之前的所有数据
      - embargo gap：从训练集末尾移除 `embargo_days` 天
      - `min_train_days`：训练集不足该天数时跳过
    - 输出 `WalkForwardWindow` 列表（含 `embargo_days` 字段）
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/ml_training/purged_kfold.py`（新增）

#### 2C.3 扩展窗口模式实现

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_expanding_window.py`
  - 测试 `ExpandingWindowValidator.generate_windows()` 训练集逐步扩展
  - 测试第一个窗口的训练集最短（`min_train_days`），后续逐步增长
  - 测试验证集长度固定（`val_months`）
  - 测试训练集与验证集无重叠 + embargo gap
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_expanding_window.py`（新增）

- [ ] 实现 `src/ml_training/expanding_window_validator.py`
  - 类 `ExpandingWindowValidator`：
    - 构造函数接收 `min_train_days: int = 180`、`val_months: int = 1`、`embargo_days: int = 5`
    - `generate_windows(dates: np.ndarray) -> List[WalkForwardWindow]`：生成扩展窗口
    - 核心算法：
      - 训练集起点固定为数据起点
      - 训练集终点逐步后移（每次移动 `val_months` 个月）
      - 验证集紧跟训练集 + embargo gap
      - 训练集长度不足 `min_train_days` 时跳过
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/ml_training/expanding_window_validator.py`（新增）

#### 2C.4 统一验证工厂

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_validation_factory.py`
  - 测试 `ValidationFactory.create(ValidationMode.ROLLING)` 返回 `WalkForwardValidator`
  - 测试 `ValidationFactory.create(ValidationMode.EXPANDING)` 返回 `ExpandingWindowValidator`
  - 测试 `ValidationFactory.create(ValidationMode.PURGED_KFOLD)` 返回 `PurgedKFold`
  - 测试所有验证器输出的 `WalkForwardWindow` 列表满足严格隔离约束
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_validation_factory.py`（新增）

- [ ] 实现 `src/ml_training/validation_factory.py`
  - 类 `ValidationFactory`：
    - `@staticmethod create(mode: ValidationMode, **kwargs) -> Union[WalkForwardValidator, ExpandingWindowValidator, PurgedKFold]`
    - 根据 `ValidationMode` 创建对应的验证器实例
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/ml_training/validation_factory.py`（新增）

---

### 2D. 任务4：py_vollib 高性能定价引擎（Layer 3）

> **移植源**：py_vollib `vollib/black_scholes/` 和 `vollib/black_scholes/greeks/analytical/`
> **核心目标**：Newton-Raphson IV 反算优化、向量化 Greeks、二阶 Greeks（vanna/charm/vomma）
> **精度约束**：Greek 计算误差 < 1e-4

#### 2D.1 向量化 Greeks 实现

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_vectorized_greeks.py`
  - 测试 `greeks_vectorized()` 返回的数组长度与输入一致
  - 测试向量化 delta 与标量 `delta()` 结果误差 < 1e-6
  - 测试向量化 gamma 与标量 `gamma()` 结果误差 < 1e-6
  - 测试向量化 theta 与标量 `theta()` 结果误差 < 1e-6
  - 测试向量化 vega 与标量 `vega()` 结果误差 < 1e-6
  - 测试向量化 rho 与标量 `rho()` 结果误差 < 1e-6
  - 测试向量化性能：10000 个期权 Greeks 计算耗时 < 100ms
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_vectorized_greeks.py`（新增）

- [ ] 实现 `src/layer3_strategy/bs_pricer.py` 的 `greeks_vectorized()` 方法
  - 使用 `numpy` 向量化计算所有一阶 Greeks
  - 核心算法：
    - 向量化 `d1` 计算：`d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))`
    - 向量化 `d2` 计算：`d2 = d1 - sigma * np.sqrt(T)`
    - 使用 `scipy.stats.norm.cdf` 和 `norm.pdf` 的向量化版本
  - 处理 `T <= 0` 的边界条件（向量化 where）
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer3_strategy/bs_pricer.py`

#### 2D.2 二阶 Greeks 实现（vanna / charm / vomma）

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_second_order_greeks.py`
  - 测试 `vanna()` 返回值在合理范围（-1.0 ~ 1.0）
  - 测试 `charm()` 返回值在合理范围
  - 测试 `vomma()` 返回值为正
  - 测试 `vanna` 与有限差分近似误差 < 1e-4
  - 测试 `charm` 与有限差分近似误差 < 1e-4
  - 测试 `vomma` 与有限差分近似误差 < 1e-4
  - 测试 `T <= 0` 时二阶 Greeks 返回 0.0
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_second_order_greeks.py`（新增）

- [ ] 实现 `src/layer3_strategy/bs_pricer.py` 的二阶 Greeks 方法
  - `vanna(S, K, T, r, sigma, option_type)`：
    - 公式：`vanna = -d2 / sigma * norm.pdf(d1)`（移植自 py_vollib）
    - 或等价公式：`vanna = sqrt(T) * (1 - d1 * norm.cdf(d1)) / sigma`（Letts & Shiryaev 推导）
  - `charm(S, K, T, r, sigma, option_type)`：
    - 公式：`charm = -norm.pdf(d1) * (2*r*T + d1*sigma*sqrt(T)) / (2*T*sigma*sqrt(T)) + r*exp(-r*T)*norm.cdf(d2)`（call）
  - `vomma(S, K, T, r, sigma)`：
    - 公式：`vomma = S * sqrt(T) * norm.pdf(d1) * d1 * d2 / sigma`（移植自 py_vollib）
  - 验收条件：上述测试全部通过；有限差分验证误差 < 1e-4
  - 涉及文件：`src/layer3_strategy/bs_pricer.py`

#### 2D.3 Jäckel IV 反算算法

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_jaeckel_iv.py`
  - 测试 `implied_volatility_jaeckel()` 与 `implied_volatility()` 结果误差 < 1e-6
  - 测试 Jäckel 方法在深度 OTM/ITM 期权上的收敛性
  - 测试 Jäckel 方法在低 Vega 区域的稳定性（Vega < 1e-8）
  - 测试 Jäckel 方法收敛速度优于纯 Bisection（迭代次数更少）
  - 测试 `T <= 0` 时返回 0.0
  - 测试 `market_price <= intrinsic` 时返回 `_IV_LOW`
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_jaeckel_iv.py`（新增）

- [ ] 实现 `src/layer3_strategy/bs_pricer.py` 的 `implied_volatility_jaeckel()` 方法
  - 基于 Letts & Shiryaev 实现的 Newton-Raphson 改进算法
  - 核心改进（移植自 py_vollib）：
    - 使用 Jäckel 的初始猜测值公式（基于期权价格特征选择初始 sigma）
    - 自适应步长控制：Vega 过小时自动切换到 Bisection
    - 混合策略：Newton-Raphson 为主，Bisection 为辅（当 NR 步长过大时回退）
  - 保持与 `implied_volatility()` 相同的输入输出接口
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer3_strategy/bs_pricer.py`

#### 2D.4 self_check() 参考值动态化

- [ ] 先编写测试 `tests/test_frankenstein_porting/test_self_check_dynamic.py`
  - 测试 `self_check()` 使用 scipy 解析解作为参考值（非硬编码）
  - 测试 `self_check()` 验证所有一阶 Greeks（delta/gamma/theta/vega/rho）
  - 测试 `self_check()` 验证二阶 Greeks（vanna/charm/vomma）
  - 测试 `self_check()` 验证 Put-Call Parity
  - 测试 `self_check()` 验证 IV 反算一致性
  - 验收条件：所有测试通过（此时应失败）
  - 涉及文件：`tests/test_frankenstein_porting/test_self_check_dynamic.py`（新增）

- [ ] 修改 `src/layer3_strategy/bs_pricer.py` 的 `self_check()` 方法
  - 移除硬编码参考值（如 `8.0213`、`7.8970`）
  - 改用 scipy 解析解作为动态参考值：
    - Call/Put 价格：直接用 `price()` 方法计算，验证 Put-Call Parity
    - IV 反算：用 `price()` 计算理论价格，再用 `implied_volatility()` 反算，验证 `abs(iv - sigma) < 1e-4`
    - Greeks：用有限差分验证解析解，误差 < 1e-4
  - 新增二阶 Greeks 自检
  - 验收条件：上述测试全部通过
  - 涉及文件：`src/layer3_strategy/bs_pricer.py`

---

## 3. 集成测试与回归验证

> **目标**：确保所有移植代码通过原有 320 个测试用例 + 移植专项测试
> **依赖**：第 2 组任务完成

### 3.1 L1 盘口接入集成测试

- [ ] 编写 `tests/test_frankenstein_porting/test_l1_integration.py`
  - 测试 `HummingbotOrderBookTracker` + `OKXWebSocketConnector` + `RedisStateBus` 端到端流程
  - 测试 WebSocket 推送 → `OrderBookDelta` → Redis Pub/Sub → 下游消费完整链路
  - 测试断线重连场景下数据不丢失
  - 测试 `IOKXExchangeAPI` 新增方法不影响原有 REST API 方法
  - 验收条件：所有测试通过
  - 涉及文件：`tests/test_frankenstein_porting/test_l1_integration.py`（新增）

- [ ] 验证 L1 层原有测试不受影响
  - 运行 `pytest tests/ -k "okx_adapter or orderbook"` 确保原有测试全部通过
  - 验收条件：所有原有测试通过，无功能退化
  - 涉及文件：`tests/`

### 3.2 L2 HMM 稳健性集成测试

- [ ] 编写 `tests/test_frankenstein_porting/test_l2_integration.py`
  - 测试 `HMMRandomRestarts.train()` → `LabelSwitchingDetector.detect()` → `HMMModelSerializer.create_artifact()` 完整链路
  - 测试 `HMMModelArtifact` 包含 `label_confidence` 和 `label_switching_report`
  - 测试 `PhysicalLabelMapper.map_labels()` 与 `map_labels_with_confidence()` 一致性
  - 验收条件：所有测试通过
  - 涉及文件：`tests/test_frankenstein_porting/test_l2_integration.py`（新增）

- [ ] 验证 L2 层原有测试不受影响
  - 运行 `pytest tests/test_ml_training/test_hmm_training.py` 确保原有测试全部通过
  - 验收条件：所有原有测试通过，无功能退化
  - 涉及文件：`tests/test_ml_training/test_hmm_training.py`

### 3.3 L5 滚动验证集成测试

- [ ] 编写 `tests/test_frankenstein_porting/test_l5_integration.py`
  - 测试 `ValidationFactory.create(ValidationMode.ROLLING)` → `generate_windows()` 完整链路
  - 测试 `ValidationFactory.create(ValidationMode.PURGED_KFOLD)` → `split()` 完整链路
  - 测试 `ValidationFactory.create(ValidationMode.EXPANDING)` → `generate_windows()` 完整链路
  - 测试所有模式输出的 `WalkForwardWindow` 满足严格隔离约束
  - 测试 `AVVEnv` 使用新验证窗口训练正常完成
  - 验收条件：所有测试通过
  - 涉及文件：`tests/test_frankenstein_porting/test_l5_integration.py`（新增）

- [ ] 验证 L5 层原有测试不受影响
  - 运行 `pytest tests/test_ml_training/test_rl_optimizer.py` 确保原有测试全部通过
  - 验收条件：所有原有测试通过，无功能退化
  - 涉及文件：`tests/test_ml_training/test_rl_optimizer.py`

### 3.4 L3 定价引擎集成测试

- [ ] 编写 `tests/test_frankenstein_porting/test_l3_integration.py`
  - 测试 `greeks_vectorized()` 与标量方法结果一致性（误差 < 1e-6）
  - 测试二阶 Greeks 与有限差分验证（误差 < 1e-4）
  - 测试 `implied_volatility_jaeckel()` 与 `implied_volatility()` 结果一致性
  - 测试 `self_check()` 动态参考值模式通过
  - 测试向量化性能：10000 个期权全 Greeks 计算 < 200ms
  - 验收条件：所有测试通过
  - 涉及文件：`tests/test_frankenstein_porting/test_l3_integration.py`（新增）

- [ ] 验证 L3 层原有测试不受影响
  - 运行 `pytest tests/test_bs_pricer.py` 确保原有 188 行测试全部通过
  - 验收条件：所有原有测试通过，无功能退化
  - 涉及文件：`tests/test_bs_pricer.py`

### 3.5 全量回归测试

- [ ] 运行全量测试套件
  - 执行 `pytest tests/ -v --tb=short` 确保所有 320+ 原有测试通过
  - 执行 `pytest tests/test_frankenstein_porting/ -v` 确保所有移植专项测试通过
  - 验收条件：零测试失败
  - 涉及文件：`tests/`

- [ ] 验证 `RedisStateBus` 向后兼容
  - 测试原有 `"nlp:"`, `"hmm:"`, `"strategy:"`, `"obi:"`, `"rl:"`, `"system:"` 前缀功能正常
  - 测试新增 `"ob:"` 前缀功能正常
  - 验收条件：所有前缀功能正常
  - 涉及文件：`tests/test_frankenstein_porting/test_interface_extensions.py`

---

## 4. 交付验收

> **依赖**：第 3 组任务完成

### 4.1 代码质量检查

- [ ] 运行 `ruff check src/` 确保无 lint 错误
  - 验收条件：零 lint 错误
  - 涉及文件：`src/`

- [ ] 运行 `mypy src/` 确保类型检查通过
  - 验收条件：零类型错误（允许 `# type: ignore` 注释处理第三方库类型缺失）
  - 涉及文件：`src/`

### 4.2 性能基准验证

- [ ] L1 盘口接入性能基准
  - 测试每秒 1000 次盘口更新零丢包
  - 测试 `OrderBookDelta` 发布延迟 < 5ms
  - 验收条件：性能指标达标
  - 涉及文件：`tests/test_frankenstein_porting/test_l1_integration.py`

- [ ] L3 定价引擎性能基准
  - 测试向量化 Greeks 10000 期权 < 200ms
  - 测试 Jäckel IV 反算单次 < 1ms
  - 验收条件：性能指标达标
  - 涉及文件：`tests/test_frankenstein_porting/test_l3_integration.py`

### 4.3 文档与配置更新

- [ ] 更新 `config/settings.yaml` 新增移植相关配置段
  - 新增 `hummingbot_adapter` 配置段（WebSocket URL、心跳间隔、重连策略）
  - 新增 `label_switching_detector` 配置段（一致性阈值）
  - 新增 `purged_kfold` 配置段（默认 `n_splits`、`embargo_days`）
  - 验收条件：配置可正常加载
  - 涉及文件：`config/settings.yaml`

- [ ] 更新 `src/infrastructure/config_loader.py` 新增配置模型
  - 新增 `HummingbotAdapterSettings(BaseModel)` 配置类
  - 新增 `LabelSwitchingSettings(BaseModel)` 配置类
  - 新增 `PurgedKFoldSettings(BaseModel)` 配置类
  - 验收条件：`Settings().hummingbot_adapter` 默认值正确
  - 涉及文件：`src/infrastructure/config_loader.py`

### 4.4 最终验收

- [ ] 执行完整测试套件并通过
  - `pytest tests/ -v --tb=short` 全部通过
  - `pytest tests/test_frankenstein_porting/ -v` 全部通过
  - 验收条件：零测试失败，测试覆盖率 ≥ 90%
  - 涉及文件：`tests/`

- [ ] 确认所有接口缺口已封堵
  - GAP-L1-1 ~ GAP-L1-4：已封堵
  - GAP-L2-1 ~ GAP-L2-4：已封堵
  - GAP-L5-1 ~ GAP-L5-4：已封堵
  - GAP-L3-1 ~ GAP-L3-4：已封堵
  - 验收条件：所有缺口验证通过
  - 涉及文件：`tests/test_frankenstein_porting/`

- [ ] 确认 Frankenstein 移植纪律遵守
  - 最小侵入：所有移植代码通过适配器模式集成，未修改核心 dataclass 字段语义
  - Redis 隔离：所有移植代码的数据输入输出通过 `redis_bus.py`
  - 接口适配器：每个移植库有独立适配器文件
  - 测试闭环：320 原有测试 + 移植专项测试全部通过
  - 验收条件：四项纪律全部满足
  - 涉及文件：全项目