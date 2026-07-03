# AVV 3.0 — Algorithmic Volatility Vault 项目完整技术文档

> 版本：3.0.0 | 最后更新：2026-07-03 | 测试：833 passed | Docker：4容器 healthy

---

## 一、项目概述

AVV（Algorithmic Volatility Vault）是一个面向加密货币期权市场的**全栈量化交易系统**，采用五层架构设计，从数据采集到策略进化形成完整闭环。系统以 OKX 交易所为主要数据源和执行通道，通过隐马尔可夫模型（HMM）识别市场状态，基于 Black-Scholes 模型进行期权定价，由执行管理系统（EMS）完成智能下单与风控，并通过强化学习（PPO）持续优化策略参数。

### 核心定位

- **产品形态**：填入 API Key 即可生产运行的完整量化交易终端
- **部署方式**：Docker Compose 四容器编排（Redis + Trading Engine + API Gateway + Frontend）
- **目标用户**：加密货币期权量化交易员 / 算法交易团队
- **技术栈**：Python 3.11 + FastAPI + React 18 + TypeScript + Redis + Docker

---

## 二、整体架构

### 2.1 五层架构总览

```
┌─────────────────────────────────────────────────────────────┐
│                    L5 进化层 (Evolution)                      │
│  RLOptimizer · BacktestEngine · ParameterMoat · EMAUpdater  │
├─────────────────────────────────────────────────────────────┤
│                    L4 执行层 (Execution)                      │
│  ExecutionEngineV2 · PeggedSOR · OBISniper · DoomHedge     │
│  MarginPreChecker · MMPStatusGuard · FlashCrashDetector     │
│  LossCircuitBreaker · RollExecutor · ThetaGammaCut          │
├─────────────────────────────────────────────────────────────┤
│                    L3 策略层 (Strategy)                       │
│  BlackScholesPricer · IVDeltaMapper · IntentGenerator       │
│  OptionAssembler · SkewAdaptive · SandboxBacktester         │
├─────────────────────────────────────────────────────────────┤
│                    L2 状态估计层 (HMM)                        │
│  HMMEngine · FeatureEngineer · BayesianPrior · RegimeDecider│
├─────────────────────────────────────────────────────────────┤
│                    L1 数据输入层 (Ingestion)                  │
│  OKXAdapter · OKXWSConnector · DataIngestor · MacroDataClient│
│  DataQualityValidator · DataBackfiller · NLPBridge          │
└─────────────────────────────────────────────────────────────┘
         │                    │                    │
    ┌────┴────┐        ┌─────┴─────┐       ┌─────┴─────┐
    │  Redis  │        │API Gateway│       │ Frontend  │
    │  Bus    │        │  (BFF)    │       │ (React)   │
    └─────────┘        └───────────┘       └───────────┘
```

### 2.2 容器化部署架构

```
┌──────────────────────────────────────────────────┐
│                 avv_network (bridge)               │
│                                                    │
│  ┌──────────┐  ┌──────────────┐  ┌─────────────┐ │
│  │  redis   │  │trading_engine│  │ api_gateway  │ │
│  │ :6379    │  │  (main.py)   │  │  :8000       │ │
│  │ 7-alpine │  │  L1→L5 全链路│  │  FastAPI BFF │ │
│  └──────────┘  └──────────────┘  └──────┬───────┘ │
│                                         │          │
│  ┌──────────────┐                       │          │
│  │  frontend    │◄──────────────────────┘          │
│  │  :80→3000    │  Nginx反向代理 /api/v1 + /ws     │
│  │  React+TS    │                                  │
│  └──────────────┘                                  │
└──────────────────────────────────────────────────────┘
```

### 2.3 数据流

```
OKX REST/WS → L1 DataIngestor → Redis Bus → L2 HMMEngine → L3 BSPricer → L4 ExecEngine → OKX Order
                                    ↓              ↓              ↓              ↓
                              Redis State    Redis State    Redis State    Redis State
                                    ↓              ↓              ↓              ↓
                              API Gateway ←─── Redis psubscribe ──────────────────→
                                    ↓
                              Frontend WS/REST
```

### 2.4 模块间依赖关系

| 依赖方 | 被依赖方 | 交互方式 |
|--------|----------|----------|
| L2 HMM | L1 DataIngestor | Redis Bus 订阅市场数据 |
| L3 Strategy | L2 HMM | Redis Bus 读取 regime 状态 |
| L3 Strategy | L1 OKXAdapter | 直接调用获取期权链 |
| L4 Execution | L3 Strategy | Redis Bus 读取交易意图 |
| L4 Execution | L1 OKXAdapter | 直接调用下单/查仓 |
| L5 Evolution | L2-L4 | Redis Bus 读取全量状态 + 参数热加载 |
| API Gateway | Redis Bus | psubscribe 全频道 + REST 读取 |
| Frontend | API Gateway | REST + WebSocket |
| Trading Engine | Redis | Redis Bus 状态读写 |
| API Gateway | Trading Engine | 仅通过 Redis 交互，零代码导入 |

---

## 三、项目目录结构与文件详解

### 3.1 根目录

| 文件 | 功能说明 |
|------|----------|
| `.dockerignore` | Docker 构建排除规则，排除 `__pycache__`、`.git`、`node_modules`、`data/` 等 |
| `.env.example` | 环境变量模板，定义 `AVV_LOG_LEVEL`、`AVV_SANDBOX_MODE`、`AVV_ADMIN_PASSWORD` |
| `docker-compose.yml` | Docker Compose 编排文件，定义 4 个服务（redis/trading_engine/api_gateway/frontend），avv_network bridge 通信，restart: always，healthcheck |
| `Dockerfile` | 旧版 Dockerfile（已被 `Dockerfile.backend` 替代，保留作参考） |
| `Dockerfile.backend` | 后端多阶段构建镜像：builder 阶段安装依赖（含 polars），runtime 阶段复制安装产物，基于 python:3.11-slim |
| `nginx.conf` | 前端 Nginx 配置：upstream api_gateway:8000，`/api/v1/` 和 `/ws` 反向代理，静态资源缓存 30 天 |
| `pyproject.toml` | Python 项目元数据，定义 pytest 配置（asyncio_mode=auto） |
| `redis.zip` | Redis for Windows 压缩包（已被 Docker redis:7-alpine 替代） |
| `requirements.txt` | Python 依赖清单：fastapi, uvicorn, redis, ccxt, hmmlearn, gymnasium, stable-baselines3, polars, pydantic 等 |
| `start-backend.cmd` | Windows 本地启动脚本（启动 Redis + Trading Engine + API Gateway），已被 Docker 替代但保留作备用 |
| `start-dev.cmd` | Windows 开发环境启动脚本 |
| `train_gpu.py` | GPU 加速 RL 训练入口脚本，支持 CUDA 12.8 + RTX 5060 Ti (Blackwell sm_120) |

### 3.2 `config/` — 配置文件目录

| 文件 | 功能说明 |
|------|----------|
| `settings.yaml` | 系统主配置文件：Redis 连接参数、交易所配置（sandbox_mode）、风控阈值（max_margin_ratio=0.15, max_delta=0.3）、HMM 参数、L4 执行参数 |
| `rl_params.json` | RL 训练参数：hmm_smoothing_coefficient、kama_efficiency_sensitivity、iv_delta_slope、soft_update_tau、prior_strength_alpha 等 |
| `ml_training/env_config.yaml` | ML 训练环境配置 |
| `ml_training/hmm_config.yaml` | HMM 训练超参数：n_components=4（bull_trend/chop/panic/bubble）、covariance_type、n_iter |
| `ml_training/ppo_config.yaml` | PPO 训练超参数：learning_rate、n_steps、batch_size、ent_coef |
| `ml_training/settings.yaml` | ML 训练专用设置 |

### 3.3 `data/` — 数据目录

| 文件 | 功能说明 |
|------|----------|
| `avv2.db` | SQLite 持久化数据库（PersistenceStore），存储历史交易记录、参数快照 |
| `avv2.db-shm` / `avv2.db-wal` | SQLite WAL 模式共享内存和预写日志文件 |
| `historical/macro/DGS10.csv` | 美国 10 年期国债收益率历史数据 |
| `historical/macro/FundingRate_OI.csv` | 加密货币资金费率和持仓量历史数据 |
| `historical/macro/SPX.csv` | S&P 500 指数历史数据 |
| `historical/macro/VIX.csv` | VIX 波动率指数历史数据 |
| `models/hmm_trained_etl.pkl` | ETL 管线训练的 HMM 模型序列化文件 |
| `models/hmm_trained_synthetic.pkl` | 合成数据训练的 HMM 模型序列化文件 |
| `models/rl/ppo_window_0.zip` | PPO 强化学习模型权重 |
| `models/rl/training_report.pkl` | RL 训练报告（奖励曲线、参数变更记录） |

### 3.4 `redis/` — Redis for Windows（本地备用）

| 文件 | 功能说明 |
|------|----------|
| `redis-server.exe` | Redis 服务端可执行文件（Windows 版本，Docker 部署时不需要） |
| `redis-cli.exe` | Redis 命令行客户端 |
| `redis-benchmark.exe` | Redis 性能基准测试工具 |
| `redis-check-aof.exe` / `redis-check-rdb.exe` | AOF/RDB 持久化文件检查工具 |
| `redis.windows.conf` | Redis Windows 配置文件 |
| `redis.windows-service.conf` | Redis Windows 服务模式配置文件 |
| `EventLog.dll` | Windows 事件日志 DLL |
| `00-RELEASENOTES` / `README.txt` / `RELEASENOTES.txt` | 版本说明文档 |

### 3.5 `scripts/` — 运维脚本目录

| 文件 | 功能说明 |
|------|----------|
| `docker_e2e_smoke.py` | Docker E2E 冒烟测试脚本：34 项测试覆盖容器健康、Redis 读写、API 端点、JWT 认证、WebSocket、Nginx 代理 |
| `backtest.py` | 回测执行脚本，加载历史数据和模型进行策略回测 |
| `deploy.sh` | Linux 部署脚本 |
| `start.py` | Python 启动入口（非 Docker 方式） |
| `train_hmm.py` | HMM 模型训练脚本 |

### 3.6 `secrets/` — 密钥目录

| 文件 | 功能说明 |
|------|----------|
| `jwt.secret` | JWT 签名密钥（AuthService 使用） |
| `master.key` | SecretStore 主加密密钥（AES-256-GCM 加密 API Key 等敏感数据） |

### 3.7 `src/` — 后端核心源码

#### 3.7.1 `src/main.py` — 编排器入口

AVV2Orchestrator 是整个系统的核心编排器，负责：

- 按序启动 L1→L5 五层模块
- 管理 Redis Bus 连接和频道订阅
- L4 守护进程（`_l4_daemon_entry`）：独立进程运行 ExecutionEngineV2
- L4 看门狗（`_l4_watchdog_entry`）：监控 L4 守护进程存活，超时自动重启
- 配置热加载闭环：监听 `rl:params` Redis key 变更，触发 EMA 软更新
- 优雅关闭：kill-switch 信号触发 L5→L4→L3→L2→L1 逆序关闭

#### 3.7.2 `src/infrastructure/` — 基础设施层

| 文件 | 功能说明 |
|------|----------|
| `api_gateway.py` | FastAPI BFF 层（917 行）：28+ REST 端点 + WebSocket 转发 + JWT 认证 + 限流 + Prometheus 指标。关键端点：`/auth/login`、`/hmm/state`、`/greeks`、`/option-chain`、`/risk`、`/positions`、`/config/*`、`/strategy/*`、`/audit/*`、`/kill-switch`、`/start`。通过 `redis.asyncio` 的 `psubscribe` 实时推送状态变更到前端 WS |
| `auth.py` | JWT 认证服务：HS256 签名、access_token（24h）+ refresh_token（7d）、role 字段（admin/viewer）、密码哈希（bcrypt）、强制改密检查 |
| `secret_store.py` | 加密密钥存储：`EncryptedFileStore`（AES-256-GCM 加密文件存储）+ `EnvSecretStore`（环境变量存储）。管理 OKX API Key/Secret/Passphrase |
| `crypto_utils.py` | 加密工具类：AES-256-GCM 加密/解密、密钥生成、加密文件读写 |
| `redis_bus.py` | Redis 状态总线：`RedisStateBus` 封装 publish/subscribe/psubscribe/set/get，内置 `_InMemoryFallback` 在 Redis 不可用时降级为内存字典 |
| `persistence.py` | 持化存储：基于 Polars 的原子写入（tempfile + os.replace）、Schema 校验、历史数据查询 |
| `config_loader.py` | 配置加载器：YAML 配置文件解析、环境变量覆盖、配置热重载 |
| `metrics.py` | 指标注册表：`MetricsRegistry` 实现 Prometheus 兼容的计数器/仪表/直方图，`/metrics` 端点暴露 |
| `health_check.py` | 健康检查：`/health` 端点返回 Redis 连接状态 + 各模块健康状态 |
| `startup_self_test.py` | 启动自检：检查 Redis 连接、配置完整性、密钥状态、模块依赖，返回 `all_passed`/`degraded_mode` |
| `audit_logger.py` | 审计日志：记录所有关键操作（登录、下单、参数变更、kill-switch），支持查询和导出 |
| `alert_deduplicator.py` | 告警去重：基于时间窗口的告警去重，防止同一告警在短时间内重复触发 |
| `alert_rules.py` | 告警规则引擎：定义阈值告警（保证金率、回撤、延迟）和复合告警条件 |
| `l4_watchdog.py` | L4 看门狗：监控 L4 守护进程心跳，超时触发重启，max_restarts 超限触发 kill-switch |
| `memory_monitor.py` | 内存监控：定期检查进程内存使用，超阈值触发 L5 停止或系统降级 |
| `event_bus.py` | 事件总线：进程内事件发布/订阅，解耦模块间同步调用 |

#### 3.7.3 `src/layer1_ingestion/` — L1 数据输入层

| 文件 | 功能说明 |
|------|----------|
| `okx_adapter.py` | OKX 交易所适配器（888 行）：REST API 封装（ccxt_async）、HMAC-SHA256 签名、速率限制（20req/2s）、账户配置查询、下单/撤单/查仓、API Key 验证。支持明文凭证（`api_key/secret/passphrase`）和加密凭证（`encrypted_*/encryption_key`）两种构造方式 |
| `okx_ws_connector.py` | OKX WebSocket 连接器：公共频道（books5/trade/ticker）和私有频道（account/order）订阅，自动重连，心跳保活，消息解析和回调分发 |
| `okx_error_classifier.py` | OKX 错误码分类器：将 OKX API 错误码映射为可操作类别（RATE_LIMITED/AUTH_FAILED/INSUFFICIENT_MARGIN/SYSTEM_ERROR 等），指导重试策略 |
| `data_ingestor.py` | 数据采集编排器：协调 OKXAdapter + WSConnector + MacroDataClient，定时拉取多源数据，写入 Redis Bus |
| `macro_data_client.py` | 宏观数据客户端：获取 VIX/DGS10/SPX/FundingRate 等宏观指标，支持 yfinance 和本地 CSV 回退 |
| `data_quality_validator.py` | 数据质量验证：检测缺失值、异常值、时间跳跃、价格偏离，输出质量评分和修复建议 |
| `data_backfiller.py` | 数据回填器：检测数据缺口，自动从历史源回填缺失数据点 |
| `data_validator.py` | 基础数据校验：Pydantic 模型验证，确保 MarketDataPoint 字段完整性和类型正确性 |
| `ws_connector.py` | WebSocket 基类：定义 WS 连接/断开/重连/心跳的抽象接口 |
| `deribit_ws_connector.py` | Deribit WebSocket 连接器：Frankenstein 移植，支持 Deribit 期权数据订阅 |
| `hummingbot_adapter.py` | Hummingbot 适配器：Frankenstein 移植，桥接 Hummingbot 流动性管理接口 |
| `nlp_bridge.py` | NLP 桥接器：将文本情绪分析结果注入市场状态（预留接口） |
| `text_crawler.py` | 文本爬虫：爬取新闻/社交媒体文本，提取情绪指标（预留接口） |

#### 3.7.4 `src/layer2_hmm/` — L2 状态估计层

| 文件 | 功能说明 |
|------|----------|
| `hmm_engine.py` | HMM 核心引擎：4 状态隐马尔可夫模型（bull_trend/chop/panic/bubble），GaussianHMM 训练与推理，Viterbi 解码当前 regime，输出状态概率分布 |
| `feature_engineer.py` | 特征工程：从原始 OHLCV 数据提取 HMM 输入特征——对数收益率、已实现波动率、KAMA 效率比、成交量 Z-Score、IV Rank |
| `bayesian_prior.py` | 贝叶斯先验：为 HMM 转移矩阵和均值设置 Dirichlet/Normal 先验，防止过拟合，支持 regime 先验强度调节 |
| `regime_decider.py` | 状态决策器：基于 HMM 后验概率 + 置信度阈值确定当前 regime，处理低置信度时的"维持上一状态"逻辑 |

#### 3.7.5 `src/layer3_strategy/` — L3 策略定价层

| 文件 | 功能说明 |
|------|----------|
| `bs_pricer.py` | Black-Scholes 定价器：欧式期权理论价格计算、Greeks（Delta/Gamma/Theta/Vega/Rho）解析解、IV 反算（Newton-Raphson，精度 <1e-4） |
| `iv_delta_mapper.py` | IV-Delta 映射：构建 IV Smile 曲线，根据 Delta 值插值对应 IV，支持 skew 自适应调整 |
| `intent_generator.py` | 交易意图生成器：根据 HMM regime + IV Rank + 风控约束，生成具体交易意图（垂直价差/日历价差/铁鹰/裸卖等） |
| `option_assembler.py` | 期权组合装配器：将交易意图拆解为具体腿（leg），计算组合 Greeks、保证金需求、最大盈亏 |
| `skew_adaptive.py` | 偏斜自适应：根据当前 IV Skew 状态动态调整策略参数，skew 极端时降低仓位 |
| `sandbox_backtester.py` | 沙盒回测器：在模拟环境中验证交易意图的预期收益，不触碰真实交易所 |

#### 3.7.6 `src/layer4_execution/` — L4 执行风控层

| 文件 | 功能说明 |
|------|----------|
| `execution_engine.py` | 执行引擎 V2：核心下单路由器，协调 SOR/MarginChecker/MMPGuard/OBISniper 等子模块，支持 Maker/Taker 模式，三重预检（保证金+MMP+风控） |
| `exchange_base.py` | 交易所抽象基类：定义 `place_order/cancel_order/get_positions/get_balance` 等接口，`DryRunExchange` 实现模拟交易 |
| `pegged_sor.py` | Pegged SOR（智能订单路由）：Maker 模式挂单等待成交，超时回退 Taker，最小化滑点 |
| `obi_sniper.py` | OBI 狙击手：监控 Order Book Imbalance，在 OBI 极端时快速 Taker 成交 |
| `doom_hedge.py` | Doom Hedge（末日对冲）：检测到极端风险时自动对冲 Delta，防止账户爆仓 |
| `theta_gamma_cut.py` | Theta-Gamma 切割：到期前自动平仓短 Gamma 头寸，防止 Gamma 挤压 |
| `theta_gamma_daemon.py` | Theta-Gamma 守护进程：后台定时扫描持仓，触发 ThetaGammaCut |
| `margin_pre_checker.py` | 保证金预检器：下单前计算预估保证金需求，超过 max_margin_ratio(15%) 拒绝下单 |
| `mmp_status_guard.py` | MMP 状态守卫：检查 OKX MMP（做市商保护）是否冻结，冻结时阻止新单 |
| `flash_crash_detector.py` | 闪崩检测器：监控价格急跌（5%/60s），触发保护期（300s）暂停交易 |
| `loss_circuit_breaker.py` | 亏损熔断器：累计亏损超过阈值时触发熔断，暂停所有交易 |
| `order_status_synchronizer.py` | 订单状态同步器：定期从交易所拉取订单状态，修正本地缓存偏差 |
| `position_tracker.py` | 持仓追踪器：实时跟踪净 Delta、保证金率、未实现盈亏 |
| `roll_executor.py` | Roll 执行器：到期合约自动展期，平旧仓开新仓 |
| `greeks_provider.py` | Greeks 提供者：从 OKX 期权链数据计算实时 Greeks，通过 Redis Bus 推送 |
| `l4_heartbeat_publisher.py` | L4 心跳发布器：定期向 Redis 发布心跳信号，供 L4Watchdog 监控 |

#### 3.7.7 `src/layer5_evolution/` — L5 进化层

| 文件 | 功能说明 |
|------|----------|
| `rl_optimizer.py` | RL 优化器：基于 Stable-Baselines3 PPO 算法，自定义 AVVEnv 环境（8%回撤死亡惩罚 -100、Sortino 奖励非 Sharpe、双倍 Taker 手续费、滑点注入、动作裁剪） |
| `backtest_engine.py` | 回测引擎：加载历史数据，模拟交易执行，计算绩效指标（Sharpe/Sortino/MaxDD/WinRate） |
| `parameter_moat.py` | 参数护城河：硬限制参数边界（max_margin_ratio≤0.15, max_delta_abs≤0.3），截断越界值，防止 RL 输出危险参数 |
| `ema_soft_updater.py` | EMA 软更新器：使用指数移动平均平滑参数变更（tau=0.1），避免参数突变导致系统不稳定 |
| `param_hot_loader.py` | 参数热加载器：监听 `rl:params` Redis key 变更，触发 EMA 软更新闭环 |

#### 3.7.8 `src/models/` — 数据模型层

| 文件 | 功能说明 |
|------|----------|
| `enums.py` | 枚举定义：Regime（bull_trend/chop/panic/bubble）、OrderSide、OrderType、ServiceStatus、AlertLevel、KernelStatus |
| `market_data.py` | 市场数据模型：`MarketDataPoint`（price/bid/ask/volume/timestamp），Pydantic BaseModel 带 value>1e-10 校验 |
| `hmm_state.py` | HMM 状态模型：`HmmState`（probabilities/current_regime/confidence/timestamp） |
| `position_order.py` | 持仓与订单模型：`Position`（instrument/side/size/entry_price/unrealized_pnl）、`Order`（id/side/price/quantity/status） |
| `risk_control.py` | 风控模型：`RiskState`（margin_ratio/net_delta/max_margin_ratio/max_delta） |
| `rl_params.py` | RL 参数模型：`RlParams`（hmm_smoothing_coefficient/kama_efficiency_sensitivity/iv_delta_slope/soft_update_tau 等），`RLUpdateRecord` 带 learning_rate≥1e-10 校验 |
| `health.py` | 健康状态模型：`HealthStatus`（status/redis/modules/timestamp） |
| `strategy_execution.py` | 策略执行模型：`StrategyAgent`（id/name/enabled/condition）、`TradeIntent`（strategy/legs/risk_score） |

#### 3.7.9 `src/ml_training/` — ML 训练管线

| 文件 | 功能说明 |
|------|----------|
| `train_hmm.py` | HMM 训练入口：加载数据、特征工程、训练 GaussianHMM、保存模型 |
| `rl_optimizer.py` | RL 训练入口：PPO 算法训练、自定义环境、回调钩子 |
| `data_loader_aligner.py` | 数据对齐器：多源时间序列对齐（OHLCV + 宏观 + 期权），处理缺失值和频率差异 |
| `data_loader_archive.py` | 归档数据加载器：从本地 CSV/Parquet 归档加载历史数据 |
| `data_loader_async.py` | 异步数据加载器：并发拉取多交易所数据 |
| `data_loader_features.py` | 特征数据加载器：加载预计算的特征矩阵 |
| `data_loader_iv_solver.py` | IV 求解器数据加载：加载期权链数据并反算隐含波动率 |
| `data_loader_macro.py` | 宏观数据加载器：加载 VIX/DGS10/SPX 等宏观指标 |
| `deribit_api_fetcher.py` | Deribit API 数据获取：从 Deribit 获取期权链数据 |
| `expanding_window_validator.py` | 扩展窗口验证器：时间序列交叉验证，避免未来数据泄露 |
| `feature_appender.py` | 特征追加器：向现有 DataFrame 追加新特征列 |
| `feature_matrix_validator.py` | 特征矩阵验证器：检查 NaN/Inf/共线性/特征重要性 |
| `iv_floor_enforcer.py` | IV 下限执行器：确保 IV 不低于无风险利率隐含的最低值 |
| `label_switching_detector.py` | 标签切换检测器：检测 HMM 训练中的标签切换问题，自动重排序 |
| `monthly_fetcher.py` | 月度数据获取器：按月分片获取历史数据 |
| `multi_core_processor.py` | 多核处理器：并行化特征计算和模型训练 |
| `purged_kfold.py` | 清洗 K-Fold：金融时间序列专用交叉验证，在训练/测试间设置 embargo 间隔 |
| `rolling_etl.py` | 滚动 ETL：增量式数据抽取-转换-加载管线 |
| `sandbox_destroyer.py` | 沙盒销毁器：训练后清理临时沙盒环境 |
| `static_macro_injector.py` | 静态宏观注入器：将低频宏观指标注入高频交易数据 |
| `synthetic_data_generator.py` | 合成数据生成器：生成模拟市场数据用于 HMM/RL 训练和测试 |
| `validation_factory.py` | 验证工厂：根据配置选择交叉验证策略（ExpandingWindow/PurgedKFold） |

#### 3.7.10 `src/ml_training/infrastructure/` — ML 训练基础设施

| 文件 | 功能说明 |
|------|----------|
| `checkpoint_manager.py` | 检查点管理器：模型训练中间状态保存与恢复 |
| `degradation_store.py` | 退化存储：记录模型性能退化事件 |
| `disk_monitor.py` | 磁盘监控：检查磁盘空间，防止训练数据写满磁盘 |
| `gpu_monitor.py` | GPU 监控：NVIDIA GPU 利用率和显存监控 |
| `metrics_store.py` | 指标存储：训练指标（loss/reward/accuracy）持久化 |
| `progress_store.py` | 进度存储：训练进度状态持久化，支持断点续训 |
| `structured_logger.py` | 结构化日志：JSON 格式训练日志，便于后续分析 |

#### 3.7.11 `src/ml_training/interfaces/` — ML 训练接口

| 文件 | 功能说明 |
|------|----------|
| `data_source_interfaces.py` | 数据源接口：定义 `IDataSource`、`IAsyncDataSource` 等抽象接口 |
| `pipeline_interfaces.py` | 管线接口：定义 `IPipeline`、`IValidator`、`ITrainer` 等抽象接口 |

#### 3.7.12 `src/ml_training/models/` — ML 训练数据模型

| 文件 | 功能说明 |
|------|----------|
| `collector_models.py` | 采集器模型：数据采集任务的状态和配置模型 |
| `data_models.py` | 数据模型：训练数据点的 Pydantic 模型定义 |
| `feature_models.py` | 特征模型：特征定义和特征组模型 |
| `hmm_models.py` | HMM 模型：HMM 训练配置和结果模型 |
| `rl_models.py` | RL 模型：RL 训练配置和结果模型 |
| `rolling_etl_models.py` | 滚动 ETL 模型：ETL 任务状态和配置模型 |

### 3.8 `tests/` — 测试目录（833 测试全通过）

#### 3.8.1 根级测试文件

| 文件 | 功能说明 |
|------|----------|
| `conftest.py` | Pytest 全局 fixture：Redis mock、事件循环、测试配置 |
| `test_alert_deduplicator.py` | 告警去重器测试 |
| `test_alert_rules.py` | 告警规则引擎测试 |
| `test_api_gateway_secrets.py` | API Gateway 密钥管理端点测试（含 JWT 认证） |
| `test_backtest_engine.py` | 回测引擎测试 |
| `test_bs_pricer.py` | Black-Scholes 定价器测试（IV 反算精度 <1e-4） |
| `test_config_hot_reload_e2e.py` | 配置热加载端到端测试 |
| `test_data_backfiller.py` | 数据回填器测试 |
| `test_data_quality_validator.py` | 数据质量验证器测试 |
| `test_data_validator.py` | 基础数据校验测试 |
| `test_doom_hedge_integration.py` | Doom Hedge 集成测试 |
| `test_ema_updater.py` | EMA 软更新器测试 |
| `test_execution_engine_prechecks.py` | 执行引擎三重预检测试 |
| `test_feature_engineer.py` | 特征工程测试 |
| `test_flash_crash_detector.py` | 闪崩检测器测试 |
| `test_greeks_provider.py` | Greeks 提供者测试 |
| `test_health_enhanced.py` | 增强健康检查测试 |
| `test_hmm_engine.py` | HMM 引擎测试（4 状态、Viterbi、概率分布） |
| `test_iv_solver.py` | IV 求解器测试 |
| `test_kama.py` | KAMA 效率比测试 |
| `test_l4_daemon.py` | L4 守护进程测试 |
| `test_l4_watchdog.py` | L4 看门狗测试 |
| `test_layer4_execution.py` | L4 执行引擎综合测试 |
| `test_loss_circuit_breaker.py` | 亏损熔断器测试 |
| `test_margin_pre_checker.py` | 保证金预检器测试 |
| `test_memory_monitor.py` | 内存监控测试 |
| `test_metrics_instrumentation.py` | 指标埋点测试 |
| `test_mmp_status_guard.py` | MMP 状态守卫测试 |
| `test_obi.py` | OBI 狙击手测试 |
| `test_okx_error_classifier.py` | OKX 错误码分类器测试 |
| `test_order_cache_recovery.py` | 订单缓存恢复测试 |
| `test_order_status_synchronizer.py` | 订单状态同步器测试 |
| `test_orchestrator_subscriptions.py` | 编排器订阅测试 |
| `test_parameter_moat.py` | 参数护城河测试（边界截断） |
| `test_pegged_sor.py` | Pegged SOR 测试 |
| `test_persistence_atomic.py` | 持久化原子写入测试 |
| `test_persistence_polars.py` | Polars 持久化测试 |
| `test_persistence_schema.py` | 持久化 Schema 校验测试 |
| `test_positions_api.py` | 持仓 API 测试 |
| `test_production_hardening.py` | 生产硬化综合测试 |
| `test_roll_executor.py` | Roll 执行器测试 |
| `test_sandbox.py` | 沙盒回测器测试 |
| `test_startup_self_test.py` | 启动自检测试 |

#### 3.8.2 `tests/e2e/` — 端到端测试

| 文件 | 功能说明 |
|------|----------|
| `test_e2e_scenarios.py` | 10 个 E2E 场景：正常下单、保证金不足拒绝、MMP 冻结、闪崩保护、亏损熔断、Doom Hedge 对冲、Roll 展期、OBI 狙击、参数护城河、订单缓存恢复 |

#### 3.8.3 `tests/mocks/` — Mock 对象

| 文件 | 功能说明 |
|------|----------|
| `mock_okx_adapter.py` | MockOKXAdapter：模拟 OKX 交易所接口，支持配置 MMP 冻结、余额不足等场景 |

#### 3.8.4 `tests/test_frankenstein_porting/` — Frankenstein 移植测试

| 文件 | 功能说明 |
|------|----------|
| `test_deribit_ws_connector.py` | Deribit WS 连接器移植测试 |
| `test_hummingbot_adapter.py` | Hummingbot 适配器移植测试 |
| `test_interface_extensions.py` | 接口扩展测试 |
| `test_l1_integration.py` | L1 集成测试（OKX 连接 + Redis 数据流） |
| `test_l2_integration.py` | L2 集成测试（HMM 状态推理） |
| `test_l3_integration.py` | L3 集成测试（定价 + 意图生成） |
| `test_l3_pricer.py` | L3 定价器测试 |
| `test_l5_integration.py` | L5 集成测试（RL 参数优化） |
| `test_okx_ws_connector.py` | OKX WS 连接器测试 |
| `test_orderbook_redis_integration.py` | 订单簿 Redis 集成测试 |

#### 3.8.5 `tests/test_ml_training/` — ML 训练测试

| 文件 | 功能说明 |
|------|----------|
| `conftest.py` | ML 训练测试 fixture |
| `test_feature_extractor.py` | 特征提取器测试 |
| `test_hmm_training.py` | HMM 训练管线测试 |
| `test_iv_solver.py` | IV 求解器测试 |
| `test_rl_optimizer.py` | RL 优化器测试（死亡惩罚、Sortino 奖励、双倍手续费、滑点注入、动作裁剪） |
| `test_rolling_etl.py` | 滚动 ETL 测试 |
| `test_time_series_aligner.py` | 时间序列对齐器测试 |

### 3.9 `frontend/` — 前端项目

#### 3.9.1 根级配置文件

| 文件 | 功能说明 |
|------|----------|
| `package.json` | NPM 依赖：react 18、react-router-dom、zustand、recharts、lightweight-charts、i18next、react-i18next、vitest |
| `package-lock.json` | NPM 依赖锁定文件 |
| `tsconfig.json` | TypeScript 配置根 |
| `tsconfig.app.json` | 应用 TypeScript 配置 |
| `tsconfig.node.json` | Node 环境 TypeScript 配置 |
| `vite.config.ts` | Vite 构建配置：devServer proxy、Vitest 配置、`/// <reference types="vitest/config" />` |
| `index.html` | SPA 入口 HTML |
| `Dockerfile` | 前端 Docker 镜像：node:22-alpine build → nginx:alpine serve，build context 为项目根目录 |
| `.dockerignore` | 前端构建排除：node_modules、dist、.git |
| `.gitignore` | Git 忽略规则 |
| `.oxlintrc.json` | OxLint 配置 |

#### 3.9.2 `frontend/src/` — 源码入口

| 文件 | 功能说明 |
|------|----------|
| `main.tsx` | React 应用入口：ReactDOM.createRoot + App 组件挂载 |
| `App.tsx` | 根组件：React Router 路由定义（8 个页面路由 + AuthGuard 保护） |
| `i18n.ts` | i18next 配置：11 个 namespace、HttpBackend 懒加载、LanguageDetector、fallbackLng='zh-CN' |
| `index.css` | 全局样式：Tailwind CSS 指令 + 工业极简主义设计系统（0px 圆角、无阴影、Background #12131a、Primary #a4c9ff、Bull #4ae176、Warning #ffb690、Kill #ef4444） |

#### 3.9.3 `frontend/src/api/` — API 客户端层

| 文件 | 功能说明 |
|------|----------|
| `client.ts` | REST API 客户端：JWT Bearer token 自动注入、24 个方法（login/refresh/logout/changePassword/getHmmState/getGreeks/getOptionChain/getRisk/getPositions/getConfig/updateConfig/getRlParams/updateRlParams/getRiskConfig/getKeysStatus/verifyKeys/startSystem/killSwitch/toggleStrategy/getStrategyAgents/getAuditLogs/exportAuditLogs/getMetrics/getHealth/getStartupStatus） |
| `websocket.ts` | WebSocket 连接管理器：JWT token 查询参数、4401 不重连、handler 双参数（data, channel）、自动重连 |

#### 3.9.4 `frontend/src/stores/` — Zustand 状态管理

| 文件 | 功能说明 |
|------|----------|
| `index.ts` | Store 汇总 + `initWsSubscriptions`：hmm:频道精确路由→HmmStore、strategy:obi/risk 精确路由→StrategyStore、macro_data→MacroStore |
| `authStore.ts` | 认证状态：token/role/isAuthenticated/mustChangePassword、login/logout/refresh 方法 |
| `alertStore.ts` | 告警状态：alerts 列表、addAlert/dismissAlert/clearAll 方法 |
| `i18nStore.ts` | 国际化状态：currentLanguage、setLanguage 方法、localStorage 持久化 |

#### 3.9.5 `frontend/src/components/layout/` — 布局组件

| 文件 | 功能说明 |
|------|----------|
| `AppShell.tsx` | 应用外壳：顶部导航栏（Logo + LanguageSwitcher + StrategyAgents + KillSwitch）、侧边栏导航、主内容区 Outlet |

#### 3.9.6 `frontend/src/components/shared/` — 共享组件

| 文件 | 功能说明 |
|------|----------|
| `AuthGuard.tsx` | 认证守卫：未登录重定向到 /login，mustChangePassword 强制改密 |
| `KillSwitch.tsx` | 紧急停止按钮：调用 `api.killSwitch()`，红色醒目样式 |
| `StartupProgress.tsx` | 启动进度条：调用 `api.getStartupStatus()`，展示自检步骤 |
| `LanguageSwitcher.tsx` | 语言切换器：中文/EN 切换，嵌入 AppShell header |
| `AddExchangeKeyModal.tsx` | 添加交易所 API Key 弹窗：输入 api_key/secret/passphrase，调用 `api.verifyKeys()` |
| `PasswordChangeModal.tsx` | 修改密码弹窗：旧密码 + 新密码 + 确认 |
| `CriticalAlertModal.tsx` | 紧急告警弹窗：展示最高级别告警详情 |
| `PositionsSection.tsx` | 持仓展示区：表格展示当前持仓、未实现盈亏、Greeks |
| `RiskConfigSection.tsx` | 风控配置区：展示/编辑保证金率阈值、Delta 限制等 |
| `BigNumber.tsx` | 大数字展示组件：突出显示关键数值 |
| `Chip.tsx` | 标签组件：状态标签、regime 标签 |
| `DataGrid.tsx` | 数据表格组件：通用表格，支持排序和分页 |
| `ErrorBoundary.tsx` | 错误边界：捕获渲染异常，展示友好错误页 |
| `InsetInput.tsx` | 内嵌输入框：紧凑型输入组件 |
| `ProgressBar.tsx` | 进度条组件 |
| `SliderIndicator.tsx` | 滑块指示器：展示阈值范围 |
| `StatusIndicator.tsx` | 状态指示器：运行/停止/降级状态灯 |

#### 3.9.7 `frontend/src/pages/` — 页面组件

| 文件 | 功能说明 |
|------|----------|
| `hud/HudDashboard.tsx` | HUD 主控台：4 状态概率条、当前 regime、Greeks 面板、保证金率仪表、OBI 指示器、实时 WS 数据流 |
| `pricing/PricingPage.tsx` | 定价页面：期权链表格、IV Smile 图表（Recharts）、Greeks 分布、策略推荐 |
| `command-center/CommandCenter.tsx` | 指挥中心：RL 参数调节、策略开关、系统启动/停止、API Key 管理 |
| `alerts/AlertCenterPage.tsx` | 告警中心：告警列表、级别过滤、确认/忽略操作 |
| `audit/AuditLogPage.tsx` | 审计日志页：操作记录查询、时间范围过滤、CSV 导出 |
| `activity-log/ActivityLog.tsx` | 活动日志：系统事件时间线 |
| `system-settings/SystemSettings.tsx` | 系统设置：风控配置、RL 参数、API Key 状态、Metrics 展示 |
| `login/LoginPage.tsx` | 登录页：用户名/密码表单、JWT 认证 |
| `onboarding/OnboardingPage.tsx` | 引导页：首次使用引导、API Key 输入、系统启动 |

#### 3.9.8 `frontend/src/types/` — TypeScript 类型定义

| 文件 | 功能说明 |
|------|----------|
| `index.ts` | 全部 TypeScript 接口：HmmState、GreeksData、OptionChainItem、RiskData、Position、RiskConfig、MetricsData、HistogramStats、AuditLogEntry、ExchangeKeyStatus、StrategyAgent、TradeIntent、LoginResponse 等 |

#### 3.9.9 `frontend/src/utils/` — 工具函数

| 文件 | 功能说明 |
|------|----------|
| `wsEnumTranslator.ts` | WS 枚举翻译：translateRegime/translateService/translateAlertLevel/translateSide/translateKernelStatus，将英文枚举值翻译为 i18n key |
| `ErrorCodeMapper.ts` | 错误码映射：将 OKX/API 错误码映射为 i18n 翻译 key，使用 `i18n.t()` 动态翻译 |

#### 3.9.10 `frontend/src/test/` — 测试配置

| 文件 | 功能说明 |
|------|----------|
| `setup.ts` | Vitest 测试 setup：jsdom 环境、全局 mock |

#### 3.9.11 `frontend/src/assets/` — 静态资源

| 文件 | 功能说明 |
|------|----------|
| `hero.png` | 引导页 Hero 图片 |
| `react.svg` | React Logo |
| `vite.svg` | Vite Logo |

#### 3.9.12 `frontend/public/` — 公共资源

| 文件 | 功能说明 |
|------|----------|
| `favicon.svg` | 网站图标 |
| `icons.svg` | 图标 Sprite |
| `locales/zh-CN/*.json` | 中文翻译文件（11 个 namespace：activity/alerts/audit/auth/command/common/errors/hud/nav/pricing/settings） |
| `locales/en-US/*.json` | 英文翻译文件（11 个 namespace，约 240 个翻译 key） |

#### 3.9.13 `frontend/dist/` — 构建产物

Vite 构建输出目录，包含压缩后的 JS/CSS/HTML 和翻译 JSON 文件，由 Nginx 直接服务。

### 3.10 `.opencode/specs/` — 规格文档目录

| 子目录 | 功能说明 |
|--------|----------|
| `etl_remedi/` | ETL 修复规格（spec.md + design.md + tasks.md） |
| `frankenstein_porting/` | Frankenstein 移植规格（tasks.md） |
| `production_hardening/` | 生产硬化规格（spec.md + design.md + tasks.md） |
| `product_delivery_gaps/` | 产品交付差距规格（spec.md + design.md + tasks.md） |
| `frontend_backend_alignment/` | 前后端对齐第一轮规格（spec.md + design.md + tasks.md） |
| `frontend_backend_alignment_audit/` | 前后端对齐审计第二轮规格（spec.md + design.md + tasks.md） |
| `frontend_i18n_localization/` | i18n 国际化规格（spec.md + design.md + tasks.md） |
| `l4_ems/` | L4 EMS 执行管理系统规格（spec.md + tasks.md） |
| `real_world_hardening/` | 真实世界硬化规格（spec.md + design.md + tasks.md） |
| `avv3_quant_console/` | AVV3 量化控制台规格（tasks.md） |

---

## 四、核心特性

### 4.1 五层量化架构

| 层级 | 名称 | 核心能力 |
|------|------|----------|
| L1 | 数据输入 | 多源数据采集（OKX REST/WS + 宏观指标）、数据质量验证、自动回填 |
| L2 | 状态估计 | 4 状态 HMM（bull/chop/panic/bubble）、贝叶斯先验、特征工程 |
| L3 | 策略定价 | Black-Scholes 解析解、IV Smile 构建、交易意图生成、期权组合装配 |
| L4 | 执行风控 | 三重预检（保证金+MMP+风控）、Pegged SOR、闪崩保护、亏损熔断、Doom Hedge |
| L5 | 进化 | PPO 强化学习、EMA 软更新、参数护城河、回测验证 |

### 4.2 安全体系

- **JWT 认证**：HS256 签名、access_token(24h) + refresh_token(7d)、role 字段
- **API Key 加密存储**：AES-256-GCM 加密文件存储、master.key 分离
- **强制改密**：首次登录必须修改默认密码
- **全端点认证**：除 `/health` 和 `/auth/login` 外所有端点强制 JWT
- **WS JWT 验证**：WebSocket 连接通过查询参数传递 token，4401 关闭码不重连

### 4.3 风控体系

| 风控模块 | 触发条件 | 动作 |
|----------|----------|------|
| MarginPreChecker | 保证金率 > 15% | 拒绝下单 |
| MMPStatusGuard | MMP 冻结 | 暂停新单 |
| FlashCrashDetector | 5%/60s 急跌 | 300s 保护期 |
| LossCircuitBreaker | 累计亏损超阈值 | 全局熔断 |
| DoomHedge | 极端 Delta 偏移 | 自动对冲 |
| ParameterMoat | 参数越界 | 截断到安全边界 |
| L4Watchdog | L4 心跳超时 | 重启/kill-switch |

### 4.4 国际化

- **11 个 namespace**：activity/alerts/audit/auth/command/common/errors/hud/nav/pricing/settings
- **2 种语言**：zh-CN（默认）、en-US
- **懒加载**：i18next-http-backend 按需加载翻译文件
- **WS 枚举翻译**：5 个翻译函数将后端枚举值转为 i18n key

### 4.5 可观测性

- **结构化日志**：JSON 格式，含 timestamp/level/event/correlation_id
- **Prometheus 指标**：http_requests_total、ws_connections、l4_heartbeat_lag
- **审计日志**：所有关键操作记录，支持查询和 CSV 导出
- **告警系统**：去重 + 规则引擎 + 多级别（info/warning/critical）

---

## 五、适用场景

| 场景 | 说明 |
|------|------|
| **加密货币期权做市** | OKX 期权做市，Pegged SOR 最小化滑点，MMP 状态守卫防止做市商保护触发 |
| **波动率套利** | HMM 识别 regime 切换，IV Smile 偏斜交易，跨期限套利 |
| **方向性交易** | HMM bull_trend 状态 + Delta 偏移策略，Doom Hedge 保护下行 |
| **策略研发** | 沙盒回测 + PPO 进化，参数护城河防止过拟合，EMA 软更新平滑参数变更 |
| **风险管理** | 实时 Greeks 监控、保证金预检、闪崩保护、亏损熔断 |

---

## 六、优势与局限性

### 6.1 优势

1. **完整闭环**：从数据采集到策略进化的全链路覆盖，填入 API Key 即可运行
2. **五层解耦**：每层独立运行，通过 Redis Bus 松耦合通信，单层故障不影响其他层
3. **深度风控**：7 重风控模块叠加，8% 回撤死亡惩罚确保 RL 不会学到危险策略
4. **生产级部署**：Docker Compose 四容器编排、健康检查、自动重启、Nginx 反向代理
5. **国际化**：中英双语支持，11 个 namespace 细粒度翻译
6. **高测试覆盖**：833 测试全通过，10 个 E2E 场景，34 项 Docker 冒烟测试

### 6.2 局限性

1. **单一交易所**：目前仅支持 OKX，Deribit 适配器为预留接口
2. **HMM 线性假设**：GaussianHMM 假设状态内观测服从正态分布，对肥尾分布拟合不足
3. **BS 模型局限**：Black-Scholes 假设常数波动率和欧式期权，不适合美式期权和波动率曲面建模
4. **RL 冷启动**：PPO 需要大量训练数据，初始策略可能不如规则策略
5. **无分布式**：单机 Docker Compose 部署，不支持水平扩展
6. **无 K8s**：未提供 Kubernetes 编排，不适合大规模生产环境
7. **WS 心跳依赖**：L4 守护进程和看门狗依赖 Redis 心跳，Redis 宕机可能导致误判
8. **API Key 明文传输**：前端到 API Gateway 的 API Key 通过 HTTPS 传输，但未做端到端加密

---

## 七、依赖关系与交互逻辑

### 7.1 后端 Python 依赖

| 依赖 | 版本 | 用途 |
|------|------|------|
| fastapi | ≥0.100 | API Gateway Web 框架 |
| uvicorn | ≥0.23 | ASGI 服务器 |
| redis | ≥5.0 | Redis 客户端（同步+异步） |
| ccxt | ≥4.0 | 统一交易所 API |
| hmmlearn | ≥0.3 | GaussianHMM 训练与推理 |
| gymnasium | ≥0.29 | RL 环境接口 |
| stable-baselines3 | ≥2.0 | PPO 算法实现 |
| polars | ≥0.20 | 高性能 DataFrame |
| pydantic | ≥2.0 | 数据模型验证 |
| PyJWT | ≥2.8 | JWT 编解码 |
| bcrypt | ≥4.0 | 密码哈希 |
| cryptography | ≥41.0 | AES-256-GCM 加密 |
| prometheus-client | ≥0.17 | Prometheus 指标导出 |
| yfinance | ≥0.2 | 宏观数据获取 |
| numpy | ≥1.24 | 数值计算 |
| scipy | ≥1.11 | 科学计算（Newton-Raphson IV 求解） |

### 7.2 前端 NPM 依赖

| 依赖 | 用途 |
|------|------|
| react 18 | UI 框架 |
| react-router-dom | 路由 |
| zustand | 状态管理 |
| recharts | 图表 |
| lightweight-charts | K 线图 |
| i18next + react-i18next + i18next-http-backend | 国际化 |
| i18next-browser-languagedetector | 语言检测 |
| vitest | 单元测试 |

### 7.3 Redis 频道与数据流

| 频道模式 | 发布者 | 订阅者 | 数据内容 |
|----------|--------|--------|----------|
| `ob:*` | L1 OKXWSConnector | L4 ExecEngine | 订单簿快照 |
| `hmm:state` | L2 HMMEngine | L3 Strategy, API GW | HMM 状态概率 |
| `hmm:macro_data` | L1 MacroDataClient | MacroStore (Frontend) | 宏观指标 |
| `strategy:obi` | L4 OBISniper | StrategyStore (Frontend) | OBI 数据 |
| `strategy:risk` | L4 RiskMonitor | StrategyStore (Frontend) | 风控数据 |
| `l4:heartbeat` | L4 HeartbeatPublisher | L4Watchdog | 心跳信号 |
| `rl:params` | L5 RLOptimizer | ParamHotLoader | RL 参数更新 |
| `system:start` | API GW | Orchestrator | 系统启动信号 |
| `system:kill` | API GW / Watchdog | Orchestrator | 系统停止信号 |

### 7.4 API Gateway 端点一览

| 方法 | 路径 | 认证 | 功能 |
|------|------|------|------|
| GET | `/api/v1/health` | 否 | 健康检查 |
| POST | `/api/v1/auth/login` | 否 | JWT 登录 |
| POST | `/api/v1/auth/refresh` | 否 | 刷新 token |
| POST | `/api/v1/auth/logout` | 是 | 登出 |
| POST | `/api/v1/auth/change-password` | 是 | 修改密码 |
| GET | `/api/v1/status` | 是 | 系统状态 |
| GET | `/api/v1/startup/status` | 是 | 启动自检状态 |
| GET | `/api/v1/hmm/state` | 是 | HMM 状态 |
| GET | `/api/v1/greeks` | 是 | Greeks 数据 |
| GET | `/api/v1/option-chain` | 是 | 期权链 |
| GET | `/api/v1/risk` | 是 | 风控数据 |
| GET | `/api/v1/positions` | 是 | 持仓列表 |
| GET | `/api/v1/config` | 是 | 系统配置 |
| PUT | `/api/v1/config` | 是 | 更新配置 |
| GET | `/api/v1/config/rl` | 是 | RL 参数 |
| POST | `/api/v1/config/rl` | 是 | 更新 RL 参数 |
| GET | `/api/v1/config/risk` | 是 | 风控配置 |
| GET | `/api/v1/config/keys-status` | 是 | API Key 状态 |
| POST | `/api/v1/config/verify-keys` | 是 | 验证 API Key |
| POST | `/api/v1/start` | 是 | 启动系统 |
| POST | `/api/v1/kill-switch` | 是 | 紧急停止 |
| POST | `/api/v1/strategy/toggle` | 是 | 策略开关 |
| GET | `/api/v1/strategy/agents` | 是 | 策略代理列表 |
| GET | `/api/v1/audit/logs` | 是 | 审计日志 |
| GET | `/api/v1/audit/logs/export` | 是 | 导出审计日志 |
| GET | `/api/v1/metrics` | 是 | Prometheus 指标 |
| WS | `/ws` | 是(token) | WebSocket 实时推送 |

---

## 八、部署指南

### 8.1 Docker Compose 部署（推荐）

```bash
# 1. 配置环境变量
cp .env.example .env
# 编辑 .env 设置 AVV_ADMIN_PASSWORD

# 2. 构建并启动
docker compose up -d --build

# 3. 等待健康检查
docker compose ps  # 确认 4 容器 healthy

# 4. 运行冒烟测试
python scripts/docker_e2e_smoke.py

# 5. 访问系统
# 前端：http://127.0.0.1:3000
# API：http://127.0.0.1:8000/api/v1/health
# 默认账号：admin / admin
```

### 8.2 本地开发部署

```bash
# 1. 启动 Redis
redis/redis-server.exe

# 2. 启动 Trading Engine
python -m src.main

# 3. 启动 API Gateway
python -m uvicorn src.infrastructure.api_gateway:app --port 8000

# 4. 启动前端
cd frontend && npm run dev
```

### 8.3 硬件要求

| 组件 | 最低要求 | 推荐配置 |
|------|----------|----------|
| CPU | 4 核 | Intel i5-14600KF (14核20线程) |
| GPU | 无 | RTX 5060 Ti 16GB (CUDA 12.8+) |
| 内存 | 8 GB | 32 GB |
| 磁盘 | 10 GB | 50 GB SSD |
| 网络 | 稳定互联网 | 低延迟专线 |

---

## 九、红线规则

以下规则为系统硬性约束，不可违反：

| 编号 | 规则 | 原因 |
|------|------|------|
| R1 | 禁止 bfill（后向填充） | 未来数据泄露 |
| R2 | 禁止 KFold | 时间序列不可随机分割 |
| R3 | 禁止 overwrite | 参数变更必须通过 EMA 软更新 |
| R4 | 8% 回撤死亡惩罚 (-100) | RL 必须学会控制回撤 |
| R5 | 15% 保证金截断 | 防止过度杠杆 |
| R6 | IV 反算误差 < 1e-4 | 定价精度保障 |
| R7 | Sortino 奖励非 Sharpe | 惩罚下行波动而非总波动 |
| R8 | API Gateway 零导入 L1-L5 | BFF 层完全独立，仅通过 Redis 交互 |

---

## 十、版本历史

| 版本 | 日期 | 里程碑 |
|------|------|--------|
| 1.0 | 2025-Q1 | 初始原型，L1-L3 基础功能 |
| 2.0 | 2025-Q3 | Frankenstein 移植（438 测试），五层架构成型 |
| 3.0 | 2026-07 | 生产硬化 + 产品交付 + 前后端对齐 + i18n + Docker 容器化（833 测试） |