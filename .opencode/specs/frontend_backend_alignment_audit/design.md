# 一、需求与存量功能关系分析

## 1.1 需求功能与存量功能对比

### 1.1.1 已实现功能

| 需求功能 | 存量功能 | 代码位置 | 匹配度 |
|---------|---------|---------|--------|
| api.killSwitch() 方法 | 统一客户端已定义 killSwitch 方法 | frontend/src/api/client.ts:131-132 | 100% |
| api.getStartupStatus() 方法 | 统一客户端已定义 getStartupStatus 方法 | frontend/src/api/client.ts:171-172 | 100% |
| useMacroStore 定义 | MacroStore 已定义 data + setData | frontend/src/stores/index.ts:110-117 | 100% |
| MacroIndicator 类型 | 前端类型已定义 vix/dgs10/spx/timestamp | frontend/src/types/index.ts:133-138 | 100% |
| HmmState.confidence 类型 | 前端已改为 number 类型 | frontend/src/types/index.ts:9 | 100% |
| GET /api/v1/metrics 后端端点 | 后端已实现 JSON 格式 metrics 端点 | src/infrastructure/api_gateway.py:880-882 | 100% |
| MetricsRegistry.collect() | 后端已实现指标收集和聚合 | src/infrastructure/metrics.py:58-68 | 100% |
| hmm: 频道 WS 订阅 | 前端已订阅 hmm: 前缀频道 | frontend/src/stores/index.ts:129 | 100% |
| strategy: 频道 WS 订阅 | 前端已订阅 strategy: 前缀频道 | frontend/src/stores/index.ts:130-133 | 100% |
| 后端 hmm:macro_data 发布 | macro_data_client 已发布到 hmm:macro_data | src/layer1_ingestion/macro_data_client.py:158 | 100% |
| WsConnectionManager 频道前缀匹配 | WS 管理器已实现 startsWith 前缀路由 | frontend/src/api/websocket.ts:39-44 | 100% |
| API Gateway psubscribe hmm:* | 后端已订阅 hmm:* 模式并广播 | src/infrastructure/api_gateway.py:25,255 | 100% |
| HudDashboard 消费 macroData | 前端 HUD 已消费 MacroStore 数据 | frontend/src/pages/hud/HudDashboard.tsx:21,112-130 | 100% |
| KillSwitch 后端端点 | POST /api/v1/kill-switch 已实现 | src/infrastructure/api_gateway.py:637-648 | 100% |
| StartupStatus 后端端点 | GET /api/v1/startup/status 已实现 | src/infrastructure/api_gateway.py:743-755 | 100% |
| SystemSettings 页面 | 系统设置页面已实现 | frontend/src/pages/system-settings/SystemSettings.tsx | 100% |

### 1.1.2 需要扩展的功能

| 需求功能 | 存量功能 | 差异说明 | 扩展方向 |
|---------|---------|---------|---------|
| KillSwitch 改用 api.killSwitch() | KillSwitch.tsx 第12行直接 fetch 调用 | 1. 输入差异：直接 fetch 无 token 注入，api.killSwitch() 自动注入；2. 路径差异：硬编码"/api/v1/kill-switch"缺少 API_BASE 前缀；3. 错误处理差异：.catch(() => {}) 静默吞错，统一客户端有 ErrorCodeMapper 映射 | 1. 替换 fetch 为 api.killSwitch()；2. 保留 KillSwitch 静默错误语义（catch 空处理）；3. 删除 KillSwitch.tsx 中无用的 import |
| StartupProgress 改用 api.getStartupStatus() | StartupProgress.tsx 第22-36行手动构造 fetch | 1. 输入差异：手动从 authStore 取 token，api 自动注入；2. 路径差异：手动拼接 API_BASE 与统一客户端重复定义；3. 错误处理差异：无 401 自动刷新，无 ErrorCodeMapper；4. 轮询差异：需保留 10 秒轮询机制 | 1. 替换手动 fetch 为 api.getStartupStatus()；2. 保留 useEffect + setInterval 轮询；3. 删除手动 API_BASE 和 authStore import |
| hmm: 频道子频道精确路由 | stores/index.ts 第129行统一路由到 HmmStore | 1. 当前 hmm: 订阅将所有子频道消息（hmm:regime、hmm:macro_data、hmm:market_data）统一调用 useHmmStore.setState(d)；2. hmm:macro_data 消息的 MacroIndicator 结构与 HmmState 不匹配；3. WS handler 签名仅接收 payload，无法获知完整 channel 名称 | 1. 修改 WsConnectionManager.subscribe 回调签名，增加 channel 参数；2. hmm: 订阅中根据 channel 精确路由：hmm:macro_data → MacroStore，hmm:regime → HmmStore |
| strategy: 频道精确路由 | stores/index.ts 第130-133行字段探测路由 | 1. 当前通过 d.obi / d.margin_ratio 字段探测区分 OBI 和 Risk；2. 消息同时包含两字段时两 Store 都更新；3. WS handler 无法获知完整 channel 名称 | 1. 利用新增 channel 参数，根据完整频道名精确路由；2. strategy:obi → ObiStore，strategy:risk → RiskStore；3. 保留 strategy:intent 等其他子频道的前向兼容 |
| HmmState.confidence 后端默认值 | api_gateway.py 第415行默认 {}、第423行默认 {} | 1. 有数据时 payload.get("confidence", {}) 返回 float，类型正确；2. 无数据时默认值 {}（空 dict）与前端 number 类型不匹配；3. 异常分支（第423行）同样返回 {} | 1. 将第415行默认值从 {} 改为 0.0；2. 将第423行默认值从 {} 改为 0.0 |
| SystemSettings 展示 Metrics | SystemSettings.tsx 已有 health 调用和系统信息区域 | 1. 当前仅调用 api.getHealth() 展示 Redis 连接状态；2. 无 MetricsData 类型定义；3. 无 api.getMetrics() 方法；4. 系统信息区域无运行时间、请求计数、延迟分布展示 | 1. 新增 MetricsData 接口到 types/index.ts；2. 新增 api.getMetrics() 到 client.ts；3. SystemSettings 增加系统性能指标区域 |

### 1.1.3 需要新增的功能或接口

#### 前端新增

| 功能/接口 | 所属模块 | 输入 | 输出 | 核心逻辑 | 依赖 |
|----------|---------|------|------|---------|------|
| MetricsData 接口 | types/index.ts | — | TypeScript interface | 定义 uptime_seconds/counters/gauges/histograms 字段结构 | 后端 MetricsRegistry.collect() 返回结构 |
| HistogramStats 接口 | types/index.ts | — | TypeScript interface | 定义 count/sum/avg/p50/p95/p99 字段 | MetricsData.histograms 字段类型 |
| api.getMetrics() | api/client.ts | 无参数 | Promise\<MetricsData\> | 调用 GET /api/v1/metrics，返回 MetricsRegistry JSON 数据 | 统一客户端 request 函数 |
| WsConnectionManager.subscribe 回调签名变更 | api/websocket.ts | handler 增加 channel 参数 | — | onmessage 中传递 (payload, channel) 给 handler | 现有 WS 消息解析逻辑 |
| SystemSettings Metrics 展示区 | pages/system-settings/SystemSettings.tsx | MetricsData | JSX 渲染 | 展示 uptime/counters/gauges/histograms | api.getMetrics()、MetricsData 类型 |

#### 后端新增

无新增端点或接口。后端仅需修改 `api_gateway.py` 中 `get_hmm_state` 的默认值。

## 1.2 存量功能详细分析

### 1.2.1 统一 API 客户端（client.ts）

**接口契约**：
- `request<T>(path, options?)` → `Promise<T>`：统一请求函数，自动注入 Bearer token、401 自动刷新、ErrorCodeMapper 映射
- `api.killSwitch()` → `request<{ok: boolean}>("/kill-switch", {method: "POST"})`：已定义，KillSwitch 组件未使用
- `api.getStartupStatus()` → `request<any>("/startup/status")`：已定义，StartupProgress 组件未使用

**业务规则**：
- Token 注入：从 `useAuthStore.getState().accessToken` 自动获取并注入 `Authorization: Bearer {token}`
- 401 刷新：收到 401 且 path 不以 `/auth/` 开头时，自动调用 `_doRefresh()` 刷新 token 并重试
- 错误映射：非 200 响应通过 `mapErrorCode(code, status)` 映射为中文错误消息
- API_BASE：从 `import.meta.env.VITE_API_BASE || "http://localhost:8000/api/v1"` 统一获取

**扩展点**：
- `request<T>()` 为通用函数，新增 API 方法仅需在 `api` 对象中添加一行调用

**约束**：
- `_doRefresh()` 使用互斥锁（`_isRefreshing` + `_refreshPromise`）防止并发刷新
- 401 刷新失败后调用 `clearTokens()` 并跳转 `/login`

### 1.2.2 WS 连接管理器（websocket.ts）

**接口契约**：
- `connect()` → void：建立 WS 连接，URL 拼接 token 参数
- `subscribe(channel, handler)` → unsubscribe 函数：注册前缀匹配的消息处理器
- `disconnect()` → void：关闭连接

**业务规则**：
- 消息路由：`channel.startsWith(prefix)` 前缀匹配，匹配到的 handler 接收 `payload`（`msg.payload ?? msg`）
- 重连策略：指数退避，最大 10 次，4401 认证失败不重连
- 心跳：服务端 ping/pong，客户端不主动发送

**扩展点**：
- `subscribe` 的 handler 签名为 `(data: any) => void`，当前仅传递 payload

**约束**：
- **关键约束**：handler 仅接收 payload，无法获知完整 channel 名称。这是 P1-01 和 P2-01 问题的根本原因——hmm: 和 strategy: 频道的 handler 无法区分子频道消息
- 修改 handler 签名为 `(data: any, channel: string) => void` 是必须的前置变更

### 1.2.3 WS 订阅初始化（stores/index.ts initWsSubscriptions）

**接口契约**：
- `initWsSubscriptions()` → void：注册所有 WS 频道订阅

**业务规则**：
- hmm: → useHmmStore.setState(d)：**缺陷**——所有 hmm: 子频道消息统一路由到 HmmStore
- strategy: → 字段探测路由：**缺陷**——d.obi / d.margin_ratio 字段探测，非 channel 名称路由
- rl: → 字段探测路由：hmm_smoothing_coefficient / current_window / Array.isArray
- nlp: → useNlpStore.setData(d)
- ob: → useOrderBookStore.updateBook(d)
- system: → 字段探测路由：level / symbol+side
- system:alert → useAlertStore.addAlert(d)

**扩展点**：
- hmm: 和 strategy: 需要基于 channel 名称的精确路由

**约束**：
- 现有 handler 签名 `(d: any) => void`，修改为 `(d: any, channel: string) => void` 后需更新所有 handler

### 1.2.4 后端 API Gateway（api_gateway.py）

**接口契约**：
- `GET /api/v1/hmm/state` → HmmState JSON：从 Redis `hmm:regime` 读取，默认返回均匀概率
- `GET /api/v1/metrics` → MetricsRegistry.collect() JSON：返回 uptime_seconds/counters/gauges/histograms
- `POST /api/v1/kill-switch` → `{ok: boolean}`：发布 `system:kill_switch` 到 Redis
- `GET /api/v1/startup/status` → StartupStatus JSON：从 Redis `startup:status` 读取

**业务规则**：
- Redis Pub/Sub 监听：psubscribe `ob:*`, `hmm:*`, `strategy:*`, `rl:*`, `nlp:*`, `system:*`
- 消息广播格式：`{"channel": channel, "payload": payload}`，channel 为完整频道名（如 `hmm:macro_data`）
- 认证中间件：除 `_PUBLIC_PATHS` 外所有路径需 Bearer token

**扩展点**：
- `get_hmm_state` 默认值可配置

**约束**：
- `_PUBLIC_PATHS` 包含 `/metrics`（Prometheus 格式）但不包含 `/api/v1/metrics`（JSON 格式需认证）
- `confidence` 默认值 `{}` 在第415行和第423行两处出现

### 1.2.5 MetricsRegistry（metrics.py）

**接口契约**：
- `collect()` → `{uptime_seconds, counters, gauges, histograms}`：返回所有指标聚合数据
- `inc_counter(name, value, labels?)` → void：递增计数器
- `set_gauge(name, value, labels?)` → void：设置仪表盘值
- `observe_histogram(name, value, labels?)` → void：记录直方图观测值

**业务规则**：
- histogram 统计：自动计算 count/sum/avg/p50/p95/p99
- 数据截断：histogram 最多保留 10000 条观测值，超出后截断为最近 5000 条
- key 命名：带 labels 的 key 格式为 `name{label1="val1",label2="val2"}`

**约束**：
- collect() 返回的 histograms 中 key 包含 labels 信息，前端需注意 key 格式

# 二、增量设计方案

## 2.1 实现模型

### 2.1.1 上下文视图

```plantuml
@startuml
left to right direction

rectangle "前端" as fe {
  component "KillSwitch" as ks
  component "StartupProgress" as sp
  component "SystemSettings" as ss
  component "initWsSubscriptions" as ws_sub
  component "WsConnectionManager" as ws_mgr
  component "api (client.ts)" as api
}

rectangle "后端" as be {
  component "API Gateway" as gw
  component "MetricsRegistry" as mr
  component "MacroDataClient" as macro
}

cloud "Redis Pub/Sub" as redis

ks --> api : api.killSwitch()
sp --> api : api.getStartupStatus()
ss --> api : api.getMetrics()
ws_sub --> ws_mgr : subscribe(prefix, handler)
api --> gw : HTTP (Bearer token)
ws_mgr --> gw : WS (token query param)
macro --> redis : PUBLISH hmm:macro_data
redis --> gw : psubscribe(hmm:*)
gw --> ws_mgr : broadcast({channel, payload})

@enduml
```

### 2.1.2 服务/组件总体架构

```plantuml
@startuml

package "前端修改范围" {
  component "KillSwitch.tsx" as ks <<P0-01>>
  component "StartupProgress.tsx" as sp <<P0-02>>
  component "websocket.ts" as ws <<P1-01/P2-01 前置>>
  component "stores/index.ts" as stores <<P1-01/P2-01>>
  component "types/index.ts" as types <<P1-02>>
  component "client.ts" as client <<P1-02>>
  component "SystemSettings.tsx" as ss <<P1-02>>
}

package "后端修改范围" {
  component "api_gateway.py" as gw <<P2-02>>
}

ks ..> client : 改用 api.killSwitch()
sp ..> client : 改用 api.getStartupStatus()
ws ..> stores : handler 增加 channel 参数
stores ..> ws : 精确路由 hmm:/strategy:
types ..> client : 新增 MetricsData 接口
client ..> ss : 新增 api.getMetrics()
ss ..> client : 调用 getMetrics()
gw ..> gw : confidence 默认值 {} → 0.0

@enduml
```

### 2.1.3 实现设计文档

#### P0-01: KillSwitch 组件改用统一客户端

**修改前/修改后对照表**：

| 文件 | 行号 | 修改前 | 修改后 | 说明 |
|------|------|--------|--------|------|
| KillSwitch.tsx | 1 | `import { useState } from "react";` | `import { useState } from "react";\nimport { api } from "../../api/client";` | 新增 api import |
| KillSwitch.tsx | 12 | `fetch("/api/v1/kill-switch", { method: "POST" }).catch(() => {});` | `api.killSwitch().catch(() => {});` | 替换直接 fetch 为统一客户端调用 |

**完整修改后代码（KillSwitch.tsx）**：

```
import { useState } from "react";
import { api } from "../../api/client";

export function KillSwitch() {
  const [confirming, setConfirming] = useState(false);

  const handleClick = () => {
    if (!confirming) {
      setConfirming(true);
      setTimeout(() => setConfirming(false), 3000);
      return;
    }
    api.killSwitch().catch(() => {});
    setConfirming(false);
  };

  return (
    <button
      onClick={handleClick}
      className={`font-data-md text-data-md font-bold px-4 py-1.5 uppercase tracking-widest border transition-colors ${
        confirming
          ? "bg-kill text-white border-red-800 shadow-[inset_0_0_10px_rgba(0,0,0,0.5)]"
          : "bg-kill/80 text-white border-kill hover:bg-kill"
      }`}
    >
      {confirming ? "CONFIRM KILL" : "KILL SWITCH"}
    </button>
  );
}
```

**设计决策**：
- 保留 `.catch(() => {})` 静默错误处理，与 spec 5.1.1 规则4一致——紧急停机操作失败不应弹出错误提示
- `api.killSwitch()` 内部已处理：API_BASE 拼接、Bearer token 注入、401 自动刷新
- 无需修改 JSX 渲染逻辑

**影响范围**：仅 KillSwitch.tsx，无跨组件影响
**风险**：低。api.killSwitch() 已在 client.ts 中定义，仅替换调用方式

---

#### P0-02: StartupProgress 组件改用统一客户端

**修改前/修改后对照表**：

| 文件 | 行号 | 修改前 | 修改后 | 说明 |
|------|------|--------|--------|------|
| StartupProgress.tsx | 1 | `import { useState, useEffect } from "react";` | `import { useState, useEffect } from "react";\nimport { api } from "../../api/client";` | 新增 api import |
| StartupProgress.tsx | 3-8 | `interface StartupStep {...}\ninterface StartupStatus {...}` | 保留 StartupStep，删除 StartupStatus（使用 api 返回类型推断） | 减少冗余类型定义 |
| StartupProgress.tsx | 22-36 | 手动构造 fetch（API_BASE + authStore + headers + fetch） | `const data = await api.getStartupStatus();\nsetStatus(data);` | 简化为统一客户端调用 |
| StartupProgress.tsx | 33 | `catch {}` | `catch { /* 统一客户端已处理错误 */ }` | 保留 catch 但语义更清晰 |

**完整修改后代码（StartupProgress.tsx）**：

```
import { useState, useEffect } from "react";
import { api } from "../../api/client";

interface StartupStep {
  step_name: string;
  passed: boolean;
  error_message: string;
  duration_ms: number;
}

interface StartupStatus {
  all_passed: boolean;
  degraded_mode: boolean;
  steps: StartupStep[];
  timestamp: number;
}

export function StartupProgress() {
  const [status, setStatus] = useState<StartupStatus | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchStatus = async () => {
      try {
        const data = await api.getStartupStatus();
        setStatus(data);
      } catch {
        // 统一客户端已处理 401 刷新和错误映射
      } finally {
        setLoading(false);
      }
    };
    fetchStatus();
    const interval = setInterval(fetchStatus, 10000);
    return () => clearInterval(interval);
  }, []);

  if (loading) {
    return (
      <div className="flex flex-col gap-2 p-3 border border-outline-variant bg-surface-container">
        <span className="font-data-sm text-data-sm text-on-surface-variant">Checking startup status...</span>
      </div>
    );
  }

  if (!status) {
    return (
      <div className="flex flex-col gap-2 p-3 border border-outline-variant bg-surface-container">
        <span className="font-data-sm text-data-sm text-kill">Startup status unavailable</span>
      </div>
    );
  }

  const passedCount = status.steps.filter((s) => s.passed).length;
  const totalCount = status.steps.length;
  const progressPct = totalCount > 0 ? (passedCount / totalCount) * 100 : 0;

  return (
    <div className="flex flex-col gap-2 p-3 border border-outline-variant bg-surface-container">
      <div className="flex items-center justify-between">
        <span className="font-data-sm text-data-sm text-primary font-bold">STARTUP STATUS</span>
        <span className={`font-label-xs text-label-xs ${status.all_passed ? "text-secondary" : status.degraded_mode ? "text-tertiary" : "text-kill"}`}>
          {status.all_passed ? "ALL PASSED" : status.degraded_mode ? "DEGRADED" : "FAILED"}
        </span>
      </div>
      <div className="h-1 bg-outline-variant w-full">
        <div
          className={`h-full ${status.all_passed ? "bg-secondary" : status.degraded_mode ? "bg-tertiary" : "bg-kill"}`}
          style={{ width: `${progressPct}%` }}
        />
      </div>
      <div className="flex flex-col gap-1">
        {status.steps.map((step, i) => (
          <div key={i} className="flex items-center gap-2">
            <span className={`material-symbols-outlined text-[14px] ${step.passed ? "text-secondary" : "text-kill"}`}>
              {step.passed ? "check_circle" : "cancel"}
            </span>
            <span className="font-data-sm text-data-sm text-on-surface-variant">{step.step_name}</span>
            {!step.passed && step.error_message && (
              <span className="font-data-sm text-data-sm text-kill">{step.error_message}</span>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
```

**设计决策**：
- 保留 StartupStep 接口定义（api.getStartupStatus() 返回类型为 `any`，局部类型仍需保留以确保类型安全）
- 保留 10 秒轮询（`setInterval(fetchStatus, 10000)`），与 spec 5.1.1 规则3一致
- catch 块保留空处理，与原有行为一致——启动状态获取失败时显示 "Startup status unavailable"
- 删除手动 `API_BASE`、`authStore` import、手动 headers 构造——这些由统一客户端自动处理

**影响范围**：仅 StartupProgress.tsx，无跨组件影响
**风险**：低。api.getStartupStatus() 已在 client.ts 中定义

---

#### P1-01/P2-01 前置变更: WsConnectionManager handler 签名变更

**修改前/修改后对照表**：

| 文件 | 行号 | 修改前 | 修改后 | 说明 |
|------|------|--------|--------|------|
| websocket.ts | 4 | `type MessageHandler = (data: any) => void;` | `type MessageHandler = (data: any, channel: string) => void;` | handler 增加 channel 参数 |
| websocket.ts | 42 | `try { h(payload); } catch {}` | `try { h(payload, channel); } catch {}` | 传递 channel 给 handler |

**完整修改后代码（websocket.ts 关键变更部分）**：

```
type MessageHandler = (data: any, channel: string) => void;
```

```
// onmessage 中
for (const [prefix, handlers] of this.handlers) {
  if (channel.startsWith(prefix)) {
    handlers.forEach((h) => {
      try { h(payload, channel); } catch {}
    });
  }
}
```

**设计决策**：
- handler 签名从 `(data: any) => void` 改为 `(data: any, channel: string) => void`
- JavaScript 中函数忽略多余参数是安全的，现有 handler `(d) => ...` 无需修改即可继续工作
- 新 handler 可选择使用 channel 参数进行精确路由
- channel 为后端广播的完整频道名（如 `hmm:macro_data`、`strategy:obi`），由 api_gateway.py 第255行 `{"channel": channel, "payload": payload}` 提供

**影响范围**：websocket.ts 类型定义 + onmessage 处理逻辑
**风险**：低。JS 函数忽略多余参数是语言特性，现有 handler 无需修改

---

#### P1-01: MacroStore WS 订阅补全 + hmm: 频道精确路由

**修改前/修改后对照表**：

| 文件 | 行号 | 修改前 | 修改后 | 说明 |
|------|------|--------|--------|------|
| stores/index.ts | 129 | `wsManager.subscribe("hmm:", (d) => useHmmStore.getState().setState(d));` | `wsManager.subscribe("hmm:", (d, ch) => {\n  if (ch === "hmm:macro_data") {\n    useMacroStore.getState().setData(d);\n  } else {\n    useHmmStore.getState().setState(d);\n  }\n});` | hmm: 频道精确路由 |

**设计决策**：
- hmm:macro_data → useMacroStore.setData(d)：MacroIndicator 结构 {vix, dgs10, spx, timestamp}
- hmm:regime / hmm:market_data / 其他 hmm: 子频道 → useHmmStore.setState(d)：HmmState 结构
- 使用 `ch === "hmm:macro_data"` 精确匹配，避免字段探测
- 不新增独立的 `wsManager.subscribe("hmm:macro_data", ...)` 订阅——因为 `hmm:macro_data` 以 `hmm:` 开头，同一消息会被两个 handler 各处理一次

**路由逻辑说明**：

```
hmm: 频道路由规则：
├── hmm:macro_data  → useMacroStore.setData(d)   // 宏观指标数据
├── hmm:regime      → useHmmStore.setState(d)     // HMM 状态数据
├── hmm:market_data → useHmmStore.setState(d)     // 市场数据（归入 HmmStore）
└── hmm:* (其他)    → useHmmStore.setState(d)     // 默认路由到 HmmStore
```

**影响范围**：stores/index.ts 的 initWsSubscriptions 函数
**风险**：中。需验证 hmm:macro_data 消息的 payload 结构与 MacroIndicator 接口匹配

---

#### P2-01: strategy: 频道精确路由

**修改前/修改后对照表**：

| 文件 | 行号 | 修改前 | 修改后 | 说明 |
|------|------|--------|--------|------|
| stores/index.ts | 130-133 | `wsManager.subscribe("strategy:", (d) => {\n  if (d.obi !== undefined) useObiStore.getState().setData(d);\n  if (d.margin_ratio !== undefined) useRiskStore.getState().setData(d);\n});` | `wsManager.subscribe("strategy:", (d, ch) => {\n  if (ch === "strategy:obi") {\n    useObiStore.getState().setData(d);\n  } else if (ch === "strategy:risk") {\n    useRiskStore.getState().setData(d);\n  }\n});` | strategy: 频道基于 channel 名称精确路由 |

**设计决策**：
- strategy:obi → useObiStore.setData(d)：OBI 数据 {value, sniper_mode, timestamp}
- strategy:risk → useRiskStore.setData(d)：Risk 数据 {margin_ratio, margin_ratio_max, net_delta, net_delta_max, timestamp}
- 使用 `ch === "strategy:obi"` / `ch === "strategy:risk"` 精确匹配，消除字段探测歧义
- strategy:intent 等其他子频道暂不路由（无对应 Store），消息被忽略
- **前向兼容**：如果后端新增 strategy:xxx 子频道，只需在 else-if 链中添加对应路由

**路由逻辑说明**：

```
strategy: 频道路由规则：
├── strategy:obi    → useObiStore.setData(d)     // OBI 微执行指标
├── strategy:risk   → useRiskStore.setData(d)    // 风控指标
├── strategy:intent → (暂不路由，无对应 Store)     // 策略意图
└── strategy:* (其他) → (暂不路由)                 // 未来扩展
```

**影响范围**：stores/index.ts 的 initWsSubscriptions 函数
**风险**：中。需确认后端实际发布的 strategy: 子频道名称是否为 strategy:obi 和 strategy:risk

---

#### P1-02: Metrics 端点前端对接

**修改前/修改后对照表**：

| 文件 | 行号 | 修改前 | 修改后 | 说明 |
|------|------|--------|--------|------|
| types/index.ts | 187 (末尾) | `export type WsChannel = ...` | 新增 HistogramStats 和 MetricsData 接口 | 新增类型定义 |
| client.ts | 1 | `import type { SystemStatus, HmmState, ... }` | 在 import 中新增 MetricsData | 新增类型引用 |
| client.ts | 181 (api 对象末尾) | `getHealth: () => ...` | 新增 `getMetrics: () => request<MetricsData>("/metrics"),` | 新增 API 方法 |
| SystemSettings.tsx | 1-6 | 现有 import | 新增 MetricsData 类型 import | 新增类型引用 |
| SystemSettings.tsx | 13 | `const [health, setHealth] = ...` | 新增 `const [metrics, setMetrics] = useState<MetricsData \| null>(null);` | 新增 metrics state |
| SystemSettings.tsx | 15-17 | `useEffect(() => { api.getHealth()... }, []);` | 在 useEffect 中新增 `api.getMetrics().then(setMetrics).catch(() => {});` | 新增 metrics 获取 |
| SystemSettings.tsx | 126-158 | 系统信息 section | 在系统信息 section 后新增系统性能指标 section | 新增 Metrics 展示 |

**新增类型定义（types/index.ts）**：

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

**新增 API 方法（client.ts）**：

```typescript
// 在 api 对象中新增
getMetrics: () =>
  request<MetricsData>("/metrics"),
```

**SystemSettings.tsx Metrics 展示区设计**：

在系统信息 section（右侧列）下方新增系统性能指标 section，展示以下内容：
- 运行时间：将 uptime_seconds 格式化为 HH:MM:SS
- HTTP 请求总数：从 counters 中提取 `http_requests_total` 相关 key
- 认证失败数：从 counters 中提取 `auth_failures_total`
- 限流拒绝数：从 counters 中提取 `rate_limit_rejections_total`
- 请求延迟分布：从 histograms 中提取 `http_request_duration_seconds` 的 p50/p95/p99

**影响范围**：types/index.ts、client.ts、SystemSettings.tsx
**风险**：低。新增功能，不影响现有代码

---

#### P2-02: HmmState.confidence 后端默认值类型对齐

**修改前/修改后对照表**：

| 文件 | 行号 | 修改前 | 修改后 | 说明 |
|------|------|--------|--------|------|
| api_gateway.py | 415 | `"confidence": payload.get("confidence", {}),` | `"confidence": payload.get("confidence", 0.0),` | 默认值从空 dict 改为 0.0 |
| api_gateway.py | 423 | `"confidence": {},` | `"confidence": 0.0,` | 异常分支默认值从空 dict 改为 0.0 |

**设计决策**：
- `0.0` 的语义为"无置信度信息"，与空 dict `{}` 的语义相同但类型正确
- 前端 HmmState.confidence 已为 `number` 类型，无需额外修改
- 当 confidence 为 0.0 时，HudDashboard 可选择显示"无数据"提示而非 0%

**影响范围**：仅 api_gateway.py 的 get_hmm_state 函数
**风险**：低。仅修改默认值，不影响有 Redis 数据时的正常返回

---

### 2.1.4 修改依赖关系与执行顺序

```plantuml
@startuml
skinparam activityBackgroundColor #f8f9fa
skinparam activityBorderColor #333

start
:P0-01: KillSwitch 改用 api.killSwitch();
:P0-02: StartupProgress 改用 api.getStartupStatus();
note right: P0-01/P0-02 无依赖，可并行

:前置变更: WsConnectionManager\nhandler 签名增加 channel 参数;
note right: P1-01/P2-01 的前置依赖

:P1-01: hmm: 频道精确路由\n(hmm:macro_data → MacroStore);
:P2-01: strategy: 频道精确路由\n(strategy:obi/risk);
note right: P1-01/P2-01 依赖前置变更，可并行

:P1-02: Metrics 端点前端对接\n(类型 + API + 页面);
:P2-02: confidence 默认值 {} → 0.0;
note right: P1-02/P2-02 无依赖，可并行

stop

@enduml
```

**执行顺序**：
1. **第一批（可并行）**：P0-01、P0-02、P2-02、P1-02 类型定义和 API 方法
2. **第二批（依赖前置变更）**：websocket.ts handler 签名变更
3. **第三批（依赖第二批）**：P1-01 hmm: 路由、P2-01 strategy: 路由
4. **第四批（依赖 P1-02 API）**：SystemSettings Metrics 展示

## 2.2 接口设计

### 2.2.1 总体设计

| 接口分类 | 接口名称 | 稳定性 | 变更类型 | 说明 |
|---------|---------|--------|---------|------|
| REST API | GET /api/v1/metrics | 稳定 | 前端新增调用 | 后端已实现，前端新增 api.getMetrics() |
| REST API | POST /api/v1/kill-switch | 稳定 | 前端调用方式变更 | 从直接 fetch 改为 api.killSwitch() |
| REST API | GET /api/v1/startup/status | 稳定 | 前端调用方式变更 | 从手动 fetch 改为 api.getStartupStatus() |
| REST API | GET /api/v1/hmm/state | 稳定 | 后端默认值变更 | confidence 默认值 {} → 0.0 |
| WS 消息 | hmm:macro_data | 稳定 | 前端路由变更 | 从 HmmStore 改为 MacroStore |
| WS 消息 | strategy:obi / strategy:risk | 稳定 | 前端路由变更 | 从字段探测改为 channel 名称路由 |
| 前端内部 | WsConnectionManager.subscribe | 实验 | 签名变更 | handler 增加 channel 参数 |
| 前端内部 | MetricsData / HistogramStats | 稳定 | 新增类型 | 与后端 collect() 对齐 |

### 2.2.2 接口清单

#### api.killSwitch()

```
接口签名: api.killSwitch(): Promise<{ok: boolean}>
```

- **业务说明**：紧急停机操作，发送 POST /api/v1/kill-switch，后端发布 system:kill_switch 到 Redis
- **前置条件**：用户已登录，accessToken 有效
- **后置条件**：后端收到请求后发布 Redis 消息，所有服务收到停机信号
- **异常映射**：
  - TOKEN_EXPIRED → 自动刷新 token 并重试
  - 刷新失败 → 清除 token 并跳转 /login
  - 其他错误 → KillSwitch 组件静默处理（.catch(() => {})）
- **调用示例**：
  ```typescript
  api.killSwitch().catch(() => {});
  ```

#### api.getStartupStatus()

```
接口签名: api.getStartupStatus(): Promise<StartupStatus>
```

- **业务说明**：获取系统启动检查状态，包括各步骤通过情况和降级模式
- **前置条件**：用户已登录
- **后置条件**：StartupProgress 组件更新状态显示
- **异常映射**：
  - TOKEN_EXPIRED → 自动刷新 token 并重试
  - 其他错误 → catch 块处理，显示 "Startup status unavailable"
- **调用示例**：
  ```typescript
  const data = await api.getStartupStatus();
  setStatus(data);
  ```

#### api.getMetrics()

```
接口签名: api.getMetrics(): Promise<MetricsData>
```

- **业务说明**：获取系统性能指标，包括运行时间、请求计数、延迟分布等
- **前置条件**：用户已登录，accessToken 有效
- **后置条件**：SystemSettings 页面更新 Metrics 展示区域
- **异常映射**：
  - TOKEN_EXPIRED → 自动刷新 token 并重试
  - 其他错误 → catch 块静默处理，Metrics 区域不显示
- **调用示例**：
  ```typescript
  api.getMetrics().then(setMetrics).catch(() => {});
  ```

#### WsConnectionManager.subscribe（签名变更）

```
接口签名: subscribe(channel: string, handler: (data: any, channel: string) => void): () => void
```

- **业务说明**：注册 WS 频道前缀匹配的消息处理器，handler 现在接收完整 channel 名称
- **前置条件**：WS 连接已建立
- **后置条件**：匹配频道前缀的消息到达时，handler 被调用并传入 (payload, fullChannelName)
- **异常映射**：handler 内部异常被 try-catch 静默吞掉
- **调用示例**：
  ```typescript
  // 旧用法（仍然兼容，忽略 channel 参数）
  wsManager.subscribe("hmm:", (d) => useHmmStore.getState().setState(d));
  
  // 新用法（利用 channel 参数精确路由）
  wsManager.subscribe("hmm:", (d, ch) => {
    if (ch === "hmm:macro_data") useMacroStore.getState().setData(d);
    else useHmmStore.getState().setState(d);
  });
  ```

## 2.3 数据模型

### 2.3.1 设计目标

1. **MetricsData 接口**：与后端 MetricsRegistry.collect() 返回结构完全对齐，支持前端展示系统性能指标
2. **HmmState.confidence 默认值**：后端默认值类型与前端 TypeScript 接口定义一致，消除运行时类型不匹配
3. **WS 频道路由数据完整性**：hmm:macro_data 消息正确路由到 MacroStore，strategy: 子频道消息根据 channel 名称精确路由

### 2.3.2 模型实现

#### 新增前端类型模型

```plantuml
@startuml

class HistogramStats {
  count: number
  sum: number
  avg: number
  p50: number
  p95: number
  p99: number
}

class MetricsData {
  uptime_seconds: number
  counters: Record<string, number>
  gauges: Record<string, number>
  histograms: Record<string, HistogramStats>
}

MetricsData *-- HistogramStats : histograms

class MacroIndicator {
  vix: number
  dgs10: number
  spx: number
  timestamp: number
}

class HmmState {
  probabilities: Object
  current_regime: string
  confidence: number
  timestamp: number
}

note right of HmmState::confidence
  后端默认值已从 {} 改为 0.0
  类型与前端 number 一致
end note

@enduml
```

#### WS 频道路由模型

```plantuml
@startuml

rectangle "后端 Redis Pub/Sub 频道" as channels {
  card "hmm:macro_data" as hmm_macro
  card "hmm:regime" as hmm_regime
  card "hmm:market_data" as hmm_market
  card "strategy:obi" as strat_obi
  card "strategy:risk" as strat_risk
  card "strategy:intent" as strat_intent
}

rectangle "前端 Store 路由" as stores {
  card "useMacroStore" as macro_store
  card "useHmmStore" as hmm_store
  card "useObiStore" as obi_store
  card "useRiskStore" as risk_store
}

hmm_macro --> macro_store : setData(d)
hmm_regime --> hmm_store : setState(d)
hmm_market --> hmm_store : setState(d)
strat_obi --> obi_store : setData(d)
strat_risk --> risk_store : setData(d)
strat_intent --> null : (暂不路由)

@enduml
```

#### 后端 HmmState 默认值变更

| 字段 | 修改前默认值 | 修改后默认值 | 类型 |
|------|------------|------------|------|
| confidence | `{}` (空 dict) | `0.0` (float) | number |
| probabilities | `{"panic": 0.25, "bull_trend": 0.25, "chop": 0.25, "bubble": 0.25}` | 不变 | Record |
| current_regime | `"chop"` | 不变 | string |
| timestamp | `time.time()` | 不变 | number |

## 2.4 TDD 测试设计

### 2.4.1 测试优先级与策略

每个修改项必须遵循 TDD 纪律：**先写失败测试 → 实现修改 → 测试通过**。

#### P0-01 测试：KillSwitch 组件

| 测试用例 | 测试类型 | 前置条件 | 验证点 |
|---------|---------|---------|--------|
| KillSwitch 点击确认后调用 api.killSwitch() | 单元测试 (vitest) | mock api.killSwitch | 验证 api.killSwitch 被调用1次 |
| KillSwitch 错误时静默处理 | 单元测试 (vitest) | mock api.killSwitch 抛出异常 | 验证无 AlertModal 弹出、无 console.error |
| KillSwitch 首次点击进入确认状态 | 单元测试 (vitest) | 渲染组件 | 验证按钮文本变为 "CONFIRM KILL" |
| KillSwitch 确认状态3秒后自动取消 | 单元测试 (vitest) | 渲染组件，点击按钮 | 验证 3000ms 后按钮恢复 "KILL SWITCH" |

#### P0-02 测试：StartupProgress 组件

| 测试用例 | 测试类型 | 前置条件 | 验证点 |
|---------|---------|---------|--------|
| StartupProgress 挂载时调用 api.getStartupStatus() | 单元测试 (vitest) | mock api.getStartupStatus | 验证 api.getStartupStatus 被调用1次 |
| StartupProgress 10秒轮询 | 单元测试 (vitest) | mock api.getStartupStatus，fake timer | 验证 10000ms 后再次调用 |
| StartupProgress 渲染启动步骤 | 单元测试 (vitest) | mock 返回 StartupStatus 数据 | 验证步骤列表正确渲染 |
| StartupProgress 错误时显示 unavailable | 单元测试 (vitest) | mock api.getStartupStatus 抛出异常 | 验证显示 "Startup status unavailable" |

#### P1-01 测试：MacroStore WS 订阅

| 测试用例 | 测试类型 | 前置条件 | 验证点 |
|---------|---------|---------|--------|
| hmm:macro_data 消息路由到 MacroStore | 单元测试 (vitest) | 模拟 WS 消息 {channel: "hmm:macro_data", payload: {vix, dgs10, spx, timestamp}} | 验证 useMacroStore.data 更新 |
| hmm:regime 消息路由到 HmmStore | 单元测试 (vitest) | 模拟 WS 消息 {channel: "hmm:regime", payload: {...}} | 验证 useHmmStore.state 更新 |
| hmm:macro_data 不污染 HmmStore | 单元测试 (vitest) | 模拟 WS 消息 hmm:macro_data | 验证 useHmmStore.state 未被 MacroIndicator 数据覆盖 |

#### P2-01 测试：strategy: 频道精确路由

| 测试用例 | 测试类型 | 前置条件 | 验证点 |
|---------|---------|---------|--------|
| strategy:obi 消息仅路由到 ObiStore | 单元测试 (vitest) | 模拟 WS 消息 {channel: "strategy:obi", payload: {obi, sniper_mode, timestamp}} | 验证 useObiStore.data 更新，useRiskStore.data 未更新 |
| strategy:risk 消息仅路由到 RiskStore | 单元测试 (vitest) | 模拟 WS 消息 {channel: "strategy:risk", payload: {margin_ratio, ...}} | 验证 useRiskStore.data 更新，useObiStore.data 未更新 |
| strategy:intent 消息不路由到任何 Store | 单元测试 (vitest) | 模拟 WS 消息 {channel: "strategy:intent", payload: {...}} | 验证 ObiStore 和 RiskStore 均未更新 |

#### P1-02 测试：Metrics 端点

| 测试用例 | 测试类型 | 前置条件 | 验证点 |
|---------|---------|---------|--------|
| api.getMetrics() 返回 MetricsData | 单元测试 (vitest) | mock request 函数 | 验证返回类型包含 uptime_seconds/counters/gauges/histograms |
| SystemSettings 渲染 Metrics 数据 | 组件测试 (vitest) | mock api.getMetrics 返回数据 | 验证运行时间、请求计数等正确显示 |
| Metrics 加载中显示 loading 状态 | 组件测试 (vitest) | mock api.getMetrics pending | 验证显示加载指示器 |
| Metrics 加载失败不崩溃 | 组件测试 (vitest) | mock api.getMetrics 抛出异常 | 验证页面正常渲染，Metrics 区域不显示 |

#### P2-02 测试：confidence 默认值

| 测试用例 | 测试类型 | 前置条件 | 验证点 |
|---------|---------|---------|--------|
| Redis 无数据时 confidence 为 0.0 | 集成测试 (pytest) | Redis 无 hmm:regime 数据 | 验证 GET /api/v1/hmm/state 返回 confidence: 0.0 |
| Redis 有数据时 confidence 透传 | 集成测试 (pytest) | Redis 有 hmm:regime 数据，confidence=0.85 | 验证返回 confidence: 0.85 |
| confidence 类型为 float 而非 dict | 集成测试 (pytest) | Redis 无数据 | 验证 type(response["confidence"]) is float |

### 2.4.2 测试文件规划

| 测试文件 | 覆盖问题 | 测试框架 |
|---------|---------|---------|
| frontend/src/components/shared/__tests__/KillSwitch.test.tsx | P0-01 | vitest + @testing-library/react |
| frontend/src/components/shared/__tests__/StartupProgress.test.tsx | P0-02 | vitest + @testing-library/react |
| frontend/src/stores/__tests__/wsSubscriptions.test.ts | P1-01, P2-01 | vitest |
| frontend/src/api/__tests__/client.test.ts | P1-02 | vitest |
| frontend/src/pages/system-settings/__tests__/SystemSettings.test.tsx | P1-02 | vitest + @testing-library/react |
| tests/test_api_gateway_hmm_state.py | P2-02 | pytest + httpx |

## 2.5 修改影响范围与风险评估

### 2.5.1 修改影响矩阵

| 问题编号 | 修改文件 | 修改类型 | 影响范围 | 风险等级 | 风险说明 |
|---------|---------|---------|---------|---------|---------|
| P0-01 | KillSwitch.tsx | 调用方式替换 | 仅 KillSwitch 组件 | 低 | api.killSwitch() 已定义，仅替换调用 |
| P0-02 | StartupProgress.tsx | 调用方式替换 | 仅 StartupProgress 组件 | 低 | api.getStartupStatus() 已定义，需保留轮询 |
| P1-01 前置 | websocket.ts | 签名变更 | 所有 WS handler | 低 | JS 函数忽略多余参数，现有 handler 无需修改 |
| P1-01 | stores/index.ts | 路由逻辑变更 | HmmStore + MacroStore | 中 | 需验证 hmm:macro_data payload 结构与 MacroIndicator 匹配 |
| P1-02 | types/index.ts, client.ts, SystemSettings.tsx | 新增功能 | SystemSettings 页面 | 低 | 新增功能，不影响现有代码 |
| P2-01 | stores/index.ts | 路由逻辑变更 | ObiStore + RiskStore | 中 | 需确认后端 strategy: 子频道名称 |
| P2-02 | api_gateway.py | 默认值变更 | get_hmm_state 端点 | 低 | 仅修改默认值，有数据时行为不变 |

### 2.5.2 回归风险分析

| 风险场景 | 触发条件 | 影响组件 | 缓解措施 |
|---------|---------|---------|---------|
| hmm:macro_data payload 结构与 MacroIndicator 不匹配 | 后端发布 hmm:macro_data 时 payload 字段名与前端接口不一致 | HudDashboard Macro Indicators 区域 | 1. 查阅 macro_data_client.py 确认 payload 结构；2. 添加 runtime 类型校验 |
| strategy: 子频道名称不是 strategy:obi / strategy:risk | 后端实际发布 strategy:xxx 但名称与预期不符 | ObiStore / RiskStore 数据永远为 null | 1. 查阅后端代码确认频道名；2. 添加 fallback 字段探测逻辑 |
| WS handler 签名变更导致第三方 handler 报错 | 如果有外部代码依赖 MessageHandler 类型 | 编译时类型错误 | TypeScript 编译时即可发现，运行时 JS 忽略多余参数 |
| confidence=0.0 与"无数据"混淆 | 前端无法区分"置信度为0"和"无置信度数据" | HMM Regime Matrix 显示 | 1. 前端对 confidence=0.0 显示"无数据"提示；2. 后端可新增 has_data 布尔字段（后续迭代） |

### 2.5.3 兼容性保障

1. **WS handler 向后兼容**：handler 签名变更后，现有 `(d) => ...` 形式的 handler 无需修改即可继续工作
2. **strategy: 频道过渡期兼容**：如果后端暂未拆分为 strategy:obi / strategy:risk，前端可保留字段探测作为 fallback：
   ```typescript
   wsManager.subscribe("strategy:", (d, ch) => {
     if (ch === "strategy:obi") {
       useObiStore.getState().setData(d);
     } else if (ch === "strategy:risk") {
       useRiskStore.getState().setData(d);
     } else if (ch === "strategy:" || ch.startsWith("strategy:")) {
       // Fallback: 旧频道格式，使用字段探测
       if (d.obi !== undefined) useObiStore.getState().setData(d);
       if (d.margin_ratio !== undefined) useRiskStore.getState().setData(d);
     }
   });
   ```
3. **HmmState.confidence 默认值**：前端 HmmState.confidence 已为 number 类型，后端改为 0.0 后无需额外兼容处理