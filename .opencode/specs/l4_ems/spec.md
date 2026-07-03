# L4 EMS (Execution Management System) — Spec

## Overview
将 AVV 3.0 的 Layer 4 从 `asyncio.sleep` 空壳升级为机构级 EMS，实现真实下单、智能路由、铁血风控。

## Architecture Constraints
- **Input**: RedisStateBus channel `strategy:intent` (L3 Trade Intents)
- **Output**: ccxt.async_support 下单 → Redis channel `execution:status` (订单状态/滑点/持仓)
- **Concurrency**: 纯 asyncio，禁止阻塞调用
- **Safety**: 必须实现 Dry-Run (沙盒) 模式，无 API Key 时内存模拟撮合

## Open-Source Reference Porting
1. **Hummingbot**: ccxt asyncio 集成、WS断线重连、Rate Limit退避、PureMarketMaking挂单生命周期、HangingOrdersTracker撤单/改单原子操作
2. **NautilusTrader**: 本地EMS账本、事件驱动Portfolio/Position管理、内存中精准维护敞口状态

## Core Modules

### 1. ExecutionEngine (`execution_engine.py`)
- L4主循环，监听L3意图，管理底层连接，协调风控与子策略
- ccxt.async_support 交易所基类封装（预留OKX/Deribit适配器接口）
- 本地内存持仓账本 (PositionTracker)，实时追踪 Delta/Gamma/Vega 敞口

### 2. PeggedSOR (`pegged_sor.py`)
- 限价单被动成交逻辑
- Time-Decay挂单：初始挂买一/卖一，未成交则逐渐向对手盘逼近，直到最大容忍滑点
- 借鉴 Hummingbot PureMarketMaking + HangingOrdersTracker

### 3. OBISniper (`obi_sniper.py`)
- OBI极端时抢夺流动性 (Taker)
- 读取OBIMetrics，OBI突破阈值(如-0.8)时放弃PeggedSOR排队，发送FOK/IOC市价单

### 4. ThetaGammaCut (`theta_gamma_cut.py`)
- 独立异步Task，每N秒扫描持仓
- 浮盈达阈值或DTE<安全线 → 强制平仓意图
- 优先级高于常规下单

### 5. DoomHedge (`doom_hedge.py`)
- 独立异步Task，实时监控全局Delta
- 极端下行风险(结合L2 Panic) → 自动购买Far OTM Put期权

## TDD Discipline
- 先写 `tests/test_layer4_execution.py`
- Mock ccxt网络请求
- 断言1: PeggedSOR 3次循环后正确修改挂单价格
- 断言2: ThetaGammaCut触发时拦截常规下单并强制平仓
- 测试通过后才允许输出业务代码

## Red Lines
- 8%回撤死亡惩罚(-100)
- 15%保证金截断
- 禁止bfill、禁止KFold、禁止overwrite
- Sortino奖励非Sharpe