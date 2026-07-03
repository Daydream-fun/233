# **1. 实现模型**

## **1.1 上下文视图**

Real World Hardening 组件作为 AVV 2.0 五层架构的实盘级硬化补丁，在 L1 数据输入层、L4 执行风控层、以及 Testnet 前向测试通道三个关键位置插入三道防线，封堵组合保证金非线性爆炸、Python GIL 事件循环阻塞导致的延迟盲区、以及幽灵流动性导致的回测-实盘滑点偏离三大致命缺陷。

```plantuml
@startuml
skinparam backgroundColor #FEFEFE
skinparam componentStyle rectangle

rectangle "AVV 2.0 五层架构" {
    rectangle "L1 数据输入层\n(增强)" as l1 {
        rectangle "DataIngestor\n(现有)" as ingestor
        rectangle "<<新增>>\nLatencyTelemetry\n延迟遥测" as telemetry #LightBlue
        rectangle "<<新增>>\nLatencyCircuitBreaker\n延迟熔断器" as breaker #LightSalmon
    }
    rectangle "L4 执行风控层\n(增强)" as l4 {
        rectangle "ExecutionEngine\n(现有)" as engine
        rectangle "OBISniperMode\n(现有)" as obi
        rectangle "PeggedSOR\n(现有)" as sor
        rectangle "<<新增>>\nMarginHealthMonitor\n保证金健康度监控" as margin #LightGreen
    }
    rectangle "<<新增>>\nPaperTradingValidator\nTestnet滑点验证" as paper #Plum
    rectangle "L5 RL进化层\n(消费)" as l5
}

cloud "Deribit/OKX\nWebSocket私有频道" as ws_private
cloud "Deribit/OKX\nWebSocket公有频道" as ws_public
cloud "Deribit/OKX\nTestnet" as testnet

ws_private --> margin : maintenance_margin / margin_balance
ws_public --> telemetry : exchange_timestamp (订单簿深度)
telemetry --> breaker : P50/P95/P99 延迟统计
breaker --> l4 : 熔断信号(挂起OBI狙击手)
margin --> l4 : 水位线信号(NORMAL/WARNING/CRITICAL)
paper --> testnet : 提交订单至Testnet
testnet --> paper : actual_fill_price
paper --> l5 : decay_approach_factor微调建议

@enduml
```

**外部系统交互**：

| 外部系统 | 交互方式 | 数据流向 |
|---------|---------|---------|
| Deribit/OKX WebSocket 私有频道 | WSS 订阅 | maintenance_margin / margin_balance → MarginHealthMonitor |
| Deribit/OKX WebSocket 公有频道 | WSS 订阅 | exchange_timestamp → LatencyTelemetry |
| Deribit/OKX Testnet | REST/WebSocket | 订单提交 → Testnet；actual_fill_price → PaperTradingValidator |
| L4 执行风控层 | 内部集成（方法调用/信号注入） | 水位线信号/熔断信号 → ExecutionEngine |
| L5 RL 进化层 | 文件/参数输出 | decay_approach_factor 微调建议 → 量化研究员审查 → L5 |

## **1.2 服务/组件总体架构**

Real World Hardening 引入三个核心组件，各自承担独立职责，以最小侵入方式嵌入现有架构：

```plantuml
@startuml
skinparam backgroundColor #FEFEFE
skinparam componentStyle rectangle

package "Real World Hardening 组件" {
    rectangle "MarginHealthMonitor\n保证金健康度监控 (L4)" as margin {
        note right of margin
            职责：PM穿透 + 三级水位线
            插入点：ExecutionEngine开仓前
            核心操作：margin_utilization_ratio计算
            + 三级阈值判定 + 断线降级
        end note
    }

    rectangle "LatencyTelemetry\n延迟遥测 (L1)" as telemetry {
        note right of telemetry
            职责：Tick-to-Trade延迟采集
            插入点：DataIngestor核心轮询
            核心操作：滑动窗口P50/P95/P99
            + 结构化持久化
        end note
    }

    rectangle "LatencyCircuitBreaker\n延迟熔断器 (L1→L4)" as breaker {
        note right of breaker
            职责：200ms熔断 + 150ms滞后回差
            插入点：OBISniperMode执行判定前
            核心操作：熔断信号注入
            + 不可被RL覆盖
        end note
    }

    rectangle "PaperTradingValidator\nTestnet滑点验证" as paper {
        note right of paper
            职责：Testnet前向测试 + 滑点统计
            插入点：策略执行与L5之间
            核心操作：IV分层滑点统计
            + decay微调建议
        end note
    }
}

rectangle "ExecutionEngine\n(现有)" as engine
rectangle "OBISniperMode\n(现有)" as obi
rectangle "DataIngestor\n(现有)" as ingestor

ws_private --> margin : 保证金数据
margin --> engine : 水位线信号
ingestor --> telemetry : exchange_timestamp
telemetry --> breaker : P95延迟
breaker --> obi : 熔断信号
paper --> l5 : 微调建议

@enduml
```

**三道防线职责分离**：

| 防线 | 组件名 | 所在层 | 插入位置 | 输入 | 输出 | 失败策略 |
|------|--------|--------|---------|------|------|---------|
| 保证金护城河 | `MarginHealthMonitor` | L4 | ExecutionEngine.execute_order() 开仓前 | maintenance_margin, margin_balance | MarginWaterlineSignal | CRITICAL→强制平仓；WARNING→禁止开仓 |
| 延迟熔断 | `LatencyTelemetry` + `LatencyCircuitBreaker` | L1→L4 | DataIngestor核心轮询 + OBISniperMode判定前 | exchange_timestamp, local_timestamp | CircuitBreakerState | P95>200ms→挂起OBI狙击手 |
| Testnet验证 | `PaperTradingValidator` | 独立 | 策略执行与L5之间 | intended_price, actual_fill_price | SlippageReport + 微调建议 | 14天不满不生成建议；异常数据点排除 |

## **1.3 实现设计文档**

### **1.3.1 MarginHealthMonitor — 保证金健康度监控**

**设计思路**：

MarginHealthMonitor 作为 L4 执行风控层的前置守门人，在 `ExecutionEngine.execute_order()` 执行任何开仓操作前强制检查保证金健康度水位线。核心挑战是处理**交易所组合保证金（PM）非线性爆炸**场景——当极端行情导致 Vega/Gamma 剧烈波动时，`maintenance_margin` 可能在 1 秒内增长超过 300%，导致"理论未爆仓、实际被强平"的致命场景。

**实现策略**：

1. **WebSocket 私有频道订阅**：通过 WSS 连接订阅 Deribit/OKX 的私有频道，实时接收 `maintenance_margin` 和 `margin_balance` 字段，使用适配器模式屏蔽两所数据格式差异
2. **资金使用率实时计算**：`margin_utilization_ratio = maintenance_margin / margin_balance`，计算延迟不超过 50ms
3. **三级水位线判定**：NORMAL（< 60%）、WARNING（60%-80%）、CRITICAL（≥ 80%），输出 `MarginWaterlineSignal` 信号
4. **断线降级保护**：WebSocket 断连时使用最近有效值，超过 30 秒升级为 WARNING
5. **PM 爆炸检测**：`maintenance_margin` 1 秒内增长超过 300% 立即设为 CRITICAL
6. **零值保护**：`margin_balance` 为 0 或负数立即设为 CRITICAL

```plantuml
@startuml
start
:接收 WebSocket 私有频道推送\n(maintenance_margin, margin_balance);
if (margin_balance ≤ 0?) then (是)
    :水位线=CRITICAL\n记录ERROR告警;
    stop
endif
:计算 margin_utilization_ratio\n= maintenance_margin / margin_balance;
if (maintenance_margin 1秒内增长>300%?) then (是)
    :水位线=CRITICAL\n标注"PM爆炸检测";
    stop
endif
if (WebSocket断连>30秒?) then (是)
    :水位线升级为WARNING\n标注data_staleness=True;
    stop
endif
if (margin_utilization_ratio ≥ 0.80?) then (是)
    :水位线=CRITICAL;
elseif (margin_utilization_ratio ≥ 0.60?) then (是)
    :水位线=WARNING;
else
    :水位线=NORMAL;
endif
:输出 MarginWaterlineSignal;
:记录结构化遥测日志\n(JSON: timestamp/maintenance_margin/margin_balance/utilization/waterline_level/data_staleness);
stop
@enduml
```

**关键计算伪代码**：

```python
# 资金使用率计算
margin_utilization_ratio = maintenance_margin / margin_balance

# 三级水位线判定
if margin_utilization_ratio >= 0.80:
    waterline = WaterlineLevel.CRITICAL
elif margin_utilization_ratio >= 0.60:
    waterline = WaterlineLevel.WARNING
else:
    waterline = WaterlineLevel.NORMAL

# PM爆炸检测
if (current_maintenance_margin / previous_maintenance_margin) > 3.0:
    waterline = WaterlineLevel.CRITICAL
    # 标注"PM爆炸检测"
```

**插入点**：`ExecutionEngine.execute_order()` 中，`self._obi_sniper.update_orderbook(ob)` 之前，新增 `self._margin_monitor.check_waterline()` 调用。当水位线为 WARNING 时拒绝新开仓；当水位线为 CRITICAL 时触发强制平仓。

**与现有 ExecutionEngine 的集成**：

```plantuml
@startuml
start
:ExecutionEngine.execute_order();
:**MarginHealthMonitor.check_waterline() (新增)**;
if (水位线 == CRITICAL?) then (是)
    :触发强制市价平仓\n优先平仓最大保证金持仓;
    :返回 OrderResult(status="rejected");
    stop
elseif (水位线 == WARNING?) then (是)
    if (操作类型 == 新开仓?) then (是)
        :拒绝新开仓;
        :返回 OrderResult(status="rejected");
        stop
    endif
endif
:原有逻辑:\nOBI计算 + 执行模式判定 + 下单;
stop
@enduml
```

### **1.3.2 LatencyTelemetry + LatencyCircuitBreaker — 延迟遥测与熔断**

**设计思路**：

LatencyTelemetry 在 L1 数据输入层的核心轮询逻辑中埋点，采集 Tick-to-Trade 延迟序列；LatencyCircuitBreaker 消费遥测数据，当 P95 延迟超过 200ms 时强制挂起 OBI 狙击手模式。核心挑战是在**不增加事件循环负担**的前提下实现高精度延迟采集——单次计算耗时不得超过 0.1ms。

**实现策略**：

1. **Tick-to-Trade 延迟埋点**：在 `DataIngestor.fetch_all()` 接收到 WebSocket 推送时，立即计算 `tick_to_trade_latency = local_timestamp - exchange_timestamp`，其中 `local_timestamp` 使用 `time.perf_counter()` 获取
2. **滑动窗口统计**：维护 60 秒滑动时间窗口，使用 `collections.deque` 存储延迟序列，每秒计算 P50/P95/P99
3. **200ms 熔断触发**：P95 > 200ms 时触发熔断信号，强制挂起 OBI 狙击手模式
4. **150ms 滞后回差恢复**：P95 < 150ms 时解除熔断，防止在阈值边界频繁切换
5. **遥测数据持久化**：延迟序列和统计值写入 SQLite（复用现有基础设施），保留 90 天

```plantuml
@startuml
start
:L1核心轮询接收到WebSocket推送;
:提取 exchange_timestamp\n(从推送消息timestamp字段);
:获取 local_timestamp = time.perf_counter();
:计算 tick_to_trade_latency\n= (local - exchange) * 1000 (转ms);
if (tick_to_trade_latency < 0?) then (是，时钟偏移)
    :截断为0ms\n记录WARN告警"时钟偏移";
endif
:将延迟值追加至滑动窗口\n(collections.deque, maxlen=60s容量);
:每秒计算窗口内P50/P95/P99;
:写入遥测持久化存储;
if (P95 > 200ms 且 窗口内数据≥10条?) then (是)
    :LatencyCircuitBreaker触发熔断\nstate=OPEN;
    :记录结构化告警\n(trigger_time/trigger_latency_p95);
    :通知L4挂起OBI狙击手模式;
elseif (P95 < 150ms 且 当前熔断激活?) then (是)
    :LatencyCircuitBreaker解除熔断\nstate=CLOSED;
    :记录结构化告警\n(recover_time/duration);
    :通知L4恢复OBI狙击手模式;
endif
stop
@enduml
```

**关键数据结构伪代码**：

```python
# 滑动窗口实现
from collections import deque

class LatencyTelemetry:
    def __init__(self, window_seconds: int = 60):
        self._window_seconds = window_seconds
        self._samples: deque = deque()  # (timestamp, latency_ms) 元组
        self._last_p95: float = 0.0

    def record(self, latency_ms: float) -> None:
        now = time.time()
        self._samples.append((now, latency_ms))
        self._evict_stale(now)

    def _evict_stale(self, now: float) -> None:
        cutoff = now - self._window_seconds
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.popleft()

    def compute_percentiles(self) -> Tuple[float, float, float]:
        if len(self._samples) < 10:
            return (0.0, 0.0, 0.0)
        latencies = sorted(s[1] for s in self._samples)
        p50 = latencies[int(len(latencies) * 0.50)]
        p95 = latencies[int(len(latencies) * 0.95)]
        p99 = latencies[int(len(latencies) * 0.99)]
        return (p50, p95, p99)
```

**插入点**：

- **LatencyTelemetry 埋点**：`DataIngestor.fetch_all()` 中，在接收到 WebSocket 推送消息后、数据处理前，新增 `self._latency_telemetry.record(tick_to_trade_latency)` 调用
- **LatencyCircuitBreaker 信号注入**：`OBISniperMode.get_execution_mode()` 中，在返回执行模式前，新增熔断状态检查——若熔断激活，强制返回 `ExecutionMode.MAKER`

**与现有 OBISniperMode 的集成**：

```plantuml
@startuml
start
:OBISniperMode.get_execution_mode();
if (LatencyCircuitBreaker.state == OPEN?) then (是)
    :强制返回 ExecutionMode.MAKER\n(仅允许被动Maker限价单);
    stop
endif
:原有逻辑:\ncheck_stale_data() + OBI阈值判定;
stop
@enduml
```

### **1.3.3 PaperTradingValidator — Testnet 滑点验证**

**设计思路**：

PaperTradingValidator 作为 Testnet 前向测试的核心组件，负责接入 Deribit/OKX Testnet 环境，采集真实成交数据，计算滑点偏离度，按 IV 分位数分层统计，并在测试满 14 天后根据挂单衰减踏空率生成 `decay_approach_factor` 微调建议。核心挑战是**Testnet 与生产环境的绝对隔离**——必须通过配置级别的 URL 隔离确保 Testnet 订单不会误发至生产环境。

**实现策略**：

1. **Testnet 环境接入**：使用 Testnet API 密钥认证，所有订单发送至 Testnet URL，通过配置级别的 URL 白名单确保隔离
2. **滑点偏离度实时计算**：`slippage_deviation = (actual_fill_price - intended_price) / intended_price`
3. **IV 分位数分层统计**：按 IV 历史 25/50/75/90 分位数将滑点分为 5 个区间，统计各区间的均值/中位数/最大值
4. **挂单衰减踏空率统计**：`pegged_decay_miss_rate = pegged_miss_count / pegged_total_count`
5. **decay_approach_factor 微调建议**：测试满 14 天且踏空率 > 20% 时生成，微调幅度为当前值的 10%-20%，上限为当前值的 1.5 倍
6. **每日报告输出**：结构化 JSON 报告，包含总订单数、平均滑点、IV 分层分布、踏空率、微调建议

```plantuml
@startuml
start
:接收策略生成节点的 intended_price;
:验证Testnet URL白名单\n(确保非生产环境);
:提交订单至Testnet;
:接收Testnet成交回报\n(actual_fill_price);
:计算 slippage_deviation\n= (actual - intended) / intended;
if (slippage_deviation > 10%?) then (是)
    :标记为"异常数据点"\n排除出统计;
    :记录ERROR告警;
    stop
endif
:按当前IV分位数归类;
:追加至滑点统计序列;
:统计 pegged_decay_miss_rate;
if (测试天数 ≥ 14 且 pegged_decay_miss_rate > 20%?) then (是)
    :计算 decay_approach_factor 微调建议\n(当前值 × 1.10~1.20, 上限1.5倍);
    :输出微调建议供量化研究员审查;
else
    :记录正常，不生成微调建议;
endif
:输出每日滑点偏离度报告\n(JSON格式);
stop
@enduml
```

**关键统计伪代码**：

```python
# IV分位数分层
IV_QUANTILE_BINS = [0, 0.25, 0.50, 0.75, 0.90, 1.00]

def classify_iv_quantile(current_iv: float, iv_history: List[float]) -> str:
    thresholds = [np.quantile(iv_history, q) for q in IV_QUANTILE_BINS[1:-1]]
    if current_iv < thresholds[0]:
        return "Q1_<25"
    elif current_iv < thresholds[1]:
        return "Q2_25-50"
    elif current_iv < thresholds[2]:
        return "Q3_50-75"
    elif current_iv < thresholds[3]:
        return "Q4_75-90"
    else:
        return "Q5_>90"

# decay_approach_factor微调建议
def compute_decay_suggestion(
    current_factor: float,
    miss_rate: float,
    rl_guardrail: float,
) -> float:
    # 微调幅度：10%-20%，与踏空率成正比
    adjustment_ratio = 1.0 + 0.10 + 0.10 * (miss_rate - 0.20) / 0.80
    suggested = current_factor * adjustment_ratio
    # 安全上限：不超过当前值的1.5倍
    suggested = min(suggested, current_factor * 1.5)
    # RL护城河红线
    suggested = min(suggested, rl_guardrail)
    return round(suggested, 4)
```

**插入点**：作为独立组件运行，与 `ExecutionEngine` 并行。策略生成节点输出 `intended_price` 后，`PaperTradingValidator` 同时将订单提交至 Testnet（不影响生产环境执行）。

### **1.3.4 集成方案 — 最小侵入式嵌入 AVV 2.0 五层架构**

**设计原则**：保持 L1/L4/L5 各层现有架构不变，仅在各层内部插入硬化逻辑，通过信号机制跨层通信。

**修改点清单**：

| 修改文件 | 修改类型 | 修改内容 |
|---------|---------|---------|
| `execution_engine.py` | 内部增强 | `execute_order()` 开仓前插入 `MarginHealthMonitor.check_waterline()` 调用 |
| `execution_engine.py` | 构造函数增强 | 初始化 `MarginHealthMonitor` 实例 |
| `obi_sniper.py` | 内部增强 | `get_execution_mode()` 中插入 `LatencyCircuitBreaker` 熔断状态检查 |
| `data_ingestor.py` | 内部增强 | `fetch_all()` 中插入 `LatencyTelemetry.record()` 延迟埋点 |
| `data_ingestor.py` | 构造函数增强 | 初始化 `LatencyTelemetry` 实例 |
| `config_loader.py` | 配置扩展 | 新增 `MarginHealthSettings`、`LatencyTelemetrySettings`、`PaperTradingSettings` 配置类 |
| `risk_control.py` | 模型扩展 | 新增 `MarginWaterlineSignal`、`CircuitBreakerState`、`SlippageReport` 数据类 |
| `paper_trading_validator.py` | 新增文件 | `PaperTradingValidator` 完整实现 |
| `margin_health_monitor.py` | 新增文件 | `MarginHealthMonitor` 完整实现 |
| `latency_telemetry.py` | 新增文件 | `LatencyTelemetry` + `LatencyCircuitBreaker` 完整实现 |

**ExecutionEngine 改造后的执行流**：

```plantuml
@startuml
start
:ExecutionEngine.execute_order();
:**MarginHealthMonitor.check_waterline() (新增)**;
if (水位线 == CRITICAL?) then (是)
    :触发强制市价平仓\n优先平仓最大保证金持仓;
    :返回 OrderResult(status="rejected");
    stop
elseif (水位线 == WARNING 且 操作==新开仓?) then (是)
    :拒绝新开仓;
    :返回 OrderResult(status="rejected");
    stop
endif
:获取订单簿;
:**LatencyCircuitBreaker检查 (新增)**;
if (熔断激活?) then (是)
    :强制ExecutionMode.MAKER\n仅允许被动Maker限价单;
else
    :原有OBI判定逻辑;
endif
:执行下单;
stop
@enduml
```

**DataIngestor 改造后的执行流**：

```plantuml
@startuml
start
:DataIngestor.fetch_all();
:接收WebSocket推送;
:**LatencyTelemetry.record() (新增)**;
:计算tick_to_trade_latency;
:追加至滑动窗口;
:原有数据拉取逻辑;
:返回MarketDataPoint;
stop
@enduml
```

**关键：熔断指令不可被 RL 覆盖**：

`LatencyCircuitBreaker` 的熔断状态通过 `OBISniperMode.get_execution_mode()` 中的硬编码检查实现，该检查位于 RL 参数热加载逻辑之前，确保 RL 无法通过参数修改绕过熔断。

---

# **2. 接口设计**

## **2.1 总体设计**

三个核心组件采用**信号驱动架构**，MarginHealthMonitor 和 LatencyCircuitBreaker 通过同步方法调用注入 L4 执行风控层，PaperTradingValidator 作为独立异步组件运行。所有组件均遵循最小侵入原则，不修改现有接口签名。

```plantuml
@startuml
skinparam backgroundColor #FEFEFE

class MarginHealthMonitor {
    - _adapter: IExchangeMarginAdapter
    - _last_maintenance_margin: float
    - _last_margin_balance: float
    - _last_update_timestamp: float
    - _waterline_normal_threshold: float = 0.60
    - _waterline_warning_threshold: float = 0.80
    - _disconnect_warning_seconds: float = 30.0
    - _pm_explosion_ratio: float = 3.0
    + check_waterline() MarginWaterlineSignal
    + on_margin_update(maintenance_margin: float, margin_balance: float) None
    - _compute_utilization_ratio() float
    - _determine_waterline(ratio: float) WaterlineLevel
    - _check_pm_explosion(current: float, previous: float) bool
    - _check_data_staleness() bool
}

class LatencyTelemetry {
    - _window_seconds: int = 60
    - _samples: deque
    - _last_p50: float = 0.0
    - _last_p95: float = 0.0
    - _last_p99: float = 0.0
    - _persistence_store: LatencyStore
    + record(latency_ms: float) None
    + compute_percentiles() LatencyPercentiles
    + get_p95() float
    - _evict_stale(now: float) None
    - _persist_stats() None
}

class LatencyCircuitBreaker {
    - _trigger_threshold_ms: float = 200.0
    - _recover_threshold_ms: float = 150.0
    - _state: CircuitBreakerState = CLOSED
    - _trigger_time: Optional[float]
    - _trigger_latency_p95: float = 0.0
    - _min_samples_for_trigger: int = 10
    + update(p95_latency: float, sample_count: int) CircuitBreakerState
    + get_state() CircuitBreakerState
    + is_open() bool
    - _trigger(latency_p95: float) None
    - _recover() None
}

class PaperTradingValidator {
    - _testnet_api: ITestnetExchangeAPI
    - _slippage_records: List[SlippageRecord]
    - _pegged_miss_count: int = 0
    - _pegged_total_count: int = 0
    - _test_start_date: Optional[date]
    - _min_test_days: int = 14
    - _miss_rate_threshold: float = 0.20
    - _iv_history: List[float]
    - _current_decay_factor: float
    - _rl_guardrail: float
    + submit_order(intended_price: float, symbol: str, side: OrderSide, quantity: float) None
    + on_fill_report(actual_fill_price: float, order_id: str) None
    + generate_daily_report() SlippageReport
    + compute_decay_suggestion() Optional[DecaySuggestion]
    - _compute_slippage_deviation(intended: float, actual: float) float
    - _classify_iv_quantile(current_iv: float) str
    - _is_test_duration_sufficient() bool
    - _validate_testnet_url(url: str) bool
}

MarginHealthMonitor --> IExchangeMarginAdapter : 消费
MarginHealthMonitor --> MarginWaterlineSignal : 输出
LatencyTelemetry --> LatencyPercentiles : 输出
LatencyCircuitBreaker --> CircuitBreakerState : 输出
PaperTradingValidator --> SlippageReport : 输出
PaperTradingValidator --> DecaySuggestion : 输出

@enduml
```

## **2.2 接口清单**

### **2.2.1 MarginHealthMonitor.check_waterline()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `check_waterline() -> MarginWaterlineSignal` |
| 功能 | 检查当前保证金健康度水位线，返回三级水位线信号 |
| 输入 | 无（使用内部缓存的最新保证金数据） |
| 输出 | `MarginWaterlineSignal`：包含水位线级别、资金使用率、数据延迟状态 |
| 副作用 | 记录结构化遥测日志（JSON 格式） |
| 异常 | 无（所有异常场景降级为 WARNING 或 CRITICAL，不抛异常） |
| 性能约束 | ≤ 50ms |

**业务规则映射**：

| 规则 | 实现方式 |
|------|---------|
| margin_utilization_ratio 计算 | `maintenance_margin / margin_balance` |
| 三级水位线判定 | `< 0.60 → NORMAL`、`0.60-0.80 → WARNING`、`≥ 0.80 → CRITICAL` |
| CRITICAL 强制平仓 | L4 消费信号后执行，优先平仓最大保证金持仓 |
| WARNING 禁止新开仓 | L4 消费信号后拒绝新开仓操作 |
| PM 爆炸检测 | `current / previous > 3.0` → 立即 CRITICAL |
| 零值保护 | `margin_balance ≤ 0` → 立即 CRITICAL |
| 断线降级 | 断连 > 30s → 升级为 WARNING，标注 `data_staleness=True` |
| 水位线优先级高于 RL | L4 先检查水位线再检查 RL 死亡惩罚 |
| 禁止绕过 | `execute_order()` 中硬编码检查，无跳过路径 |

### **2.2.2 MarginHealthMonitor.on_margin_update()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `on_margin_update(maintenance_margin: float, margin_balance: float) -> None` |
| 功能 | 接收交易所 WebSocket 私有频道推送的保证金数据，更新内部缓存 |
| 输入 | `maintenance_margin`：维持保证金（非负浮点数）；`margin_balance`：保证金余额（浮点数） |
| 输出 | 无 |
| 副作用 | 更新内部缓存，触发 PM 爆炸检测 |
| 异常 | `ValueError`：`maintenance_margin` 为负数时抛出 |

### **2.2.3 LatencyTelemetry.record()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `record(latency_ms: float) -> None` |
| 功能 | 记录一次 Tick-to-Trade 延迟采样值，追加至滑动窗口 |
| 输入 | `latency_ms`：Tick-to-Trade 延迟值（非负浮点数，单位 ms） |
| 输出 | 无 |
| 副作用 | 更新滑动窗口，触发过期数据淘汰 |
| 异常 | 无（负值截断为 0ms 并记录 WARN 告警） |
| 性能约束 | ≤ 0.1ms（不得成为事件循环瓶颈） |

**业务规则映射**：

| 规则 | 实现方式 |
|------|---------|
| 滑动窗口 60s | `collections.deque` + 时间戳淘汰 |
| P50/P95/P99 计算 | 排序后取百分位索引值，每秒更新 |
| 负延迟截断 | `max(latency_ms, 0.0)`，记录 WARN"时钟偏移" |
| 遥测持续采集 | 异常时跳过该次计算，不中断流水线 |
| 数据持久化 | 写入 SQLite，保留 90 天 |
| 缺失数据不默认为 0 | 使用最近有效延迟值 |

### **2.2.4 LatencyTelemetry.compute_percentiles()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `compute_percentiles() -> LatencyPercentiles` |
| 功能 | 计算滑动窗口内的 P50/P95/P99 延迟统计值 |
| 输入 | 无 |
| 输出 | `LatencyPercentiles`：包含 p50、p95、p99 延迟值（ms）和样本数量 |
| 异常 | 无 |

### **2.2.5 LatencyCircuitBreaker.update()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `update(p95_latency: float, sample_count: int) -> CircuitBreakerState` |
| 功能 | 根据最新 P95 延迟值更新熔断器状态 |
| 输入 | `p95_latency`：最新 P95 延迟值（ms）；`sample_count`：窗口内样本数量 |
| 输出 | `CircuitBreakerState`：当前熔断器状态（OPEN/CLOSED） |
| 副作用 | 状态变更时记录结构化告警日志 |
| 异常 | 无 |

**业务规则映射**：

| 规则 | 实现方式 |
|------|---------|
| 200ms 熔断触发 | `p95 > 200.0 and sample_count >= 10` → `state = OPEN` |
| 150ms 滞后回差恢复 | `p95 < 150.0 and state == OPEN` → `state = CLOSED` |
| 最小样本数 | `sample_count < 10` 时不触发熔断（避免误判） |
| 熔断期间仅 Maker | L4 消费 `is_open()` 信号后强制 `ExecutionMode.MAKER` |
| 不可被 RL 覆盖 | 熔断检查硬编码在 `get_execution_mode()` 中，RL 无法绕过 |
| 熔断事件告警 | 触发/恢复时记录 `trigger_time/recover_time/trigger_latency_p95/duration` |

### **2.2.6 PaperTradingValidator.submit_order()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `submit_order(intended_price: float, symbol: str, side: OrderSide, quantity: float) -> None` |
| 功能 | 将策略意图订单提交至 Testnet 环境 |
| 输入 | `intended_price`：意图成交价；`symbol`：合约符号；`side`：买卖方向；`quantity`：数量 |
| 输出 | 无 |
| 副作用 | 提交订单至 Testnet，记录意图价格 |
| 异常 | `RuntimeError`：Testnet URL 不在白名单内时抛出 |

### **2.2.7 PaperTradingValidator.on_fill_report()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `on_fill_report(actual_fill_price: float, order_id: str) -> None` |
| 功能 | 处理 Testnet 成交回报，计算滑点偏离度 |
| 输入 | `actual_fill_price`：实际成交均价；`order_id`：订单 ID |
| 输出 | 无 |
| 副作用 | 更新滑点统计序列，更新挂单衰减踏空率 |

### **2.2.8 PaperTradingValidator.generate_daily_report()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `generate_daily_report() -> SlippageReport` |
| 功能 | 生成每日滑点偏离度报告 |
| 输入 | 无 |
| 输出 | `SlippageReport`：包含总订单数、平均滑点、IV 分层分布、踏空率 |
| 异常 | 无 |
| 性能约束 | ≤ 30 秒 |

### **2.2.9 PaperTradingValidator.compute_decay_suggestion()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `compute_decay_suggestion() -> Optional[DecaySuggestion]` |
| 功能 | 计算 `decay_approach_factor` 微调建议 |
| 输入 | 无 |
| 输出 | `DecaySuggestion`：微调建议（测试未满 14 天或踏空率 ≤ 20% 时返回 None） |
| 异常 | 无 |

**业务规则映射**：

| 规则 | 实现方式 |
|------|---------|
| 14 天最短测试期 | `_is_test_duration_sufficient()` 检查 |
| 20% 踏空率触发 | `pegged_decay_miss_rate > 0.20` |
| 微调幅度 10%-20% | `current_factor * (1.10 + 0.10 * normalized_miss_rate)` |
| 安全上限 1.5 倍 | `min(suggested, current_factor * 1.5)` |
| RL 护城河红线 | `min(suggested, rl_guardrail)` |
| 人工确认 | 建议输出至量化研究员，不自动注入 L5 |
| Testnet 隔离 | `_validate_testnet_url()` 白名单检查 |
| 异常数据点排除 | `slippage_deviation > 10%` 标记排除 |
| 极端 IV 告警 | `IV > Q90 且 slippage > 2%` → ERROR 告警 |

---

# **4. 数据模型**

## **4.1 设计目标**

1. **类型安全**：所有数据模型使用 `@dataclass(frozen=True)` 定义，字段类型明确，禁止 `Any`
2. **与现有模型兼容**：`OBIMetrics`、`OrderResult`、`ExecutionMode` 等现有模型保持不变，仅新增硬化相关模型
3. **可序列化**：所有信号和报告模型支持 JSON 结构化日志输出
4. **最小侵入**：不修改现有 `risk_control.py`、`enums.py` 中的任何已有数据类
5. **枚举强约束**：水位线级别、熔断器状态使用 `Enum` 定义，禁止字符串魔法值

## **4.2 模型实现**

### **4.2.1 WaterlineLevel — 水位线级别枚举**

```python
from enum import Enum

class WaterlineLevel(str, Enum):
    """保证金健康度水位线级别"""
    NORMAL = "NORMAL"      # margin_utilization_ratio < 0.60
    WARNING = "WARNING"    # 0.60 ≤ margin_utilization_ratio < 0.80
    CRITICAL = "CRITICAL"  # margin_utilization_ratio ≥ 0.80
```

### **4.2.2 CircuitBreakerState — 熔断器状态枚举**

```python
class CircuitBreakerState(str, Enum):
    """延迟熔断器状态"""
    CLOSED = "CLOSED"  # 熔断关闭，正常交易
    OPEN = "OPEN"      # 熔断激活，仅允许 Maker 限价单
```

### **4.2.3 MarginWaterlineSignal — 保证金健康度水位线信号**

```python
from dataclasses import dataclass
from typing import Optional

@dataclass(frozen=True)
class MarginWaterlineSignal:
    """保证金健康度水位线信号"""
    timestamp: float                           # 信号生成时间戳
    maintenance_margin: float                  # 维持保证金 (USD)
    margin_balance: float                      # 保证金余额 (USD)
    margin_utilization_ratio: float            # 资金使用率 [0.0, +∞)
    waterline_level: WaterlineLevel            # 水位线级别
    data_staleness: bool = False               # 数据延迟标记
    pm_explosion_detected: bool = False        # PM爆炸检测标记
    disconnect_seconds: float = 0.0            # WebSocket断连秒数
```

### **4.2.4 LatencyPercentiles — 延迟百分位统计**

```python
@dataclass(frozen=True)
class LatencyPercentiles:
    """Tick-to-Trade 延迟百分位统计"""
    timestamp: float            # 统计计算时间戳
    p50_ms: float               # P50 延迟 (ms)
    p95_ms: float               # P95 延迟 (ms)
    p99_ms: float               # P99 延迟 (ms)
    sample_count: int           # 窗口内样本数量
    window_seconds: int = 60    # 滑动窗口大小 (秒)
```

### **4.2.5 CircuitBreakerAlert — 熔断事件告警**

```python
@dataclass(frozen=True)
class CircuitBreakerAlert:
    """延迟熔断器事件告警"""
    state: CircuitBreakerState             # 当前熔断器状态
    trigger_time: Optional[float] = None   # 触发时间 (UNIX时间戳)
    recover_time: Optional[float] = None   # 恢复时间 (UNIX时间戳)
    trigger_latency_p95: float = 0.0       # 触发时 P95 延迟值 (ms)
    duration_seconds: float = 0.0          # 熔断持续时间 (秒)
```

### **4.2.6 SlippageRecord — 单笔滑点记录**

```python
@dataclass(frozen=True)
class SlippageRecord:
    """单笔 Testnet 滑点记录"""
    timestamp: float                    # 成交时间戳
    symbol: str                         # 合约符号
    side: str                           # 买卖方向
    intended_price: float               # 意图成交价
    actual_fill_price: float            # 实际成交均价
    slippage_deviation: float           # 滑点偏离度
    iv_quantile_bucket: str             # IV分位数区间 (Q1_<25 / Q2_25-50 / Q3_50-75 / Q4_75-90 / Q5_>90)
    is_pegged_order: bool               # 是否为Pegged SOR订单
    is_anomaly: bool = False            # 是否为异常数据点 (slippage > 10%)
```

### **4.2.7 IVQuantileSlippageStats — IV 分位数分层滑点统计**

```python
from typing import Tuple

@dataclass(frozen=True)
class IVQuantileSlippageStats:
    """IV分位数区间滑点统计"""
    bucket: str                     # 区间标识
    count: int                      # 成交笔数
    mean_deviation: float           # 平均滑点偏离度
    median_deviation: float         # 中位数滑点偏离度
    max_deviation: float            # 最大滑点偏离度
    is_high_risk: bool = False      # 是否为高风险区 (IV>Q90 且 mean>2%)
```

### **4.2.8 SlippageReport — 每日滑点偏离度报告**

```python
@dataclass(frozen=True)
class SlippageReport:
    """每日滑点偏离度报告"""
    report_date: str                                    # 报告日期 (YYYY-MM-DD)
    total_orders: int                                   # 总订单数
    total_fills: int                                    # 总成交数
    avg_slippage_deviation: float                       # 平均滑点偏离度
    iv_quantile_stats: Tuple[IVQuantileSlippageStats, ...]  # IV分位数分层统计
    pegged_decay_miss_rate: float                       # 挂单衰减踏空率
    pegged_miss_count: int                              # Pegged踏空次数
    pegged_total_count: int                             # Pegged总次数
    anomaly_count: int = 0                              # 异常数据点数量
    decay_suggestion: Optional['DecaySuggestion'] = None  # 微调建议（可能为None）
```

### **4.2.9 DecaySuggestion — decay_approach_factor 微调建议**

```python
@dataclass(frozen=True)
class DecaySuggestion:
    """decay_approach_factor 微调建议"""
    current_factor: float               # 当前 decay_approach_factor 值
    suggested_factor: float             # 建议值
    adjustment_ratio: float             # 调整比例 (如 1.15 表示增大 15%)
    pegged_decay_miss_rate: float       # 触发微调的踏空率
    test_duration_days: int             # 测试已持续天数
    requires_manual_approval: bool = True  # 是否需要人工确认
```

### **4.2.10 配置模型扩展**

在现有 `config_loader.py` 的 `Settings` 中新增以下配置类：

```python
class MarginHealthSettings(BaseModel):
    """保证金健康度监控配置"""
    waterline_normal_threshold: float = 0.60       # NORMAL水位线阈值
    waterline_warning_threshold: float = 0.80      # WARNING水位线阈值
    disconnect_warning_seconds: float = 30.0       # 断线升级WARNING秒数
    pm_explosion_ratio: float = 3.0                # PM爆炸检测比率
    margin_update_timeout_seconds: float = 5.0     # 保证金数据更新超时


class LatencyTelemetrySettings(BaseModel):
    """延迟遥测与熔断配置"""
    window_seconds: int = 60                       # 滑动窗口大小 (秒)
    circuit_breaker_trigger_ms: float = 200.0      # 熔断触发阈值 (ms)
    circuit_breaker_recover_ms: float = 150.0       # 熔断恢复阈值 (ms)
    min_samples_for_trigger: int = 10              # 最小触发样本数
    persistence_retention_days: int = 90            # 遥测数据保留天数


class PaperTradingSettings(BaseModel):
    """Testnet滑点验证配置"""
    min_test_days: int = 14                        # 最短前向测试天数
    miss_rate_threshold: float = 0.20              # 踏空率微调触发阈值
    decay_adjustment_min_ratio: float = 1.10       # 微调最小比例
    decay_adjustment_max_ratio: float = 1.20       # 微调最大比例
    decay_safety_cap_ratio: float = 1.50           # 微调安全上限比例
    anomaly_slippage_threshold: float = 0.10       # 异常滑点阈值 (10%)
    extreme_iv_slippage_threshold: float = 0.02    # 极端IV滑点阈值 (2%)
    testnet_reconnect_interval_seconds: int = 300  # Testnet重连间隔 (秒)
    testnet_max_reconnect_hours: int = 1           # Testnet最大重连时间 (小时)
```

在 `Settings` 类中新增字段：

```python
class Settings(BaseModel):
    # ... 现有字段保持不变 ...

    # 新增字段
    margin_health: MarginHealthSettings = Field(default_factory=MarginHealthSettings)
    latency_telemetry: LatencyTelemetrySettings = Field(default_factory=LatencyTelemetrySettings)
    paper_trading: PaperTradingSettings = Field(default_factory=PaperTradingSettings)
```

### **4.2.11 适配器接口 — IExchangeMarginAdapter**

```python
from typing import Protocol, runtime_checkable

@runtime_checkable
class IExchangeMarginAdapter(Protocol):
    """交易所保证金数据适配器接口（Deribit/OKX 双交易所兼容）"""

    async def subscribe_margin_channel(self) -> None:
        """订阅 WebSocket 私有频道保证金数据"""
        ...

    async def get_maintenance_margin(self) -> float:
        """获取最新维持保证金 (USD)"""
        ...

    async def get_margin_balance(self) -> float:
        """获取最新保证金余额 (USD)"""
        ...

    def get_last_update_timestamp(self) -> float:
        """获取最近一次保证金数据更新时间戳"""
        ...

    def is_connected(self) -> bool:
        """WebSocket 私有频道是否连接"""
        ...
```

### **4.2.12 适配器接口 — ITestnetExchangeAPI**

```python
@runtime_checkable
class ITestnetExchangeAPI(Protocol):
    """Testnet 交易所 API 接口"""

    async def submit_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        price: Optional[float],
    ) -> str:
        """提交订单至 Testnet，返回订单 ID"""
        ...

    async def get_fill_report(self, order_id: str) -> Optional[float]:
        """获取 Testnet 成交回报，返回实际成交均价"""
        ...

    def get_testnet_url(self) -> str:
        """获取当前 Testnet URL（用于白名单验证）"""
        ...
```

### **4.2.13 现有模型不变性声明**

以下现有数据类**不做任何修改**：

| 数据类 | 文件 | 说明 |
|--------|------|------|
| `OBIMetrics` | `risk_control.py` | OBI 指标，字段不变 |
| `RiskControlParams` | `risk_control.py` | 风控参数，字段不变 |
| `OrderResult` | `position_order.py` | 订单结果，字段不变 |
| `ExecutionMode` | `enums.py` | 执行模式枚举，值不变 |
| `OrderSide` | `enums.py` | 买卖方向枚举，值不变 |
| `OrderBookData` | `market_data.py` | 订单簿数据，字段不变 |
| `MarketDataPoint` | `market_data.py` | 市场数据点，字段不变 |
| `Settings` | `config_loader.py` | 配置类，仅新增字段（向后兼容） |