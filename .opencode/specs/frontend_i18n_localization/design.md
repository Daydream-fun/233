# 一、需求与存量功能关系分析

## 1.1 需求功能与存量功能对比

### 1.1.1 已实现功能

| 需求功能 | 存量功能 | 代码位置 | 匹配度 |
|---------|---------|---------|--------|
| 无 — 系统当前不存在任何i18n基础设施 | — | — | — |

> **说明**：当前前端代码库中不存在任何国际化相关实现。无i18next配置、无翻译资源文件、无语言切换机制、无useTranslation Hook使用。所有UI文本均为硬编码中英文字符串。因此"已实现功能"一栏为空。

### 1.1.2 需要扩展的功能

| 需求功能 | 存量功能 | 差异说明 | 扩展方向 |
|---------|---------|---------|---------|
| ErrorCodeMapper国际化 | ErrorCodeMapper.ts中3组硬编码中文映射（OKX_ERROR_MAP、HTTP_STATUS_MAP、BUSINESS_CODE_MAP） | 当前mapErrorCode()直接返回中文字符串，无法根据语言切换输出。函数签名仅接受code和httpStatus，无语言参数 | 将3组映射表迁移至errors namespace翻译文件，mapErrorCode()改为调用t()函数获取翻译值 |
| API客户端错误消息国际化 | client.ts第71行硬编码"登录已过期" | AppError构造时message为硬编码中文，无法随语言切换变化 | 将"登录已过期"迁移至errors namespace，通过i18n获取 |
| WS枚举值前端翻译展示 | AppShell.tsx中StatusIndicator label为硬编码英文（"Data Ingestion"、"HMM Engine"等）；HudDashboard.tsx中regime名称直接展示key（panic、bull_trend等） | 后端WS推送的枚举值（regime名称、服务名称）直接展示原始英文，无翻译层 | 在nav/hud namespace中维护枚举翻译映射表，展示时通过t()翻译 |
| Zustand Store语言状态集成 | authStore.ts、alertStore.ts等Store无语言相关状态 | 无language字段、无setLanguage方法、语言切换无法触发Store驱动的重渲染 | 在authStore或新建i18nStore中添加language状态，与i18next.changeLanguage()联动 |

### 1.1.3 需要新增的功能或接口

**i18n基础设施模块**

| 功能点 | 输入 | 输出 | 核心逻辑 | 依赖 |
|-------|------|------|---------|------|
| i18next初始化配置 | i18next配置对象 | 已初始化的i18next实例 | 配置语言检测管道（localStorage→navigator.language→zh-CN）、注册11个namespace、设置Fallback语言为zh-CN、配置i18next-http-backend懒加载 | i18next、react-i18next、i18next-http-backend、i18next-browser-languagedetector |
| I18nextProvider集成 | i18next实例 | 包裹App组件的Provider | 在main.tsx中导入i18n配置，确保在ReactDOM.createRoot().render()之前完成i18next初始化 | react-i18next |
| 语言检测管道 | localStorage `i18n_lang`键值、navigator.language | 检测到的语言代码 | 优先级：localStorage→navigator.language→默认zh-CN；无效值回退到下一级 | i18next-browser-languagedetector |
| localStorage持久化 | 用户选择的语言代码 | 写入localStorage `i18n_lang`键 | 用户切换语言时立即写入，应用启动时由检测管道读取 | i18next-browser-languagedetector |
| 语言切换组件LanguageSwitcher | 用户点击事件 | 调用i18n.changeLanguage()并更新Zustand Store | 提供中/英文切换按钮，切换后更新localStorage和Store状态 | react-i18next、Zustand |

**翻译资源文件（11个namespace × 2种语言 = 22个JSON文件）**

| Namespace | 覆盖范围 | 主要翻译key数量估算 | 依赖模块 |
|-----------|---------|-------------------|---------|
| common | 通用文本（加载中、确认、取消、保存、导出、无数据等） | ~20 | 全部组件 |
| nav | 导航栏（7个页面标签、4个状态指示器、版本信息） | ~15 | AppShell |
| hud | HUD仪表盘（HMM体制、OBI、风控、NLP、宏观、持仓） | ~40 | HudDashboard、PositionsSection |
| command | 指令中心（RL参数、风控参数、Agent列表、提示文本） | ~30 | CommandCenter |
| pricing | 定价页面（期权链列标题、Greeks、IV曲面） | ~25 | PricingPage |
| settings | 系统设置（网络、API密钥、终端偏好、系统信息、风控） | ~50 | SystemSettings、RiskConfigSection、AddExchangeKeyModal |
| auth | 认证（登录、密码修改、引导页面） | ~35 | LoginPage、PasswordChangeModal、OnboardingPage |
| alerts | 告警中心（级别、筛选、操作、空状态） | ~20 | AlertCenterPage、CriticalAlertModal |
| audit | 审计日志（列标题、操作、状态） | ~15 | AuditLogPage |
| activity | 活动日志（系统日志、执行流、列标题） | ~15 | ActivityLog |
| errors | 错误消息（OKX错误码5条、HTTP状态码5条、业务错误码8条、通用1条） | ~20 | ErrorCodeMapper、client.ts |

**TDD测试套件**

| 功能点 | 输入 | 输出 | 核心逻辑 | 依赖 |
|-------|------|------|---------|------|
| Namespace key存在性测试 | zh-CN和en-US翻译JSON | 通过/失败 | 验证每个namespace在两种语言下所有key均存在 | vitest |
| 插值正确性测试 | 含`{{variable}}`的翻译key + 变量值 | 插值后的完整文本 | 验证t()传入变量后返回正确插值文本 | vitest、i18next |
| Fallback行为测试 | en-US中缺失的key | zh-CN对应key的值 | 验证Fallback到zh-CN的机制正常工作 | vitest、i18next |
| 组件国际化测试 | 中英文两种语言下的组件渲染 | 渲染结果快照 | 验证组件在中英文下正确显示翻译文本 | vitest、@testing-library/react |
| ErrorCodeMapper国际化测试 | 错误码 + 当前语言 | 对应语言的错误消息 | 验证mapErrorCode()在中英文下返回正确翻译 | vitest |
| WS枚举翻译测试 | 枚举值（regime、service等） + 当前语言 | 对应语言的翻译文本 | 验证枚举翻译映射表完整性 | vitest |

**性能优化**

| 功能点 | 输入 | 输出 | 核心逻辑 | 依赖 |
|-------|------|------|---------|------|
| 翻译文件懒加载 | namespace名称 | 按需加载的翻译资源 | 使用i18next-http-backend，仅加载当前页面需要的namespace，已加载的不重复请求 | i18next-http-backend |
| memo化策略 | 使用useTranslation的组件 | 减少不必要的重渲染 | 对翻译组件使用React.memo包装，t函数使用useCallback缓存 | React |

## 1.2 存量功能详细分析

### 1.2.1 ErrorCodeMapper（utils/ErrorCodeMapper.ts）

**接口契约**：
- 入参：`code: string`（错误码字符串）、`httpStatus?: number`（可选HTTP状态码）
- 出参：`string`（中文错误消息）
- 异常：无显式异常抛出，未匹配时返回通用消息"操作失败，请稍后重试"

**业务规则**：
- 查找优先级：BUSINESS_CODE_MAP → OKX_ERROR_MAP → HTTP_STATUS_MAP → 通用消息
- BUSINESS_CODE_MAP包含8条映射（MARGIN_EXCEEDED、MMP_FROZEN、INVALID_CREDENTIALS、TOKEN_EXPIRED、RATE_LIMITED、WEAK_PASSWORD、PASSWORD_MISMATCH、KEY_VERIFICATION_FAILED）
- OKX_ERROR_MAP包含5条映射（51001-51410）
- HTTP_STATUS_MAP包含5条映射（401、403、429、500、502、503，其中500/502/503均映射为"系统繁忙"）
- 所有映射值均为硬编码中文字符串

**扩展点**：无。函数为纯同步函数，无钩子或回调。

**约束**：
- 函数被api/client.ts的request()函数调用，在HTTP响应非ok时将错误码映射为中文消息
- 返回值直接作为AppError的message字段，影响用户可见的错误提示
- 国际化改造后需保持同步调用语义（不能改为异步），或需调整调用方

### 1.2.2 API客户端（api/client.ts）

**接口契约**：
- request()函数：入参为path和options，出参为泛型Promise<T>
- 第71行：`throw new AppError("TOKEN_EXPIRED", "登录已过期", "")` — 硬编码中文
- 第84行：`const mapped = mapErrorCode(code, res.status)` — 调用ErrorCodeMapper

**业务规则**：
- 401状态码自动触发token刷新逻辑，刷新失败后抛出"登录已过期"
- 其他错误通过mapErrorCode()映射为中文消息

**约束**：
- AppError.message字段为用户可见的错误提示文本
- 国际化改造需确保AppError构造时message已为正确语言的文本
- 注意：AppError在catch块中被创建，此时可能无法直接访问React Hook（useTranslation），需通过i18next实例直接调用t()

### 1.2.3 AppShell导航栏（components/layout/AppShell.tsx）

**接口契约**：
- NAV_ITEMS常量数组：7项，每项包含to、icon、label字段
- StatusIndicator组件：label属性为硬编码英文（"Data Ingestion"、"HMM Engine"、"RL Optimizer"、"Redis Bus"）
- 版本信息：硬编码"QUANT_CORE"和"V3.0.42_STABLE"

**业务规则**：
- NAV_ITEMS的label字段直接渲染为导航文本
- StatusIndicator的label字段直接渲染为状态指示器文本
- 版本信息为静态文本，不随数据变化

**扩展点**：
- NAV_ITEMS为模块级常量，需改为在组件内通过useTranslation动态生成
- StatusIndicator的label属性需改为翻译key

**约束**：
- 导航栏为全局组件，所有页面共享
- hover展开/收起动画需考虑中文文本宽度差异

### 1.2.4 Zustand Store（stores/index.ts、authStore.ts、alertStore.ts）

**接口契约**：
- authStore：管理accessToken、refreshToken、mustChangePassword、role
- alertStore：管理alerts数组、criticalModalOpen、currentCriticalAlert
- stores/index.ts：导出useHmmStore、useObiStore、useRiskStore等9个Store及initWsSubscriptions()

**业务规则**：
- initWsSubscriptions()中WS消息的level、source等字段直接传递，无翻译
- alertStore.addAlert()接收的level为英文枚举（CRITICAL/WARNING/INFO）

**约束**：
- Store为纯数据层，不应包含翻译逻辑
- 翻译应在组件渲染层通过t()实现，而非在Store中预处理
- 语言偏好状态需新增到Store中（建议新建i18nStore或在authStore中扩展）

### 1.2.5 WebSocket管理器（api/websocket.ts）

**接口契约**：
- WsConnectionManager类：connect()、subscribe()、disconnect()方法
- subscribe()的handler接收(data, channel)参数

**业务规则**：
- WS消息中的channel前缀用于路由到不同Store
- 消息payload直接传递给Store，无翻译处理

**约束**：
- WS层为纯传输层，不应包含翻译逻辑
- 翻译应在组件渲染层实现
- console.log中的"[WS] connected"等调试信息无需国际化

### 1.2.6 类型定义（types/index.ts）

**接口契约**：
- HmmState.probabilities：panic、bull_trend、chop、bubble键名
- SystemStatus.services：data_ingestion、hmm_engine、rl_optimizer、redis_bus键名
- AlertLevel：CRITICAL、WARNING、INFO枚举
- ExecutionEntry.side：buy、sell枚举
- SystemStatus.kernel_status：ONLINE、OFFLINE、DEGRADED枚举

**约束**：
- 类型定义中的枚举键名与后端API/WS协议一致，不可修改
- 翻译映射需基于这些枚举键名构建，而非修改类型定义

# 二、增量设计方案

## 2.1 实现模型

### 2.1.1 上下文视图

```plantuml
@startuml
left to right direction

actor "用户" as user
rectangle "AVV2前端" as fe {
  usecase "I18nextProvider\n(i18n.ts初始化)" as provider
  usecase "LanguageSwitcher\n(语言切换组件)" as switcher
  usecase "React组件\n(useTranslation Hook)" as comp
  usecase "ErrorCodeMapper\n(i18n实例直接调用t())" as errormap
  usecase "i18nStore\n(Zustand语言状态)" as store
}

database "localStorage\n(i18n_lang)" as ls
database "翻译资源文件\n(locales/{lang}/{ns}.json)" as locale
cloud "i18next-http-backend\n(懒加载namespace)" as backend

user --> switcher : 切换语言
switcher --> store : setLanguage()
store --> ls : 持久化i18n_lang
store --> provider : i18n.changeLanguage()
provider --> comp : 注入t()函数
comp --> locale : t('namespace:key')
locale --> backend : 按需加载namespace
errormap --> provider : i18n.t('errors:key')

@enduml
```

**调用频率说明**：
- 用户→LanguageSwitcher：低频（用户主动切换）
- comp→locale：高频（每次组件渲染）
- store→ls：低频（仅切换时写入）
- backend→locale：低频（首次加载namespace时）

### 2.1.2 服务/组件总体架构

```plantuml
@startuml
package "i18n基础设施层" {
  [i18n.ts] as i18n_config
  [i18next-http-backend] as http_backend
  [i18next-browser-languagedetector] as lang_detector
}

package "状态管理层" {
  [i18nStore] as i18n_store
  [authStore] as auth_store
  [alertStore] as alert_store
}

package "翻译资源层" {
  [locales/zh-CN/*.json] as zh_cn
  [locales/en-US/*.json] as en_us
}

package "组件层" {
  [App.tsx + I18nextProvider] as app
  [LanguageSwitcher] as lang_switcher
  [AppShell] as appshell
  [HudDashboard] as hud
  [CommandCenter] as command
  [PricingPage] as pricing
  [SystemSettings] as settings
  [LoginPage] as login
  [OnboardingPage] as onboarding
  [AlertCenterPage] as alerts
  [AuditLogPage] as audit
  [ActivityLog] as activity
  [KillSwitch] as killswitch
  [CriticalAlertModal] as critical_modal
  [AddExchangeKeyModal] as addkey_modal
  [PasswordChangeModal] as pwd_modal
  [PositionsSection] as positions
  [RiskConfigSection] as risk_config
  [StartupProgress] as startup
}

package "工具层" {
  [ErrorCodeMapper] as error_mapper
  [api/client.ts] as api_client
}

i18n_config --> http_backend : 配置
i18n_config --> lang_detector : 配置
i18n_config --> zh_cn : 加载
i18n_config --> en_us : 加载

app --> i18n_config : Provider包裹
lang_switcher --> i18n_store : 更新语言
i18n_store --> i18n_config : changeLanguage()

appshell --> i18n_config : useTranslation('nav')
hud --> i18n_config : useTranslation('hud')
command --> i18n_config : useTranslation('command')
pricing --> i18n_config : useTranslation('pricing')
settings --> i18n_config : useTranslation('settings')
login --> i18n_config : useTranslation('auth')
onboarding --> i18n_config : useTranslation('auth')
alerts --> i18n_config : useTranslation('alerts')
audit --> i18n_config : useTranslation('audit')
activity --> i18n_config : useTranslation('activity')

error_mapper --> i18n_config : i18n.t('errors:*')
api_client --> error_mapper : mapErrorCode()

@enduml
```

### 2.1.3 实现设计文档

#### 语言切换状态流转

```plantuml
@startuml
[*] --> DetectLanguage : 应用启动

DetectLanguage --> CheckLocalStorage : 读取i18n_lang
CheckLocalStorage --> UseStoredLang : i18n_lang有效(zh-CN/en-US)
CheckLocalStorage --> CheckBrowser : i18n_lang无效或不存在
CheckBrowser --> UseBrowserLang : navigator.language匹配
CheckBrowser --> DefaultZhCN : 无匹配

UseStoredLang --> LoadResources : 加载对应语言翻译
UseBrowserLang --> LoadResources
DefaultZhCN --> LoadResources

LoadResources --> AppReady : 初始化完成

AppReady --> UserSwitchLang : 用户点击LanguageSwitcher
UserSwitchLang --> UpdateStore : setLanguage(newLang)
UpdateStore --> PersistLS : 写入i18n_lang
UpdateStore --> ChangeI18n : i18n.changeLanguage()
ChangeI18n --> ReRender : 触发组件重渲染
ReRender --> AppReady

@enduml
```

#### ErrorCodeMapper国际化改造流程

```plantuml
@startuml
start
:接收错误码code和httpStatus;
:查找优先级;
  :BUSINESS_CODE_MAP;
  :OKX_ERROR_MAP;
  :HTTP_STATUS_MAP;
  :通用消息;
if (找到匹配的key?) then (是)
  :通过i18n.t('errors:对应key')获取翻译;
  :返回当前语言的错误消息;
else (否)
  :通过i18n.t('errors:unknown')获取通用翻译;
  :返回"操作失败，请稍后重试"/"Operation failed, please retry";
endif
stop
@enduml
```

#### 翻译文件懒加载流程

```plantuml
@startuml
start
:用户导航到某页面;
:组件调用useTranslation('namespace');
if (namespace已加载?) then (是)
  :直接返回t()函数;
else (否)
  :i18next-http-backend发起请求;
  :加载locales/{lang}/{ns}.json;
  if (加载成功?) then (是)
    :合并翻译资源到i18next实例;
    :返回t()函数;
  else (否)
    :使用Fallback语言加载;
    :控制台输出警告;
  endif
endif
stop
@enduml
```

## 2.2 接口设计

### 2.2.1 总体设计

| 接口分类 | 接口名称 | 稳定性 | 说明 |
|---------|---------|--------|------|
| 初始化接口 | initI18n() | 稳定 | i18next实例初始化并导出 |
| Hook接口 | useTranslation(namespace) | 稳定 | react-i18next提供的Hook，返回{t, i18n} |
| Store接口 | useI18nStore | 稳定 | Zustand Store，管理language状态 |
| 组件接口 | LanguageSwitcher | 稳定 | 语言切换UI组件 |
| 工具接口 | mapErrorCode(code, httpStatus?) | 稳定 | ErrorCodeMapper国际化版本 |
| 枚举翻译接口 | translateRegime(key) / translateService(key) / translateAlertLevel(key) / translateSide(key) / translateKernelStatus(key) | 稳定 | WS枚举值翻译函数 |

**接口变更策略**：
- initI18n()为新增接口，不影响现有代码
- useTranslation()为react-i18next标准Hook，无自定义变更
- useI18nStore为新增Store，不影响现有Store
- mapErrorCode()保持函数签名不变，内部实现改为调用i18n.t()
- 枚举翻译函数为新增工具函数

### 2.2.2 接口清单

#### initI18n()

```typescript
// frontend/src/i18n.ts
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import HttpBackend from 'i18next-http-backend';
import LanguageDetector from 'i18next-browser-languagedetector';

i18n
  .use(HttpBackend)
  .use(LanguageDetector)
  .use(initReactI18next)
  .init({
    fallbackLng: 'zh-CN',
    supportedLngs: ['zh-CN', 'en-US'],
    ns: [
      'common', 'nav', 'hud', 'command', 'pricing',
      'settings', 'auth', 'alerts', 'audit', 'activity', 'errors'
    ],
    defaultNS: 'common',
    backend: {
      loadPath: '/locales/{{lng}}/{{ns}}.json',
    },
    detection: {
      order: ['localStorage', 'navigator'],
      lookupLocalStorage: 'i18n_lang',
      caches: ['localStorage'],
    },
    interpolation: {
      escapeValue: false,
    },
    react: {
      useSuspense: false,
    },
  });

export default i18n;
```

**业务说明**：i18next实例的初始化配置，必须在main.tsx中导入以确保在React渲染前完成初始化。

**前置条件**：i18next、react-i18next、i18next-http-backend、i18next-browser-languagedetector已安装。

**后置条件**：i18next实例已初始化，默认语言为zh-CN，Fallback语言为zh-CN，11个namespace已注册，语言检测管道已配置。

**异常映射**：翻译资源加载失败时，i18next使用空资源初始化，t()返回key路径。

#### useI18nStore

```typescript
// frontend/src/stores/i18nStore.ts
import { create } from 'zustand';
import i18n from '../i18n';

interface I18nState {
  language: 'zh-CN' | 'en-US';
  setLanguage: (lang: 'zh-CN' | 'en-US') => void;
}

export const useI18nStore = create<I18nState>((set) => ({
  language: (i18n.language as 'zh-CN' | 'en-US') || 'zh-CN',
  setLanguage: (lang) => {
    i18n.changeLanguage(lang);
    set({ language: lang });
  },
}));
```

**业务说明**：管理当前语言状态的Zustand Store，与i18next实例双向同步。

**前置条件**：i18next实例已初始化。

**后置条件**：setLanguage()调用后，i18n.changeLanguage()触发，localStorage自动更新（由i18next-browser-languagedetector管理），所有使用useTranslation的组件重渲染。

#### LanguageSwitcher

```typescript
// frontend/src/components/shared/LanguageSwitcher.tsx
interface LanguageSwitcherProps {
  className?: string;
}
// 渲染中/英文切换按钮，调用useI18nStore().setLanguage()
```

**业务说明**：语言切换UI组件，放置在AppShell header区域。

**前置条件**：useI18nStore已创建。

**后置条件**：用户点击后语言切换，UI全部更新。

**调用示例**：
```tsx
<LanguageSwitcher className="ml-2" />
```

#### mapErrorCode（国际化版本）

```typescript
// frontend/src/utils/ErrorCodeMapper.ts
import i18n from '../i18n';

export function mapErrorCode(code: string, httpStatus?: number): string {
  if (BUSINESS_CODE_KEYS[code]) return i18n.t(`errors:business.${code}`);
  if (OKX_CODE_KEYS[code]) return i18n.t(`errors:okx.${code}`);
  if (httpStatus && HTTP_STATUS_KEYS[httpStatus]) return i18n.t(`errors:http.${httpStatus}`);
  return i18n.t('errors:unknown');
}
```

**业务说明**：ErrorCodeMapper国际化版本，保持函数签名不变，内部改为通过i18n.t()获取翻译。

**前置条件**：i18next实例已初始化，errors namespace已加载。

**后置条件**：根据当前语言返回对应的错误消息。

**异常映射**：翻译key不存在时，Fallback到zh-CN的值。

#### WS枚举翻译函数

```typescript
// frontend/src/utils/wsEnumTranslator.ts
import i18n from '../i18n';

export function translateRegime(key: string): string {
  return i18n.t(`hud:regime.${key}`, key);
}
export function translateService(key: string): string {
  return i18n.t(`nav:service.${key}`, key);
}
export function translateAlertLevel(key: string): string {
  return i18n.t(`alerts:level.${key}`, key);
}
export function translateSide(key: string): string {
  return i18n.t(`common:side.${key}`, key);
}
export function translateKernelStatus(key: string): string {
  return i18n.t(`settings:kernel_status.${key}`, key);
}
```

**业务说明**：WS枚举值翻译工具函数，将后端推送的英文枚举值翻译为当前语言文本。第二个参数为Fallback值（当翻译key不存在时返回原始枚举值）。

**前置条件**：i18next实例已初始化，对应namespace已加载。

**后置条件**：返回当前语言的翻译文本。

## 2.3 数据模型

### 2.3.1 设计目标

1. 支持中英双语运行时切换，无需刷新页面
2. 翻译资源按namespace独立维护，支持懒加载
3. 金融术语翻译与OKX中文版保持一致
4. WS枚举值翻译映射表与后端协议对齐
5. 翻译key覆盖率≥95%，zh-CN和en-US key结构完全一致

### 2.3.2 模型实现

#### 翻译资源文件结构

```
frontend/src/locales/
├── zh-CN/
│   ├── common.json
│   ├── nav.json
│   ├── hud.json
│   ├── command.json
│   ├── pricing.json
│   ├── settings.json
│   ├── auth.json
│   ├── alerts.json
│   ├── audit.json
│   ├── activity.json
│   └── errors.json
└── en-US/
    ├── common.json
    ├── nav.json
    ├── hud.json
    ├── command.json
    ├── pricing.json
    ├── settings.json
    ├── auth.json
    ├── alerts.json
    ├── audit.json
    ├── activity.json
    └── errors.json
```

#### 翻译Key命名规范

所有key遵循`namespace:section.item`三级结构，section和item使用snake_case。

#### 各Namespace翻译Key详细设计

**common.json**（通用文本，~20个key）

| Translation Key | zh-CN | en-US |
|----------------|-------|-------|
| loading | 加载中... | Loading... |
| no_data | 暂无数据 | No Data |
| confirm | 确认 | Confirm |
| cancel | 取消 | Cancel |
| save | 保存 | Save |
| export | 导出 | Export |
| discard | 丢弃 | Discard |
| apply | 应用 | Apply |
| clear | 清除 | Clear |
| dismiss | 关闭 | Dismiss |
| acknowledge | 确认 | Acknowledge |
| verify | 验证 | Verify |
| verifying | 验证中... | Verifying... |
| next | 下一步 | Next |
| skip | 跳过 | Skip |
| start | 启动 | Start |
| starting | 启动中... | Starting... |
| side.buy | 买入 | Buy |
| side.sell | 卖出 | Sell |
| configured | 已配置 | Configured |
| not_configured | 未配置 | Not Configured |
| verified | 已验证 | Verified |
| not_verified | 未验证 | Not Verified |
| connected | 已连接 | Connected |
| not_connected | 未连接 | Not Connected |

**nav.json**（导航栏，~15个key）

| Translation Key | zh-CN | en-US |
|----------------|-------|-------|
| dashboard | HUD 仪表盘 | HUD Dashboard |
| command_center | 指令中心 | Command Center |
| pricing | 定价 | Pricing |
| alert_center | 告警中心 | Alert Center |
| audit_log | 审计日志 | Audit Log |
| activity_log | 活动日志 | Activity Log |
| system_settings | 系统设置 | System Settings |
| brand_name | QUANT_CORE | QUANT_CORE |
| brand_version | V3.0.42_STABLE | V3.0.42_STABLE |
| service.data_ingestion | 数据接入 | Data Ingestion |
| service.hmm_engine | HMM引擎 | HMM Engine |
| service.rl_optimizer | RL优化器 | RL Optimizer |
| service.redis_bus | Redis总线 | Redis Bus |

**hud.json**（HUD仪表盘，~40个key）

| Translation Key | zh-CN | en-US |
|----------------|-------|-------|
| title | HUD 仪表盘 | HUD Dashboard |
| regime_matrix | HMM体制矩阵 | HMM Regime Matrix |
| regime.panic | 恐慌 | Panic |
| regime.bull_trend | 牛市趋势 | Bull Trend |
| regime.chop | 震荡 | Chop |
| regime.bubble | 泡沫 | Bubble |
| prob_panic | 概率_恐慌 | Prob_Panic |
| prob_bull_trend | 概率_牛市趋势 | Prob_Bull_Trend |
| prob_chop | 概率_震荡 | Prob_Chop |
| prob_bubble | 概率_泡沫 | Prob_Bubble |
| obi.title | 微观执行（OBI） | Micro-Execution (OBI) |
| obi.sniper_mode_active | 狙击模式激活 | SNIPER MODE ACTIVE |
| risk.title | 风控 | Risk Control |
| risk.margin_ratio | 保证金率 | Margin Ratio |
| risk.net_delta | 净德尔塔 | Net Delta |
| nlp.title | NLP先导指针 | NLP Prior Pointer |
| nlp.sentiment_score | 情绪评分 | Sentiment Score |
| nlp.hawk_dove_index | 鹰鸽指数 | Hawk/Dove Index |
| nlp.dove | 鸽派 | Dove |
| nlp.neutral | 中立 | Neutral |
| nlp.hawk | 鹰派 | Hawk |
| macro.title | 宏观指标 | Macro Indicators |
| positions.title | 持仓 | Positions |
| positions.loading | 加载中... | LOADING... |
| positions.no_positions | 无持仓 | NO POSITIONS |
| positions.column.symbol | 标的 | SYMBOL |
| positions.column.side | 方向 | SIDE |
| positions.column.qty | 数量 | QTY |
| positions.column.entry | 入场价 | ENTRY |
| positions.column.pnl | 盈亏 | PNL |
| positions.column.delta | 德尔塔 | DELTA |

**command.json**（指令中心，~30个key）

| Translation Key | zh-CN | en-US |
|----------------|-------|-------|
| title | 指令中心 | Command Center |
| subtitle | 全局参数注入中心 | Global Parameter Injection Hub |
| window_info | 窗口 {{current}}/{{total}} \| 索提诺: {{sortino}} | WINDOW {{current}}/{{total}} \| SORTINO: {{sortino}} |
| rl.title | RL进化参数 | RL Evolution Parameters |
| rl.hmm_smoothing_coefficient | hmm平滑系数 | hmm_smoothing_coefficient |
| rl.hmm_smoothing_coefficient_hint | 默认: 1.0 | DEF: 1.0 |
| rl.kama_efficiency_sensitivity | kama效率灵敏度 | kama_efficiency_sensitivity |
| rl.iv_delta_slope | iv_delta斜率 | iv_delta_slope |
| rl.iv_delta_slope_hint | 要求: < 0 | REQ: < 0 |
| rl.soft_update_tau | 软更新tau | soft_update_tau |
| rl.soft_update_tau_hint | 默认: 0.005 | DEF: 0.005 |
| rl.prior_strength_alpha | 先验强度alpha | prior_strength_alpha |
| rl.prior_strength_alpha_hint | 默认: 1.0 | DEF: 1.0 |
| risk.title | 风控护城河与执行 | Risk Moat & Execution |
| risk.max_margin_ratio | 最大保证金率 | max_margin_ratio |
| risk.max_margin_ratio_hint | 最大: .15 | MAX: .15 |
| risk.max_delta_abs | 最大delta绝对值 | max_delta_abs |
| risk.max_delta_abs_hint | 最大: .30 | MAX: .30 |
| agents.title | 激活Agent / 子体制 | Active Agents / Sub-Regimes |
| agents.no_agents | 无Agent加载 | No agents loaded |

**pricing.json**（定价页面，~25个key）

| Translation Key | zh-CN | en-US |
|----------------|-------|-------|
| title | 策略定价 | Strategy Pricing |
| subtitle | 期权链 · 希腊字母仪表盘 · 隐含波动率曲面 | Option Chain · Greeks Dashboard · IV Surface |
| option_chain | 期权链 | OPTION_CHAIN |
| loading | 加载中... | LOADING... |
| load_failed | 加载失败 | Load failed |
| greeks_summary | 希腊字母概览 | Greeks Summary |
| iv_surface | 隐含波动率曲面 | IV Surface |
| iv_surface_placeholder | 3D隐含波动率曲面（需要数据） | 3D IV Surface (requires data) |
| column.symbol | 标的 | SYMBOL |
| column.strike | 行权价 | STRIKE |
| column.type | 类型 | TYPE |
| column.bid | 买价 | BID |
| column.ask | 卖价 | ASK |
| column.iv | 隐含波动率 | IV |
| column.delta | 德尔塔 | DELTA |
| column.gamma | 伽马 | GAMMA |
| column.theta | 西塔 | THETA |
| column.vega | 维加 | VEGA |
| column.vanna | 万纳 | VANNA |
| column.charm | 魅力 | CHARM |
| column.vomma | 沃马 | VOMMA |
| greeks.delta | 德尔塔 | DELTA |
| greeks.gamma | 伽马 | GAMMA |
| greeks.theta | 西塔 | THETA |
| greeks.vega | 维加 | VEGA |
| greeks.vanna | 万纳 | VANNA |
| greeks.charm | 魅力 | CHARM |
| greeks.vomma | 沃马 | VOMMA |
| greeks.rho | 柔 | RHO |

**settings.json**（系统设置，~50个key）

| Translation Key | zh-CN | en-US |
|----------------|-------|-------|
| title | 系统配置 | System Settings |
| subtitle | 管理环境参数和连接端点 | Manage environment parameters and connection endpoints |
| discard_changes | 丢弃更改 | Discard Changes |
| apply_config | 应用配置 | Apply Config |
| network.title | 网络与连接 | Network & Connections |
| network.redis_endpoint | Redis总线端点 | Redis Bus Endpoint |
| network.db_connection | 主数据库连接串 | Primary DB Connection String |
| api_keys.title | 交易所API密钥 | Exchange API Keys |
| api_keys.add_key | 添加交易所密钥 | Add Exchange Key |
| api_keys.sandbox_mode | 沙盒模式 (Sandbox) | Sandbox Mode |
| api_keys.modal_title | 添加交易所密钥 | Add Exchange Key |
| api_keys.fill_all_fields | 请填写所有字段 | Please fill in all fields |
| api_keys.verify_failed | API Key验证失败 | API Key verification failed |
| api_keys.verify_failed_generic | 验证失败 | Verification failed |
| preferences.title | 终端偏好 | Terminal Preferences |
| preferences.data_density | 数据密度 | Data Density |
| preferences.data_density_desc | 调整网格行高和间距 | Adjust grid row height and spacing |
| preferences.data_density_high | 高（紧凑） | High (Compact) |
| preferences.data_density_normal | 标准 | Normal |
| preferences.audio_alerts | 音频告警 | Audio Alerts |
| preferences.audio_alerts_desc | 关键系统通知 | Critical system notifications |
| system_info.title | 系统信息 | System Info |
| system_info.core_version | 核心版本 | Core Version |
| system_info.kernel_status | 内核状态 | Kernel Status |
| system_info.uptime | 运行时间 | Uptime |
| system_info.memory_usage | 内存占用 | Memory Usage |
| system_info.redis | Redis | Redis |
| system_info.http_requests | HTTP请求 | HTTP Requests |
| system_info.auth_failures | 认证失败 | Auth Failures |
| system_info.rate_limit_rejections | 限流拒绝 | Rate Limit Rejections |
| system_info.latency_p95 | 延迟P95 | Latency P95 |
| kernel_status.ONLINE | 在线 | ONLINE |
| kernel_status.OFFLINE | 离线 | OFFLINE |
| kernel_status.DEGRADED | 降级 | DEGRADED |
| risk_config.title | 风控配置 | Risk Configuration |
| risk_config.no_data | 暂无数据 | NO DATA |

**auth.json**（认证，~35个key）

| Translation Key | zh-CN | en-US |
|----------------|-------|-------|
| login.title | 量化交易终端 | Quantitative Trading Terminal |
| login.username | 用户名 | Username |
| login.password | 密码 | Password |
| login.submit | 登录 | Login |
| login.submitting | 登录中... | Logging in... |
| login.failed | 登录失败 | Login failed |
| password_change.title | 修改密码 | Change Password |
| password_change.forced_title | 首次登录需修改密码 | Password change required on first login |
| password_change.old_password | 旧密码 | Old Password |
| password_change.new_password | 新密码 | New Password |
| password_change.confirm_password | 确认密码 | Confirm Password |
| password_change.submit | 确认修改 | Confirm Change |
| password_change.submitting | 提交中... | Submitting... |
| password_change.min_length | 新密码长度至少8位 | New password must be at least 8 characters |
| password_change.no_default | 新密码不可为默认密码 | New password cannot be the default password |
| password_change.mismatch | 两次输入的密码不一致 | Passwords do not match |
| password_change.failed | 密码修改失败 | Password change failed |
| onboarding.welcome_title | 欢迎 | WELCOME |
| onboarding.welcome_desc | AVV 3.0 量化交易终端 — 期权做市系统 | AVV 3.0 Quantitative Trading Terminal — Options Market Making System |
| onboarding.api_config_title | API配置 | API CONFIGURATION |
| onboarding.api_config_desc | 配置OKX API Key以连接交易所 | Configure OKX API Key to connect to exchange |
| onboarding.system_check_title | 系统检查 | SYSTEM CHECK |
| onboarding.system_check_desc | 验证系统连接和配置完整性 | Verify system connections and configuration integrity |
| onboarding.api_key_placeholder | API Key | API Key |
| onboarding.secret_key_placeholder | Secret Key | Secret Key |
| onboarding.passphrase_placeholder | Passphrase | Passphrase |
| onboarding.sandbox_mode | 沙盒模式 | Sandbox Mode |
| onboarding.verify | 验证 | VERIFY |
| onboarding.verifying | 验证中... | VERIFYING... |
| onboarding.verify_failed | 验证失败 | Verification failed |
| onboarding.verify_success | API Key验证成功 | API Key verified successfully |
| onboarding.checking_system | 检查系统中... | Checking system... |
| onboarding.system_check_failed | 系统检查失败 | System check failed |
| onboarding.kernel | 内核 | Kernel |
| onboarding.memory | 内存 | Memory |

**alerts.json**（告警中心，~20个key）

| Translation Key | zh-CN | en-US |
|----------------|-------|-------|
| title | 告警中心 | ALERT CENTER |
| clear_all | 清除全部 | CLEAR ALL |
| level.ALL | 全部级别 | ALL LEVELS |
| level.CRITICAL | 严重 | CRITICAL |
| level.WARNING | 警告 | WARNING |
| level.INFO | 信息 | INFO |
| module.ALL | 全部模块 | ALL MODULES |
| alert_count | {{count}} 条告警 | {{count}} ALERTS |
| no_alerts | 无活跃告警 | NO ACTIVE ALERTS |
| dismiss | 关闭 | DISMISS |
| critical_modal.title | 严重告警 | CRITICAL ALERT |
| critical_modal.acknowledge | 确认 | ACKNOWLEDGE |

**audit.json**（审计日志，~15个key）

| Translation Key | zh-CN | en-US |
|----------------|-------|-------|
| title | 审计日志 | AUDIT LOG |
| export | 导出 | EXPORT |
| loading | 加载中... | LOADING... |
| no_logs | 无审计日志 | NO AUDIT LOGS |
| load_failed | 加载失败 | Load failed |
| column.timestamp | 时间戳 | TIMESTAMP |
| column.module | 模块 | MODULE |
| column.level | 级别 | LEVEL |
| column.message | 消息 | MESSAGE |

**activity.json**（活动日志，~15个key）

| Translation Key | zh-CN | en-US |
|----------------|-------|-------|
| system_log | 系统日志 // 流活跃 | SYSTEM_LOG // STREAM_ACTIVE |
| execution_feed | 执行流 | EXECUTION_FEED |
| export | 导出 | EXPORT |
| clear | 清除 | CLEAR |
| column.timestamp | 时间戳 | TIMESTAMP |
| column.source | 来源 | SOURCE |
| column.level | 级别 | LEVEL |
| column.payload | 载荷 | PAYLOAD |
| column.sym | 标的 | SYM |
| column.side | 方向 | SIDE |
| column.size | 数量 | SIZE |
| column.price | 价格 | PRICE |
| column.obi | OBI | OBI |

**errors.json**（错误消息，~20个key）

| Translation Key | zh-CN | en-US |
|----------------|-------|-------|
| unknown | 操作失败，请稍后重试 | Operation failed, please retry |
| okx.51001 | 账户余额不足 | Insufficient account balance |
| okx.51002 | API Key无效 | Invalid API Key |
| okx.51003 | 签名验证失败 | Signature verification failed |
| okx.51401 | 订单数量超出限制 | Order quantity exceeds limit |
| okx.51410 | 保证金不足，无法开仓 | Insufficient margin to open position |
| http.401 | 登录已过期 | Session expired |
| http.403 | 权限不足 | Insufficient permissions |
| http.429 | 请求过于频繁 | Too many requests |
| http.500 | 系统繁忙 | System busy |
| http.502 | 系统繁忙 | System busy |
| http.503 | 系统繁忙 | System busy |
| business.MARGIN_EXCEEDED | 保证金不足 | Insufficient margin |
| business.MMP_FROZEN | 做市保护已触发 | Market maker protection triggered |
| business.INVALID_CREDENTIALS | 用户名或密码错误 | Invalid username or password |
| business.TOKEN_EXPIRED | 登录已过期 | Session expired |
| business.RATE_LIMITED | 请求过于频繁 | Too many requests |
| business.WEAK_PASSWORD | 密码强度不足 | Password is too weak |
| business.PASSWORD_MISMATCH | 两次输入的密码不一致 | Passwords do not match |
| business.KEY_VERIFICATION_FAILED | API Key验证失败 | API Key verification failed |

#### 30项金融术语对照表（完整）

| 序号 | 英文术语 | 中文翻译 | 翻译Key | 上下文说明 |
|------|---------|---------|---------|-----------|
| 1 | regime | 体制 | hud:regime.{key} | HMM体制名称 |
| 2 | margin | 保证金 | settings:risk_config.title等 | 交易上下文 |
| 3 | margin_ratio | 保证金率 | hud:risk.margin_ratio | 风控指标 |
| 4 | delta | 德尔塔 | pricing:column.delta等 | Greeks |
| 5 | gamma | 伽马 | pricing:column.gamma | Greeks |
| 6 | theta | 西塔 | pricing:column.theta | Greeks |
| 7 | vega | 维加 | pricing:column.vega | Greeks |
| 8 | vanna | 万纳 | pricing:column.vanna | Greeks |
| 9 | charm | 魅力 | pricing:column.charm | Greeks |
| 10 | vomma | 沃马 | pricing:column.vomma | Greeks |
| 11 | rho | 柔 | pricing:greeks.rho | Greeks |
| 12 | greeks | 希腊字母 | pricing:greeks_summary | 概称 |
| 13 | OBI | 订单簿不平衡度 | hud:obi.title | 微观执行指标 |
| 14 | position | 持仓 | hud:positions.title | 交易上下文 |
| 15 | implied_vol (IV) | 隐含波动率 | pricing:column.iv | 期权定价 |
| 16 | strike | 行权价 | pricing:column.strike | 期权定价 |
| 17 | option_type | 期权类型 | pricing:column.type | 期权定价 |
| 18 | bid | 买价 | pricing:column.bid | 报价 |
| 19 | ask | 卖价 | pricing:column.ask | 报价 |
| 20 | sniper_mode | 狙击模式 | hud:obi.sniper_mode_active | OBI状态 |
| 21 | sortino | 索提诺比率 | command:window_info | RL训练指标 |
| 22 | walk_forward | 滚动前进 | （类型定义，无直接UI展示） | RL训练策略 |
| 23 | PPO | 近端策略优化 | （类型定义，无直接UI展示） | RL算法 |
| 24 | HMM | 隐马尔可夫模型 | hud:regime_matrix | 体制检测模型 |
| 25 | sentiment_score | 情绪评分 | hud:nlp.sentiment_score | NLP指标 |
| 26 | hawk_dove_index | 鹰鸽指数 | hud:nlp.hawk_dove_index | NLP指标 |
| 27 | panic | 恐慌 | hud:regime.panic | HMM体制 |
| 28 | bull_trend | 牛市趋势 | hud:regime.bull_trend | HMM体制 |
| 29 | chop | 震荡 | hud:regime.chop | HMM体制 |
| 30 | bubble | 泡沫 | hud:regime.bubble | HMM体制 |

#### WS枚举值翻译映射表（完整）

**Regime名称映射**

| 枚举值 | zh-CN | en-US | Translation Key |
|-------|-------|-------|----------------|
| panic | 恐慌 | Panic | hud:regime.panic |
| bull_trend | 牛市趋势 | Bull Trend | hud:regime.bull_trend |
| chop | 震荡 | Chop | hud:regime.chop |
| bubble | 泡沫 | Bubble | hud:regime.bubble |

**服务名称映射**

| 枚举值 | zh-CN | en-US | Translation Key |
|-------|-------|-------|----------------|
| data_ingestion | 数据接入 | Data Ingestion | nav:service.data_ingestion |
| hmm_engine | HMM引擎 | HMM Engine | nav:service.hmm_engine |
| rl_optimizer | RL优化器 | RL Optimizer | nav:service.rl_optimizer |
| redis_bus | Redis总线 | Redis Bus | nav:service.redis_bus |

**告警级别映射**

| 枚举值 | zh-CN | en-US | Translation Key |
|-------|-------|-------|----------------|
| CRITICAL | 严重 | CRITICAL | alerts:level.CRITICAL |
| WARNING | 警告 | WARNING | alerts:level.WARNING |
| INFO | 信息 | INFO | alerts:level.INFO |

**交易方向映射**

| 枚举值 | zh-CN | en-US | Translation Key |
|-------|-------|-------|----------------|
| buy | 买入 | Buy | common:side.buy |
| sell | 卖出 | Sell | common:side.sell |

**系统状态映射**

| 枚举值 | zh-CN | en-US | Translation Key |
|-------|-------|-------|----------------|
| ONLINE | 在线 | ONLINE | settings:kernel_status.ONLINE |
| OFFLINE | 离线 | OFFLINE | settings:kernel_status.OFFLINE |
| DEGRADED | 降级 | DEGRADED | settings:kernel_status.DEGRADED |

**启动状态映射**

| 枚举值 | zh-CN | en-US | Translation Key |
|-------|-------|-------|----------------|
| ALL PASSED | 全部通过 | ALL PASSED | （StartupProgress组件内部） |
| DEGRADED | 降级运行 | DEGRADED | （StartupProgress组件内部） |
| FAILED | 启动失败 | FAILED | （StartupProgress组件内部） |

## 2.4 组件改造设计

### 2.4.1 逐文件硬编码文本提取与替换对照表

#### App.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| （无硬编码UI文本，仅路由配置） | 添加`import '../i18n'`确保初始化 | — |

#### AppShell.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `label: "HUD Dashboard"` | `label: t('nav:dashboard')` | nav:dashboard |
| `label: "Command Center"` | `label: t('nav:command_center')` | nav:command_center |
| `label: "Pricing"` | `label: t('nav:pricing')` | nav:pricing |
| `label: "Alert Center"` | `label: t('nav:alert_center')` | nav:alert_center |
| `label: "Audit Log"` | `label: t('nav:audit_log')` | nav:audit_log |
| `label: "Activity Log"` | `label: t('nav:activity_log')` | nav:activity_log |
| `label: "System Settings"` | `label: t('nav:system_settings')` | nav:system_settings |
| `"QUANT_CORE"` | `t('nav:brand_name')` | nav:brand_name |
| `"V3.0.42_STABLE"` | `t('nav:brand_version')` | nav:brand_version |
| `<StatusIndicator label="Data Ingestion" .../>` | `<StatusIndicator label={t('nav:service.data_ingestion')} .../>` | nav:service.data_ingestion |
| `<StatusIndicator label="HMM Engine" .../>` | `<StatusIndicator label={t('nav:service.hmm_engine')} .../>` | nav:service.hmm_engine |
| `<StatusIndicator label="RL Optimizer" .../>` | `<StatusIndicator label={t('nav:service.rl_optimizer')} .../>` | nav:service.rl_optimizer |
| `<StatusIndicator label="Redis Bus" .../>` | `<StatusIndicator label={t('nav:service.redis_bus')} .../>` | nav:service.redis_bus |

**改造要点**：
- NAV_ITEMS从模块级常量改为组件内通过useTranslation('nav')动态生成
- AppShell组件内添加`const { t } = useTranslation('nav')`
- 添加LanguageSwitcher组件到header区域

#### HudDashboard.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"HUD Dashboard"` | `t('hud:title')` | hud:title |
| `"HMM Regime Matrix"` | `t('hud:regime_matrix')` | hud:regime_matrix |
| `"■ Prob_Panic"` | `` `■ ${t('hud:prob_panic')}` `` | hud:prob_panic |
| `"■ Prob_Bull_Trend"` | `` `■ ${t('hud:prob_bull_trend')}` `` | hud:prob_bull_trend |
| `"■ Prob_Chop"` | `` `■ ${t('hud:prob_chop')}` `` | hud:prob_chop |
| `"■ Prob_Bubble"` | `` `■ ${t('hud:prob_bubble')}` `` | hud:prob_bubble |
| `"Micro-Execution (OBI)"` | `t('hud:obi.title')` | hud:obi.title |
| `"SNIPER MODE ACTIVE"` | `t('hud:obi.sniper_mode_active')` | hud:obi.sniper_mode_active |
| `"Risk Control"` | `t('hud:risk.title')` | hud:risk.title |
| `label="Margin Ratio"` | `label={t('hud:risk.margin_ratio')}` | hud:risk.margin_ratio |
| `label="Net Delta"` | `label={t('hud:risk.net_delta')}` | hud:risk.net_delta |
| `"NLP Prior Pointer"` | `t('hud:nlp.title')` | hud:nlp.title |
| `label="Sentiment Score"` | `label={t('hud:nlp.sentiment_score')}` | hud:nlp.sentiment_score |
| `label="Hawk/Dove Index"` | `label={t('hud:nlp.hawk_dove_index')}` | hud:nlp.hawk_dove_index |
| `markers={["Dove", "Neutral", "Hawk"]}` | `markers={[t('hud:nlp.dove'), t('hud:nlp.neutral'), t('hud:nlp.hawk')]}` | hud:nlp.dove/hawk/neutral |
| `"Macro Indicators"` | `t('hud:macro.title')` | hud:macro.title |

**改造要点**：
- 添加`const { t } = useTranslation('hud')`
- regime图例文本使用t()翻译
- SliderIndicator的markers数组改为动态翻译

#### CommandCenter.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"Command Center"` | `t('command:title')` | command:title |
| `"Global Parameter Injection Hub"` | `t('command:subtitle')` | command:subtitle |
| `WINDOW ... SORTINO: ...` | `t('command:window_info', {current, total, sortino})` | command:window_info |
| `"RL Evolution Parameters"` | `t('command:rl.title')` | command:rl.title |
| `label="hmm_smoothing_coefficient"` | 保持不变（技术参数名） | — |
| `hint="DEF: 1.0"` | `hint={t('command:rl.hmm_smoothing_coefficient_hint')}` | command:rl.hmm_smoothing_coefficient_hint |
| `hint="REQ: < 0"` | `hint={t('command:rl.iv_delta_slope_hint')}` | command:rl.iv_delta_slope_hint |
| `hint="DEF: 0.005"` | `hint={t('command:rl.soft_update_tau_hint')}` | command:rl.soft_update_tau_hint |
| `hint="DEF: 1.0"` | `hint={t('command:rl.prior_strength_alpha_hint')}` | command:rl.prior_strength_alpha_hint |
| `"Risk Moat & Execution"` | `t('command:risk.title')` | command:risk.title |
| `hint="MAX: .15"` | `hint={t('command:risk.max_margin_ratio_hint')}` | command:risk.max_margin_ratio_hint |
| `hint="MAX: .30"` | `hint={t('command:risk.max_delta_abs_hint')}` | command:risk.max_delta_abs_hint |
| `"Active Agents / Sub-Regimes"` | `t('command:agents.title')` | command:agents.title |
| `"No agents loaded"` | `t('command:agents.no_agents')` | command:agents.no_agents |

**改造要点**：
- 添加`const { t } = useTranslation('command')`
- RL参数的label字段为技术参数名（如hmm_smoothing_coefficient），保持英文不变
- hint文本需国际化
- PPO状态栏使用插值翻译

#### PricingPage.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `label: "SYMBOL"` | `label: t('pricing:column.symbol')` | pricing:column.symbol |
| `label: "STRIKE"` | `label: t('pricing:column.strike')` | pricing:column.strike |
| `label: "TYPE"` | `label: t('pricing:column.type')` | pricing:column.type |
| `label: "BID"` | `label: t('pricing:column.bid')` | pricing:column.bid |
| `label: "ASK"` | `label: t('pricing:column.ask')` | pricing:column.ask |
| `label: "IV"` | `label: t('pricing:column.iv')` | pricing:column.iv |
| `label: "DELTA"` ~ `label: "VOMMA"` | 对应t()调用 | pricing:column.delta等 |
| `"Strategy Pricing"` | `t('pricing:title')` | pricing:title |
| `"Option Chain • Greeks Dashboard • IV Surface"` | `t('pricing:subtitle')` | pricing:subtitle |
| `"OPTION_CHAIN"` | `t('pricing:option_chain')` | pricing:option_chain |
| `"LOADING..."` | `t('common:loading')` | common:loading |
| `"加载失败"` | `t('pricing:load_failed')` | pricing:load_failed |
| `"Greeks Summary"` | `t('pricing:greeks_summary')` | pricing:greeks_summary |
| `"IV Surface"` | `t('pricing:iv_surface')` | pricing:iv_surface |
| `"3D IV Surface (requires data)"` | `t('pricing:iv_surface_placeholder')` | pricing:iv_surface_placeholder |
| greekSummary中的"DELTA"~"RHO" | t()调用 | pricing:greeks.delta等 |

**改造要点**：
- OPTION_COLUMNS从模块级常量改为组件内动态生成
- 添加`const { t } = useTranslation('pricing')`
- greekSummary的name字段改为翻译key

#### SystemSettings.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"系统配置"` | `t('settings:title')` | settings:title |
| `"管理环境参数和连接端点"` | `t('settings:subtitle')` | settings:subtitle |
| `"丢弃更改"` | `t('settings:discard_changes')` | settings:discard_changes |
| `"应用配置"` | `t('settings:apply_config')` | settings:apply_config |
| `"网络与连接"` | `t('settings:network.title')` | settings:network.title |
| `"Redis 总线端点"` | `t('settings:network.redis_endpoint')` | settings:network.redis_endpoint |
| `"主数据库连接串"` | `t('settings:network.db_connection')` | settings:network.db_connection |
| `"交易所 API 密钥"` | `t('settings:api_keys.title')` | settings:api_keys.title |
| `"● 已配置"` / `"○ 未配置"` | `t('common:configured')` / `t('common:not_configured')` | common:configured/not_configured |
| `"● 已验证"` / `"○ 未验证"` | `t('common:verified')` / `t('common:not_verified')` | common:verified/not_verified |
| `"添加交易所密钥"` | `t('settings:api_keys.add_key')` | settings:api_keys.add_key |
| `"终端偏好"` | `t('settings:preferences.title')` | settings:preferences.title |
| `"数据密度"` | `t('settings:preferences.data_density')` | settings:preferences.data_density |
| `"调整网格行高和间距"` | `t('settings:preferences.data_density_desc')` | settings:preferences.data_density_desc |
| `"高 (紧凑)"` | `t('settings:preferences.data_density_high')` | settings:preferences.data_density_high |
| `"标准"` | `t('settings:preferences.data_density_normal')` | settings:preferences.data_density_normal |
| `"音频告警"` | `t('settings:preferences.audio_alerts')` | settings:preferences.audio_alerts |
| `"关键系统通知"` | `t('settings:preferences.audio_alerts_desc')` | settings:preferences.audio_alerts_desc |
| `"系统信息"` | `t('settings:system_info.title')` | settings:system_info.title |
| `"核心版本"` | `t('settings:system_info.core_version')` | settings:system_info.core_version |
| `"内核状态"` | `t('settings:system_info.kernel_status')` | settings:system_info.kernel_status |
| `"运行时间"` | `t('settings:system_info.uptime')` | settings:system_info.uptime |
| `"内存占用"` | `t('settings:system_info.memory_usage')` | settings:system_info.memory_usage |
| `"● 已连接"` / `"○ 未连接"` | `t('common:connected')` / `t('common:not_connected')` | common:connected/not_connected |
| `"HTTP 请求"` | `t('settings:system_info.http_requests')` | settings:system_info.http_requests |
| `"认证失败"` | `t('settings:system_info.auth_failures')` | settings:system_info.auth_failures |
| `"限流拒绝"` | `t('settings:system_info.rate_limit_rejections')` | settings:system_info.rate_limit_rejections |
| `"延迟 P95"` | `t('settings:system_info.latency_p95')` | settings:system_info.latency_p95 |

**改造要点**：
- 添加`const { t } = useTranslation('settings')`
- 状态文本（已配置/未配置/已验证/未验证/已连接/未连接）使用common namespace
- kernel_status枚举值通过translateKernelStatus()翻译

#### LoginPage.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"量化交易终端"` | `t('auth:login.title')` | auth:login.title |
| `"用户名"` | `t('auth:login.username')` | auth:login.username |
| `"密码"` | `t('auth:login.password')` | auth:login.password |
| `"登录中..."` / `"登录"` | `t('auth:login.submitting')` / `t('auth:login.submit')` | auth:login.submitting/submit |
| `"登录失败"` | `t('auth:login.failed')` | auth:login.failed |

**改造要点**：
- 添加`const { t } = useTranslation('auth')`
- error消息来自API，已在ErrorCodeMapper中翻译

#### OnboardingPage.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `title: "WELCOME"` | `title: t('auth:onboarding.welcome_title')` | auth:onboarding.welcome_title |
| `description: "AVV 3.0 量化交易终端..."` | `description: t('auth:onboarding.welcome_desc')` | auth:onboarding.welcome_desc |
| `title: "API CONFIGURATION"` | `title: t('auth:onboarding.api_config_title')` | auth:onboarding.api_config_title |
| `description: "配置 OKX API Key..."` | `description: t('auth:onboarding.api_config_desc')` | auth:onboarding.api_config_desc |
| `title: "SYSTEM CHECK"` | `title: t('auth:onboarding.system_check_title')` | auth:onboarding.system_check_title |
| `description: "验证系统连接..."` | `description: t('auth:onboarding.system_check_desc')` | auth:onboarding.system_check_desc |
| `placeholder="API Key"` | `placeholder={t('auth:onboarding.api_key_placeholder')}` | auth:onboarding.api_key_placeholder |
| `placeholder="Secret Key"` | `placeholder={t('auth:onboarding.secret_key_placeholder')}` | auth:onboarding.secret_key_placeholder |
| `placeholder="Passphrase"` | `placeholder={t('auth:onboarding.passphrase_placeholder')}` | auth:onboarding.passphrase_placeholder |
| `"Sandbox Mode"` | `t('auth:onboarding.sandbox_mode')` | auth:onboarding.sandbox_mode |
| `"VERIFYING..."` / `"VERIFY"` | `t('auth:onboarding.verifying')` / `t('auth:onboarding.verify')` | auth:onboarding.verifying/verify |
| `"验证失败"` | `t('auth:onboarding.verify_failed')` | auth:onboarding.verify_failed |
| `"API Key verified successfully"` | `t('auth:onboarding.verify_success')` | auth:onboarding.verify_success |
| `"SKIP"` | `t('common:skip')` | common:skip |
| `"STARTING..."` / `"START"` / `"NEXT"` | `t('common:starting')` / `t('common:start')` / `t('common:next')` | common:starting/start/next |
| `"Checking system..."` | `t('auth:onboarding.checking_system')` | auth:onboarding.checking_system |
| `"System check failed"` | `t('auth:onboarding.system_check_failed')` | auth:onboarding.system_check_failed |
| `"Kernel: "` / `"Memory: "` | `t('auth:onboarding.kernel')` / `t('auth:onboarding.memory')` | auth:onboarding.kernel/memory |

**改造要点**：
- STEPS数组从模块级常量改为组件内动态生成
- 添加`const { t } = useTranslation('auth')`

#### AlertCenterPage.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"ALERT CENTER"` | `t('alerts:title')` | alerts:title |
| `"CLEAR ALL"` | `t('alerts:clear_all')` | alerts:clear_all |
| `"ALL LEVELS"` | `t('alerts:level.ALL')` | alerts:level.ALL |
| `"CRITICAL"` / `"WARNING"` / `"INFO"` | `t('alerts:level.CRITICAL')` 等 | alerts:level.CRITICAL等 |
| `"ALL MODULES"` | `t('alerts:module.ALL')` | alerts:module.ALL |
| `recentAlerts.length + " ALERTS"` | `t('alerts:alert_count', {count: recentAlerts.length})` | alerts:alert_count |
| `"NO ACTIVE ALERTS"` | `t('alerts:no_alerts')` | alerts:no_alerts |
| `"DISMISS"` | `t('alerts:dismiss')` | alerts:dismiss |

**改造要点**：
- 添加`const { t } = useTranslation('alerts')`
- 告警级别筛选选项使用t()翻译
- alert.level展示使用translateAlertLevel()

#### AuditLogPage.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"AUDIT LOG"` | `t('audit:title')` | audit:title |
| `"EXPORT"` | `t('audit:export')` | audit:export |
| `"加载失败"` | `t('audit:load_failed')` | audit:load_failed |
| `"LOADING..."` | `t('common:loading')` | common:loading |
| `"NO AUDIT LOGS"` | `t('audit:no_logs')` | audit:no_logs |
| `"TIMESTAMP"` | `t('audit:column.timestamp')` | audit:column.timestamp |
| `"MODULE"` | `t('audit:column.module')` | audit:column.module |
| `"LEVEL"` | `t('audit:column.level')` | audit:column.level |
| `"MESSAGE"` | `t('audit:column.message')` | audit:column.message |

**改造要点**：
- 添加`const { t } = useTranslation('audit')`

#### ActivityLog.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `label: "TIMESTAMP"` ~ `label: "PAYLOAD"` | 对应t()调用 | activity:column.timestamp等 |
| `label: "SYM"` ~ `label: "OBI"` | 对应t()调用 | activity:column.sym等 |
| `"SYSTEM_LOG // STREAM_ACTIVE"` | `t('activity:system_log')` | activity:system_log |
| `"EXECUTION_FEED"` | `t('activity:execution_feed')` | activity:execution_feed |
| `"EXPORT"` | `t('common:export')` | common:export |
| `"CLEAR"` | `t('common:clear')` | common:clear |

**改造要点**：
- LOG_COLUMNS和EXEC_COLUMNS从模块级常量改为组件内动态生成
- 添加`const { t } = useTranslation('activity')`

#### KillSwitch.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"CONFIRM KILL"` | `t('common:kill_switch.confirm')` | common:kill_switch.confirm |
| `"KILL SWITCH"` | `t('common:kill_switch.title')` | common:kill_switch.title |

**改造要点**：
- 添加`const { t } = useTranslation('common')`
- 需在common.json中新增kill_switch.confirm和kill_switch.title

#### StartupProgress.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"Checking startup status..."` | `t('common:checking_status')` | common:checking_status |
| `"Startup status unavailable"` | `t('common:status_unavailable')` | common:status_unavailable |
| `"STARTUP STATUS"` | `t('common:startup_status')` | common:startup_status |
| `"ALL PASSED"` / `"DEGRADED"` / `"FAILED"` | 对应t()调用 | common:startup.all_passed等 |

**改造要点**：
- 添加`const { t } = useTranslation('common')`

#### AddExchangeKeyModal.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"添加交易所密钥"` | `t('settings:api_keys.modal_title')` | settings:api_keys.modal_title |
| `"请填写所有字段"` | `t('settings:api_keys.fill_all_fields')` | settings:api_keys.fill_all_fields |
| `"API Key验证失败"` | `t('settings:api_keys.verify_failed')` | settings:api_keys.verify_failed |
| `"验证失败"` | `t('settings:api_keys.verify_failed_generic')` | settings:api_keys.verify_failed_generic |
| `"沙盒模式 (Sandbox)"` | `t('settings:api_keys.sandbox_mode')` | settings:api_keys.sandbox_mode |
| `"验证中..."` / `"验证"` | `t('common:verifying')` / `t('common:verify')` | common:verifying/verify |

**改造要点**：
- 添加`const { t } = useTranslation('settings')`

#### PasswordChangeModal.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"首次登录需修改密码"` / `"修改密码"` | `t('auth:password_change.forced_title')` / `t('auth:password_change.title')` | auth:password_change.forced_title/title |
| `"旧密码"` | `t('auth:password_change.old_password')` | auth:password_change.old_password |
| `"新密码"` | `t('auth:password_change.new_password')` | auth:password_change.new_password |
| `"确认密码"` | `t('auth:password_change.confirm_password')` | auth:password_change.confirm_password |
| `"新密码长度至少8位"` | `t('auth:password_change.min_length')` | auth:password_change.min_length |
| `"新密码不可为默认密码"` | `t('auth:password_change.no_default')` | auth:password_change.no_default |
| `"两次输入的密码不一致"` | `t('auth:password_change.mismatch')` | auth:password_change.mismatch |
| `"密码修改失败"` | `t('auth:password_change.failed')` | auth:password_change.failed |
| `"提交中..."` / `"确认修改"` | `t('auth:password_change.submitting')` / `t('auth:password_change.submit')` | auth:password_change.submitting/submit |

**改造要点**：
- 添加`const { t } = useTranslation('auth')`

#### CriticalAlertModal.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"CRITICAL ALERT"` | `t('alerts:critical_modal.title')` | alerts:critical_modal.title |
| `"ACKNOWLEDGE"` | `t('alerts:critical_modal.acknowledge')` | alerts:critical_modal.acknowledge |

**改造要点**：
- 添加`const { t } = useTranslation('alerts')`

#### PositionsSection.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"Positions"` | `t('hud:positions.title')` | hud:positions.title |
| `"LOADING..."` | `t('hud:positions.loading')` | hud:positions.loading |
| `"NO POSITIONS"` | `t('hud:positions.no_positions')` | hud:positions.no_positions |
| `"SYMBOL"` ~ `"DELTA"` | 对应t()调用 | hud:positions.column.symbol等 |

**改造要点**：
- 添加`const { t } = useTranslation('hud')`

#### RiskConfigSection.tsx

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"Risk Configuration"` | `t('settings:risk_config.title')` | settings:risk_config.title |
| `"LOADING..."` | `t('common:loading')` | common:loading |
| `"NO DATA"` | `t('settings:risk_config.no_data')` | settings:risk_config.no_data |

**改造要点**：
- 添加`const { t } = useTranslation('settings')`

#### ErrorCodeMapper.ts

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"账户余额不足"` | `i18n.t('errors:okx.51001')` | errors:okx.51001 |
| `"API Key无效"` | `i18n.t('errors:okx.51002')` | errors:okx.51002 |
| `"签名验证失败"` | `i18n.t('errors:okx.51003')` | errors:okx.51003 |
| `"订单数量超出限制"` | `i18n.t('errors:okx.51401')` | errors:okx.51401 |
| `"保证金不足，无法开仓"` | `i18n.t('errors:okx.51410')` | errors:okx.51410 |
| `"登录已过期"` (HTTP 401) | `i18n.t('errors:http.401')` | errors:http.401 |
| `"权限不足"` | `i18n.t('errors:http.403')` | errors:http.403 |
| `"请求过于频繁"` | `i18n.t('errors:http.429')` | errors:http.429 |
| `"系统繁忙"` | `i18n.t('errors:http.500')` | errors:http.500 |
| `"保证金不足"` (MARGIN_EXCEEDED) | `i18n.t('errors:business.MARGIN_EXCEEDED')` | errors:business.MARGIN_EXCEEDED |
| `"做市保护已触发"` | `i18n.t('errors:business.MMP_FROZEN')` | errors:business.MMP_FROZEN |
| `"用户名或密码错误"` | `i18n.t('errors:business.INVALID_CREDENTIALS')` | errors:business.INVALID_CREDENTIALS |
| `"登录已过期"` (TOKEN_EXPIRED) | `i18n.t('errors:business.TOKEN_EXPIRED')` | errors:business.TOKEN_EXPIRED |
| `"请求过于频繁"` (RATE_LIMITED) | `i18n.t('errors:business.RATE_LIMITED')` | errors:business.RATE_LIMITED |
| `"密码强度不足"` | `i18n.t('errors:business.WEAK_PASSWORD')` | errors:business.WEAK_PASSWORD |
| `"两次输入的密码不一致"` | `i18n.t('errors:business.PASSWORD_MISMATCH')` | errors:business.PASSWORD_MISMATCH |
| `"API Key验证失败"` | `i18n.t('errors:business.KEY_VERIFICATION_FAILED')` | errors:business.KEY_VERIFICATION_FAILED |
| `"操作失败，请稍后重试"` | `i18n.t('errors:unknown')` | errors:unknown |

**改造要点**：
- 删除3个硬编码映射表（OKX_ERROR_MAP、HTTP_STATUS_MAP、BUSINESS_CODE_MAP）
- 改为3个key查找表（仅存key是否存在，不存翻译值）
- mapErrorCode()内部改为调用i18n.t()获取翻译
- 注意：此处不能使用useTranslation Hook（非React组件），需直接导入i18n实例调用i18n.t()

#### api/client.ts

| 修改前 | 修改后 | Translation Key |
|-------|-------|----------------|
| `"登录已过期"` (第71行) | `i18n.t('errors:business.TOKEN_EXPIRED')` | errors:business.TOKEN_EXPIRED |

**改造要点**：
- 同ErrorCodeMapper，非React组件中需直接导入i18n实例
- 添加`import i18n from '../i18n'`

### 2.4.2 useTranslation() Hook使用规范

1. **每个组件必须声明其使用的namespace**：`const { t } = useTranslation('namespace')`
2. **禁止跨namespace引用key**：使用hud namespace的组件不得引用settings的key
3. **t()调用必须使用完整的key路径**：`t('section.item')`而非`t('item')`
4. **插值变量必须命名**：`t('key', { count: 5 })`而非`t('key', { 5 })`
5. **非React组件中直接使用i18n.t()**：ErrorCodeMapper、api/client.ts等非组件模块

### 2.4.3 LanguageSwitcher组件设计

**位置**：`frontend/src/components/shared/LanguageSwitcher.tsx`

**设计要点**：
- 渲染为一组简洁的语言切换按钮（中文 | English）
- 当前语言高亮显示
- 点击后调用useI18nStore().setLanguage()
- 放置在AppShell header的KillSwitch左侧

**交互流程**：
1. 用户点击"English"按钮
2. 调用useI18nStore().setLanguage('en-US')
3. setLanguage内部调用i18n.changeLanguage('en-US')
4. i18next-browser-languagedetector自动将'en-US'写入localStorage的i18n_lang键
5. i18next触发语言变更事件
6. 所有使用useTranslation的组件重渲染，t()返回英文翻译

### 2.4.4 AppShell导航栏国际化改造

**改造步骤**：
1. NAV_ITEMS从模块级常量移入AppShell组件内部
2. 使用useTranslation('nav')获取t函数
3. 每个item的label改为t()调用
4. StatusIndicator的label改为t()调用
5. 版本信息改为t()调用
6. 在header区域添加LanguageSwitcher组件

## 2.5 TDD测试设计

### 2.5.1 Namespace翻译测试（每个namespace 3个测试 = 33个测试）

**Key存在性测试**（每个namespace 1个）：
- 验证zh-CN和en-US的翻译JSON中所有key一致
- 验证每个key均有非空翻译值
- 测试名称格式：`describe('{ns}', () => it('should have all keys in both languages', ...))`

**插值正确性测试**（每个namespace 1个）：
- 验证含`{{variable}}`的翻译key在传入变量后返回正确文本
- 重点测试：command:window_info（current/total/sortino插值）、alerts:alert_count（count插值）
- 测试名称格式：`describe('{ns}', () => it('should interpolate variables correctly', ...))`

**Fallback行为测试**（每个namespace 1个）：
- 验证en-US中缺失某个key时，Fallback到zh-CN的对应值
- 通过临时删除en-US中某个key，验证t()返回zh-CN的值
- 测试名称格式：`describe('{ns}', () => it('should fallback to zh-CN when en-US key missing', ...))`

### 2.5.2 组件国际化测试

**HudDashboard中英文渲染测试**：
- 渲染中文版本，验证包含"HUD 仪表盘"文本
- 渲染英文版本，验证包含"HUD Dashboard"文本
- 验证regime名称翻译正确

**LoginPage中英文渲染测试**：
- 渲染中文版本，验证包含"登录"按钮文本
- 渲染英文版本，验证包含"Login"按钮文本

**SystemSettings中英文渲染测试**：
- 渲染中文版本，验证包含"系统配置"标题
- 渲染英文版本，验证包含"System Settings"标题

**AlertCenterPage中英文渲染测试**：
- 渲染中文版本，验证告警级别显示"严重"/"警告"/"信息"
- 渲染英文版本，验证告警级别显示"CRITICAL"/"WARNING"/"INFO"

### 2.5.3 ErrorCodeMapper国际化测试

- 调用mapErrorCode("MARGIN_EXCEEDED")，验证中文环境返回"保证金不足"
- 调用mapErrorCode("MARGIN_EXCEEDED")，验证英文环境返回"Insufficient margin"
- 调用mapErrorCode("51001")，验证中文环境返回"账户余额不足"
- 调用mapErrorCode("51001")，验证英文环境返回"Insufficient account balance"
- 调用mapErrorCode("UNKNOWN_CODE")，验证中文环境返回"操作失败，请稍后重试"
- 调用mapErrorCode("UNKNOWN_CODE")，验证英文环境返回"Operation failed, please retry"

### 2.5.4 WS枚举翻译测试

- translateRegime("panic")：中文→"恐慌"，英文→"Panic"
- translateRegime("bull_trend")：中文→"牛市趋势"，英文→"Bull Trend"
- translateService("data_ingestion")：中文→"数据接入"，英文→"Data Ingestion"
- translateAlertLevel("CRITICAL")：中文→"严重"，英文→"CRITICAL"
- translateSide("buy")：中文→"买入"，英文→"Buy"
- translateKernelStatus("ONLINE")：中文→"在线"，英文→"ONLINE"
- 未知枚举值Fallback：translateRegime("unknown_regime")→返回"unknown_regime"原始值

## 2.6 性能优化设计

### 2.6.1 翻译文件懒加载方案

**实现方式**：使用i18next-http-backend插件

**配置**：
- backend.loadPath设置为`/locales/{{lng}}/{{ns}}.json`
- Vite构建时将locales目录作为public静态资源
- 首次加载仅请求common和当前页面所需namespace
- 页面路由切换时按需加载对应namespace
- 已加载的namespace由i18next缓存，不重复请求

**加载策略**：
- common + nav + errors：应用启动时预加载（全局必需）
- hud：访问"/"路由时加载
- command：访问"/command"路由时加载
- pricing：访问"/pricing"路由时加载
- settings：访问"/settings"路由时加载
- auth：访问"/login"或"/onboarding"路由时加载
- alerts：访问"/alerts"路由时加载
- audit：访问"/audit"路由时加载
- activity：访问"/logs"路由时加载

### 2.6.2 memo化策略

1. **React.memo包装翻译组件**：对仅依赖翻译文本的展示组件（如BigNumber、ProgressBar、SliderIndicator）使用React.memo，避免语言无关的state变化触发重渲染
2. **useCallback缓存t函数**：在自定义翻译工具函数中使用useCallback，避免每次渲染创建新函数引用
3. **避免内联对象创建**：NAV_ITEMS、OPTION_COLUMNS等数组在组件外定义或使用useMemo缓存

### 2.6.3 避免不必要重渲染

1. **语言切换粒度控制**：useTranslation(namespace)仅订阅特定namespace的语言变更，其他namespace变更不触发重渲染
2. **Zustand Store选择器**：useI18nStore使用选择器`useI18nStore(s => s.language)`，仅在language变化时触发重渲染
3. **i18next配置**：设置`react.useSuspense: false`，避免Suspense导致的额外渲染周期

## 2.7 修改影响矩阵

| 修改项 | 影响范围 | 风险等级 | 风险说明 | 缓解措施 |
|-------|---------|---------|---------|---------|
| 新增i18n.ts配置文件 | main.tsx入口 | 低 | 仅新增import，不影响现有逻辑 | 在main.tsx最顶部导入 |
| 新增22个翻译JSON文件 | 构建产物体积 | 低 | 每个文件<10KB gzip | 懒加载策略 |
| AppShell NAV_ITEMS改为动态 | 导航栏渲染 | 中 | 模块级常量改为组件内动态生成，可能影响性能 | 使用useMemo缓存 |
| OPTION_COLUMNS改为动态 | PricingPage渲染 | 中 | 同上 | 使用useMemo缓存 |
| ErrorCodeMapper改为i18n.t() | 所有API错误提示 | 高 | 非React组件中使用i18n.t()，需确保i18n实例已初始化 | 在i18n.ts中同步初始化errors namespace |
| api/client.ts硬编码中文改为i18n.t() | Token过期提示 | 高 | 同上 | 同上 |
| LanguageSwitcher新增组件 | AppShell header布局 | 低 | 新增UI元素，可能影响布局 | 使用flex布局自适应 |
| 新增i18nStore | Zustand Store体系 | 低 | 独立Store，不影响现有Store | — |
| PasswordChangeModal验证逻辑中文改为t() | 密码修改表单验证 | 中 | 验证消息从硬编码改为t()调用 | 确保auth namespace在组件挂载前加载 |
| OnboardingPage STEPS改为动态 | 引导页面渲染 | 中 | 模块级常量改为组件内动态生成 | 使用useMemo缓存 |
| WS枚举翻译函数新增 | HUD/Alerts展示 | 低 | 纯新增，不影响现有逻辑 | Fallback到原始枚举值 |
| package.json新增4个依赖 | 构建配置 | 低 | i18next、react-i18next、i18next-http-backend、i18next-browser-languagedetector | 锁定版本号 |
| common.json需补充kill_switch/ startup相关key | KillSwitch/StartupProgress组件 | 低 | 原common namespace设计未包含这些key | 扩展common.json |
| 中文文本宽度可能超出固定宽度容器 | 导航栏、表格、按钮 | 中 | 中文翻译可能比英文更长或更短 | 使用flex布局、允许文本换行、测试中英文布局 |