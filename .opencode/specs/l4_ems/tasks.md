# L4 EMS — Implementation Tasks

## Group 1: TDD — 测试先行
- [ ] 1.1 创建 `tests/test_layer4_execution.py`
  - Mock ccxt网络请求
  - 断言1: PeggedSOR 3次循环后正确修改挂单价格
  - 断言2: ThetaGammaCut触发时拦截常规下单并强制平仓
  - PositionTracker本地账本增删改查测试
  - OBISniper阈值触发测试
  - DoomHedge Panic+Delta触发测试
  - Dry-Run模式完整流程测试

## Group 2: 基础设施 — 数据模型 + 接口
- [ ] 2.1 `src/layer4_execution/models.py` — 执行层数据模型
  - TradeIntent (L3→L4输入)
  - OrderRequest / OrderResult (内部)
  - ExecutionReport (L4→Redis输出)
  - PositionSnapshot (本地账本快照)
- [ ] 2.2 `src/layer4_execution/exchange_base.py` — 交易所基类
  - IExchangeAdapter Protocol (async create_order/cancel_order/fetch_order/fetch_positions)
  - DryRunExchange 内存模拟撮合实现
  - CCXTExchange ccxt.async_support封装 (Rate Limit退避 + 重试)

## Group 3: 核心引擎
- [ ] 3.1 `src/layer4_execution/position_tracker.py` — 本地持仓账本
  - 实时维护 Delta/Gamma/Vega 敞口
  - 借鉴 NautilusTrader 事件驱动模型
  - on_fill() 更新持仓 → 重新计算Greeks
- [ ] 3.2 `src/layer4_execution/execution_engine.py` — L4主循环
  - 监听Redis strategy:intent
  - 路由到PeggedSOR/OBISniper
  - 协调ThetaGammaCut/DoomHedge独立Task
  - 发布execution:status到Redis

## Group 4: 子策略模块
- [ ] 4.1 `src/layer4_execution/pegged_sor.py` — 智能订单路由
  - Time-Decay挂单逻辑
  - 初始挂买一/卖一 → 逐步逼近对手盘
  - 借鉴 Hummingbot HangingOrdersTracker
- [ ] 4.2 `src/layer4_execution/obi_sniper.py` — 激进吃单
  - OBI阈值判断
  - FOK/IOC市价单发送
  - 与PeggedSOR互斥切换

## Group 5: 风控守护
- [ ] 5.1 `src/layer4_execution/theta_gamma_cut.py` — Theta/Gamma剪刀
  - 独立异步Task扫描
  - 浮盈阈值/DTE安全线 → 强制平仓
  - 优先级高于常规下单
- [ ] 5.2 `src/layer4_execution/doom_hedge.py` — 末日对冲
  - 全局Delta监控
  - Panic+极端Delta → 购买Far OTM Put
  - 借鉴 DoomHedgeSettings 参数

## Group 6: 集成 + 验收
- [ ] 6.1 更新 `src/main.py` — 替换L4空壳为真实ExecutionEngine
- [ ] 6.2 全量测试通过 (438原有 + 新增L4测试)