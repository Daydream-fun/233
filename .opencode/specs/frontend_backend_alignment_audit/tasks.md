# 前后端对齐审计第二轮 — 实施任务清单

> **TDD 纪律**：每个任务必须先写失败测试 → 实现修改 → 测试通过。测试未通过前禁止输出业务代码。
>
> **优先级排序**：P0（断裂/安全风险）→ P1（功能缺失）→ P2（类型不一致）
>
> **依赖关系**：任务按依赖拓扑排序，被依赖者在前。同批次内无依赖的任务可并行执行。

---

## 1. P0-01: KillSwitch 组件改用统一 API 客户端

**优先级**：P0 | **风险**：低 | **依赖**：无

### 1.1 编写 KillSwitch 单元测试

- [ ] 创建测试文件 `frontend/src/components/shared/__tests__/KillSwitch.test.tsx`
- [ ] 测试用例：点击确认后调用 `api.killSwitch()`，验证 mock 函数被调用 1 次
- [ ] 测试用例：`api.killSwitch()` 抛异常时静默处理，无 AlertModal 弹出、无 console.error
- [ ] 测试用例：首次点击进入确认状态，按钮文本变为 "CONFIRM KILL"
- [ ] 测试用例：确认状态 3 秒后自动取消，按钮恢复 "KILL SWITCH"
- [ ] 验证命令：`npx vitest run frontend/src/components/shared/__tests__/KillSwitch.test.tsx`（预期：测试失败，因组件仍使用 fetch）

**修改文件**：
- `frontend/src/components/shared/__tests__/KillSwitch.test.tsx`（新建）

### 1.2 修改 KillSwitch 组件

- [ ] 在 `frontend/src/components/shared/KillSwitch.tsx` 第 1 行新增 `import { api } from "../../api/client";`
- [ ] 将第 12 行 `fetch("/api/v1/kill-switch", { method: "POST" }).catch(() => {});` 替换为 `api.killSwitch().catch(() => {});`
- [ ] 保留 `.catch(() => {})` 静默错误处理，与 spec 5.1.1 规则 4 一致
- [ ] 验证命令：`npx vitest run frontend/src/components/shared/__tests__/KillSwitch.test.tsx`（预期：全部通过）

**修改文件**：
- `frontend/src/components/shared/KillSwitch.tsx`

### 1.3 验证无残留 fetch 调用

- [ ] 在 `frontend/src/components/shared/` 目录下搜索 `fetch(` 调用，确认 KillSwitch.tsx 中无直接 fetch
- [ ] 验证命令：`grep -r "fetch(" frontend/src/components/shared/KillSwitch.tsx`（预期：无匹配）

---

## 2. P0-02: StartupProgress 组件改用统一 API 客户端

**优先级**：P0 | **风险**：低 | **依赖**：无（与任务 1 可并行）

### 2.1 编写 StartupProgress 单元测试

- [ ] 创建测试文件 `frontend/src/components/shared/__tests__/StartupProgress.test.tsx`
- [ ] 测试用例：组件挂载时调用 `api.getStartupStatus()`，验证 mock 函数被调用 1 次
- [ ] 测试用例：10 秒轮询机制保留，使用 fake timer 验证 10000ms 后再次调用
- [ ] 测试用例：mock 返回 StartupStatus 数据时正确渲染步骤列表
- [ ] 测试用例：`api.getStartupStatus()` 抛异常时显示 "Startup status unavailable"
- [ ] 验证命令：`npx vitest run frontend/src/components/shared/__tests__/StartupProgress.test.tsx`（预期：测试失败，因组件仍使用手动 fetch）

**修改文件**：
- `frontend/src/components/shared/__tests__/StartupProgress.test.tsx`（新建）

### 2.2 修改 StartupProgress 组件

- [ ] 在 `frontend/src/components/shared/StartupProgress.tsx` 第 1 行新增 `import { api } from "../../api/client";`
- [ ] 将第 22-36 行手动构造的 fetch 逻辑（API_BASE + authStore + headers + fetch）替换为：
  ```typescript
  const data = await api.getStartupStatus();
  setStatus(data);
  ```
- [ ] 保留 StartupStep 和 StartupStatus 接口定义（api.getStartupStatus() 返回 `any`，局部类型确保类型安全）
- [ ] 保留 10 秒轮询（`setInterval(fetchStatus, 10000)`）
- [ ] 保留 catch 块空处理，与原有行为一致
- [ ] 删除手动 `API_BASE` 定义、`authStore` 动态 import、手动 headers 构造
- [ ] 验证命令：`npx vitest run frontend/src/components/shared/__tests__/StartupProgress.test.tsx`（预期：全部通过）

**修改文件**：
- `frontend/src/components/shared/StartupProgress.tsx`

### 2.3 验证无残留手动 token 注入

- [ ] 在 `frontend/src/components/shared/StartupProgress.tsx` 中搜索 `authStore`、`API_BASE`、`fetch(`，确认无残留
- [ ] 验证命令：`grep -E "authStore|API_BASE|fetch\(" frontend/src/components/shared/StartupProgress.tsx`（预期：无匹配）

---

## 3. P2-02: HmmState.confidence 后端默认值类型对齐

**优先级**：P2 | **风险**：低 | **依赖**：无（与任务 1、2 可并行）

### 3.1 编写 confidence 默认值集成测试

- [ ] 创建测试文件 `tests/test_api_gateway_hmm_state.py`
- [ ] 测试用例：Redis 无 hmm:regime 数据时，GET /api/v1/hmm/state 返回 `confidence: 0.0`（float 而非 dict）
- [ ] 测试用例：Redis 有 hmm:regime 数据且 confidence=0.85 时，返回 `confidence: 0.85`
- [ ] 测试用例：验证 `type(response["confidence"]) is float`，非 dict
- [ ] 验证命令：`python -m pytest tests/test_api_gateway_hmm_state.py -v`（预期：测试失败，因默认值仍为 `{}`）

**修改文件**：
- `tests/test_api_gateway_hmm_state.py`（新建）

### 3.2 修改后端 confidence 默认值

- [ ] 在 `src/infrastructure/api_gateway.py` 第 415 行，将 `"confidence": payload.get("confidence", {})` 改为 `"confidence": payload.get("confidence", 0.0)`
- [ ] 在 `src/infrastructure/api_gateway.py` 第 423 行，将 `"confidence": {}` 改为 `"confidence": 0.0`
- [ ] 验证命令：`python -m pytest tests/test_api_gateway_hmm_state.py -v`（预期：全部通过）

**修改文件**：
- `src/infrastructure/api_gateway.py`

### 3.3 验证不影响有数据时的正常返回

- [ ] 运行已有 HMM 相关测试，确认 confidence 有值时行为不变
- [ ] 验证命令：`python -m pytest tests/test_hmm_engine.py -v`

---

## 4. P1-02 前置: Metrics 端点类型定义与 API 方法

**优先级**：P1 | **风险**：低 | **依赖**：无（与任务 1、2、3 可并行）

### 4.1 编写 MetricsData 类型测试

- [ ] 创建测试文件 `frontend/src/api/__tests__/client.test.ts`
- [ ] 测试用例：`api.getMetrics()` 返回包含 `uptime_seconds/counters/gauges/histograms` 字段的对象
- [ ] 测试用例：`histograms` 中每项包含 `count/sum/avg/p50/p95/p99` 字段
- [ ] 验证命令：`npx vitest run frontend/src/api/__tests__/client.test.ts`（预期：测试失败，因 getMetrics 方法不存在）

**修改文件**：
- `frontend/src/api/__tests__/client.test.ts`（新建）

### 4.2 新增 MetricsData 和 HistogramStats 接口

- [ ] 在 `frontend/src/types/index.ts` 末尾（第 187 行后）新增：
  ```typescript
  export interface HistogramStats {
    count: number;
    sum: number;
    avg: number;
    p50: number;
    p95: number;
    p99: number;
  }

  export interface MetricsData {
    uptime_seconds: number;
    counters: Record<string, number>;
    gauges: Record<string, number>;
    histograms: Record<string, HistogramStats>;
  }
  ```

**修改文件**：
- `frontend/src/types/index.ts`

### 4.3 新增 api.getMetrics() 方法

- [ ] 在 `frontend/src/api/client.ts` 第 1 行 import 中新增 `MetricsData` 类型
- [ ] 在 `frontend/src/api/client.ts` api 对象末尾（第 180 行后）新增：
  ```typescript
  getMetrics: () =>
    request<MetricsData>("/metrics"),
  ```

**修改文件**：
- `frontend/src/api/client.ts`

### 4.4 验证类型和 API 方法

- [ ] 验证命令：`npx vitest run frontend/src/api/__tests__/client.test.ts`（预期：全部通过）
- [ ] TypeScript 编译检查：`npx tsc --noEmit`（预期：无类型错误）

---

## 5. P1-01/P2-01 前置: WsConnectionManager handler 签名变更

**优先级**：P1/P2 前置 | **风险**：低 | **依赖**：无（但须在任务 6、7 之前完成）

### 5.1 编写 WsConnectionManager handler 签名变更测试

- [ ] 创建测试文件 `frontend/src/api/__tests__/websocket.test.ts`
- [ ] 测试用例：handler 接收 `(data, channel)` 两个参数，channel 为完整频道名
- [ ] 测试用例：模拟 `hmm:macro_data` 消息，验证 handler 收到 `channel === "hmm:macro_data"`
- [ ] 测试用例：现有 `(d) => ...` 形式的 handler 仍可正常工作（JS 函数忽略多余参数）
- [ ] 验证命令：`npx vitest run frontend/src/api/__tests__/websocket.test.ts`（预期：测试失败，因 handler 签名仍为单参数）

**修改文件**：
- `frontend/src/api/__tests__/websocket.test.ts`（新建）

### 5.2 修改 WsConnectionManager handler 签名

- [ ] 在 `frontend/src/api/websocket.ts` 第 4 行，将 `type MessageHandler = (data: any) => void;` 改为 `type MessageHandler = (data: any, channel: string) => void;`
- [ ] 在 `frontend/src/api/websocket.ts` 第 42 行，将 `try { h(payload); } catch {}` 改为 `try { h(payload, channel); } catch {}`
- [ ] 验证命令：`npx vitest run frontend/src/api/__tests__/websocket.test.ts`（预期：全部通过）

**修改文件**：
- `frontend/src/api/websocket.ts`

### 5.3 验证现有 handler 兼容性

- [ ] 确认 `frontend/src/stores/index.ts` 中所有现有 handler（hmm:、strategy:、rl:、nlp:、ob:、system:、system:alert）无需修改即可正常工作
- [ ] TypeScript 编译检查：`npx tsc --noEmit`（预期：无类型错误，JS 函数忽略多余参数是语言特性）

---

## 6. P1-01: MacroStore WS 订阅补全 + hmm: 频道精确路由

**优先级**：P1 | **风险**：中 | **依赖**：任务 5（handler 签名变更）

### 6.1 编写 hmm: 频道精确路由测试

- [ ] 创建测试文件 `frontend/src/stores/__tests__/wsSubscriptions.test.ts`
- [ ] 测试用例：`hmm:macro_data` 消息路由到 `useMacroStore.setData()`，验证 `useMacroStore.data` 更新为 MacroIndicator
- [ ] 测试用例：`hmm:regime` 消息路由到 `useHmmStore.setState()`，验证 `useHmmStore.state` 更新
- [ ] 测试用例：`hmm:macro_data` 消息不污染 `useHmmStore`，验证 `useHmmStore.state` 未被 MacroIndicator 数据覆盖
- [ ] 测试用例：`hmm:market_data` 消息路由到 `useHmmStore.setState()`
- [ ] 验证命令：`npx vitest run frontend/src/stores/__tests__/wsSubscriptions.test.ts`（预期：测试失败，因 hmm: 订阅仍统一路由到 HmmStore）

**修改文件**：
- `frontend/src/stores/__tests__/wsSubscriptions.test.ts`（新建）

### 6.2 修改 hmm: 频道订阅路由

- [ ] 在 `frontend/src/stores/index.ts` 第 129 行，将：
  ```typescript
  wsManager.subscribe("hmm:", (d) => useHmmStore.getState().setState(d));
  ```
  替换为：
  ```typescript
  wsManager.subscribe("hmm:", (d, ch) => {
    if (ch === "hmm:macro_data") {
      useMacroStore.getState().setData(d);
    } else {
      useHmmStore.getState().setState(d);
    }
  });
  ```
- [ ] 添加注释说明 hmm: 频道路由规则：
  ```
  // hmm: 频道路由规则：
  // ├── hmm:macro_data  → MacroStore (宏观指标 VIX/DGS10/SPX)
  // ├── hmm:regime      → HmmStore  (HMM 状态数据)
  // ├── hmm:market_data → HmmStore  (市场数据)
  // └── hmm:* (其他)    → HmmStore  (默认路由)
  ```
- [ ] 验证命令：`npx vitest run frontend/src/stores/__tests__/wsSubscriptions.test.ts`（预期：全部通过）

**修改文件**：
- `frontend/src/stores/index.ts`

### 6.3 验证 MacroStore 数据可达性

- [ ] 确认 `useMacroStore` 的 `setData` 方法在 `initWsSubscriptions` 中有对应调用
- [ ] 确认 `HudDashboard.tsx` 中 `macroData &&` 条件判断可正常触发 Macro Indicators 区域渲染

---

## 7. P2-01: strategy: 频道精确路由

**优先级**：P2 | **风险**：中 | **依赖**：任务 5（handler 签名变更），与任务 6 可并行

### 7.1 编写 strategy: 频道精确路由测试

- [ ] 在 `frontend/src/stores/__tests__/wsSubscriptions.test.ts` 中追加测试用例
- [ ] 测试用例：`strategy:obi` 消息仅路由到 `useObiStore.setData()`，验证 `useObiStore.data` 更新、`useRiskStore.data` 未更新
- [ ] 测试用例：`strategy:risk` 消息仅路由到 `useRiskStore.setData()`，验证 `useRiskStore.data` 更新、`useObiStore.data` 未更新
- [ ] 测试用例：`strategy:intent` 消息不路由到任何 Store，验证 ObiStore 和 RiskStore 均未更新
- [ ] 测试用例：旧频道格式 fallback——channel 为 `"strategy:" 时使用字段探测路由（前向兼容）
- [ ] 验证命令：`npx vitest run frontend/src/stores/__tests__/wsSubscriptions.test.ts`（预期：strategy 相关测试失败）

**修改文件**：
- `frontend/src/stores/__tests__/wsSubscriptions.test.ts`（追加）

### 7.2 修改 strategy: 频道订阅路由

- [ ] 在 `frontend/src/stores/index.ts` 第 130-133 行，将：
  ```typescript
  wsManager.subscribe("strategy:", (d) => {
    if (d.obi !== undefined) useObiStore.getState().setData(d);
    if (d.margin_ratio !== undefined) useRiskStore.getState().setData(d);
  });
  ```
  替换为：
  ```typescript
  wsManager.subscribe("strategy:", (d, ch) => {
    if (ch === "strategy:obi") {
      useObiStore.getState().setData(d);
    } else if (ch === "strategy:risk") {
      useRiskStore.getState().setData(d);
    } else if (ch === "strategy:" || ch.startsWith("strategy:")) {
      // Fallback: 旧频道格式，使用字段探测（前向兼容）
      if (d.obi !== undefined) useObiStore.getState().setData(d);
      if (d.margin_ratio !== undefined) useRiskStore.getState().setData(d);
    }
  });
  ```
- [ ] 添加注释说明 strategy: 频道路由规则：
  ```
  // strategy: 频道路由规则：
  // ├── strategy:obi    → ObiStore  (OBI 微执行指标)
  // ├── strategy:risk   → RiskStore (风控指标)
  // ├── strategy:intent → (暂不路由，无对应 Store)
  // └── strategy:* (旧格式) → 字段探测 fallback
  ```
- [ ] 验证命令：`npx vitest run frontend/src/stores/__tests__/wsSubscriptions.test.ts`（预期：全部通过）

**修改文件**：
- `frontend/src/stores/index.ts`

---

## 8. P1-02: SystemSettings Metrics 展示

**优先级**：P1 | **风险**：低 | **依赖**：任务 4（MetricsData 类型 + api.getMetrics()）

### 8.1 编写 SystemSettings Metrics 展示测试

- [ ] 创建测试文件 `frontend/src/pages/system-settings/__tests__/SystemSettings.test.tsx`
- [ ] 测试用例：mock `api.getMetrics()` 返回数据时，渲染运行时间、请求计数、延迟分布
- [ ] 测试用例：Metrics 加载中显示 loading 状态
- [ ] 测试用例：`api.getMetrics()` 抛异常时页面正常渲染，Metrics 区域不显示
- [ ] 验证命令：`npx vitest run frontend/src/pages/system-settings/__tests__/SystemSettings.test.tsx`（预期：测试失败，因 Metrics 区域不存在）

**修改文件**：
- `frontend/src/pages/system-settings/__tests__/SystemSettings.test.tsx`（新建）

### 8.2 修改 SystemSettings 组件

- [ ] 在 `frontend/src/pages/system-settings/SystemSettings.tsx` 第 1 行 import 中新增 `MetricsData` 类型
- [ ] 在第 13 行后新增 state：`const [metrics, setMetrics] = useState<MetricsData | null>(null);`
- [ ] 在第 16 行 useEffect 中新增：`api.getMetrics().then(setMetrics).catch(() => {});`
- [ ] 在系统信息 section（第 126-158 行）后新增系统性能指标 section，展示：
  - 运行时间：将 `uptime_seconds` 格式化为 HH:MM:SS
  - HTTP 请求总数：从 `counters` 中提取 `http_requests_total` 相关 key
  - 认证失败数：从 `counters` 中提取 `auth_failures_total`
  - 限流拒绝数：从 `counters` 中提取 `rate_limit_rejections_total`
  - 请求延迟分布：从 `histograms` 中提取 `http_request_duration_seconds` 的 p50/p95/p99
- [ ] 验证命令：`npx vitest run frontend/src/pages/system-settings/__tests__/SystemSettings.test.tsx`（预期：全部通过）

**修改文件**：
- `frontend/src/pages/system-settings/SystemSettings.tsx`

---

## 9. 全局验证与回归测试

**优先级**：P0 | **风险**：— | **依赖**：任务 1-8 全部完成

### 9.1 前端代码编译验证

- [ ] 运行 TypeScript 编译检查：`npx tsc --noEmit`（预期：无类型错误）
- [ ] 运行前端 lint 检查：`npx oxlint`（预期：无严重错误）

### 9.2 前端全量测试

- [ ] 运行前端全量单元测试：`npx vitest run`（预期：全部通过）
- [ ] 确认测试覆盖范围包含：
  - KillSwitch.test.tsx（P0-01）
  - StartupProgress.test.tsx（P0-02）
  - client.test.ts（P1-02 API）
  - websocket.test.ts（P1-01/P2-01 前置）
  - wsSubscriptions.test.ts（P1-01 + P2-01）
  - SystemSettings.test.tsx（P1-02 页面）

### 9.3 后端全量测试

- [ ] 运行后端全量测试：`python -m pytest tests/ -v`（预期：全部通过）
- [ ] 确认 `test_api_gateway_hmm_state.py`（P2-02）通过
- [ ] 确认已有 `test_hmm_engine.py` 等回归测试通过

### 9.4 对齐审计合规性验证

- [ ] 验证前端组件中无绕过 client.ts 的直接 fetch 调用（除 client.ts 和 _refresh 函数外）：
  ```bash
  grep -rn "fetch(" frontend/src/ --include="*.tsx" --include="*.ts" | grep -v "client.ts" | grep -v "node_modules"
  ```
  预期：仅 `client.ts` 内部有 fetch 调用
- [ ] 验证前端 Store setData 方法与 WS 频道订阅一一对应：
  - useMacroStore.setData → hmm:macro_data 路由 ✓
  - useHmmStore.setState → hmm:regime/hmm:market_data 路由 ✓
  - useObiStore.setData → strategy:obi 路由 ✓
  - useRiskStore.setData → strategy:risk 路由 ✓
- [ ] 验证后端 confidence 默认值为 float 而非 dict：
  ```bash
  grep -n "confidence.*{}" src/infrastructure/api_gateway.py
  ```
  预期：无匹配（已全部改为 0.0）

---

## 任务依赖关系图

```
任务 1 (P0-01 KillSwitch)        ──┐
任务 2 (P0-02 StartupProgress)   ──┤
任务 3 (P2-02 confidence 默认值) ──┤── 第一批（可并行）
任务 4 (P1-02 类型+API)          ──┘
         │
         ▼
任务 5 (WS handler 签名变更)     ──── 第二批
         │
         ├──▶ 任务 6 (P1-01 hmm: 路由)  ──┐
         │                                ├── 第三批（可并行）
         └──▶ 任务 7 (P2-01 strategy: 路由)┘
                  │
任务 4 ──────────▶┼──▶ 任务 8 (P1-02 Metrics 展示) ──── 第四批
                  │
                  ▼
          任务 9 (全量验证) ──── 最终
```

## 修改文件汇总

| 文件路径 | 任务编号 | 修改类型 |
|---------|---------|---------|
| `frontend/src/components/shared/__tests__/KillSwitch.test.tsx` | 1.1 | 新建 |
| `frontend/src/components/shared/KillSwitch.tsx` | 1.2 | 修改 |
| `frontend/src/components/shared/__tests__/StartupProgress.test.tsx` | 2.1 | 新建 |
| `frontend/src/components/shared/StartupProgress.tsx` | 2.2 | 修改 |
| `tests/test_api_gateway_hmm_state.py` | 3.1 | 新建 |
| `src/infrastructure/api_gateway.py` | 3.2 | 修改 |
| `frontend/src/api/__tests__/client.test.ts` | 4.1 | 新建 |
| `frontend/src/types/index.ts` | 4.2 | 修改 |
| `frontend/src/api/client.ts` | 4.3 | 修改 |
| `frontend/src/api/__tests__/websocket.test.ts` | 5.1 | 新建 |
| `frontend/src/api/websocket.ts` | 5.2 | 修改 |
| `frontend/src/stores/__tests__/wsSubscriptions.test.ts` | 6.1 | 新建 |
| `frontend/src/stores/index.ts` | 6.2, 7.2 | 修改 |
| `frontend/src/pages/system-settings/__tests__/SystemSettings.test.tsx` | 8.1 | 新建 |
| `frontend/src/pages/system-settings/SystemSettings.tsx` | 8.2 | 修改 |