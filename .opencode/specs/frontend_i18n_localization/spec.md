# **1. 组件定位**

## **1.1 核心职责**

本组件负责为AVV2量化期权交易系统前端实施全量中文汉化与中英双语国际化，实现所有UI文本、错误消息、金融术语的运行时语言切换能力。

## **1.2 核心输入**

1. **前端页面组件**：10个页面组件（HudDashboard、CommandCenter、PricingPage、SystemSettings、LoginPage、OnboardingPage、AlertCenterPage、AuditLogPage、ActivityLog、AppShell）中的硬编码中英文文本
2. **共享组件**：16个shared组件（KillSwitch、CriticalAlertModal、ErrorBoundary、AddExchangeKeyModal、PasswordChangeModal、PositionsSection、RiskConfigSection、StartupProgress、StatusIndicator、InsetInput、DataGrid、ProgressBar、SliderIndicator、BigNumber、Chip、AuthGuard）中的硬编码文本
3. **ErrorCodeMapper**：utils/ErrorCodeMapper.ts中3组硬编码中文错误映射（OKX_ERROR_MAP、HTTP_STATUS_MAP、BUSINESS_CODE_MAP）
4. **API客户端**：api/client.ts中的硬编码中文错误消息（"登录已过期"）
5. **后端WS推送数据**：后端通过WS推送的英文枚举值（如regime名称panic/bull_trend/chop/bubble、服务状态名称data_ingestion/hmm_engine/rl_optimizer/redis_bus）

## **1.3 核心输出**

1. **i18n基础设施**：react-i18next + i18next初始化配置、语言检测管道、namespace分文件翻译资源
2. **全量翻译资源**：11个namespace的zh-CN和en-US翻译文件（common、nav、hud、command、pricing、settings、auth、alerts、audit、activity、errors）
3. **语言切换机制**：语言偏好持久化到localStorage、与Zustand Store集成、运行时无刷新切换
4. **TDD测试套件**：每个namespace至少3个测试用例、翻译key覆盖率≥95%、CI拦截机制
5. **ErrorCodeMapper国际化**：错误码映射表支持中英文双语输出

## **1.4 职责边界**

1. **不负责**：后端API返回消息的翻译（后端推送的message字段由前端翻译展示，但后端本身不做国际化）
2. **不负责**：URL路径的国际化（URL路径保持英文不变，仅UI文本切换语言）
3. **不负责**：第三方库内部文本的翻译（如Material Symbols图标名称、浏览器原生控件文本）
4. **不负责**：数据库存储数据的翻译（如审计日志的message字段内容）
5. **负责**：前端所有用户可见文本的国际化，包括页面标题、导航标签、表单标签、按钮文案、错误提示、状态文本、金融术语
6. **负责**：后端WS推送的枚举值（regime名称、服务名称等）的前端翻译展示

# **2. 领域术语**

**国际化（i18n）**
: 将软件界面的文本内容从代码中提取到外部资源文件，使同一套代码能支持多种语言展示的技术实践。i18n是internationalization的缩写，18代表首尾字母之间的字符数。

**Namespace**
: i18next中翻译key的逻辑分组机制，将翻译资源按业务模块拆分为独立文件，避免单一翻译文件过大并支持按需加载。本系统划分为11个namespace：common、nav、hud、command、pricing、settings、auth、alerts、audit、activity、errors。

**翻译Key（Translation Key）**
: 翻译资源中用于唯一标识一条文本的路径字符串，格式为`namespace:key`或`namespace:section.key`。例如`nav:dashboard`对应导航栏的"HUD Dashboard"/"HUD 仪表盘"。

**硬编码文本（Hardcoded Text）**
: 直接写在组件JSX或TypeScript逻辑中的中英文字符串，未通过i18n翻译函数引用，导致无法在运行时切换语言。

**金融术语对照表（Financial Terminology Glossary）**
: 量化交易领域专业术语的中英文标准映射表，确保翻译一致性。如regime=体制、margin=保证金、delta=德尔塔、greeks=希腊字母、OBI=订单簿不平衡度。

**上下文适配（Context Adaptation）**
: 同一英文词在不同业务上下文中需要不同中文翻译的处理策略。如"position"在交易上下文中翻译为"持仓"，在UI布局上下文中翻译为"位置"。

**Fallback行为**
: 当当前语言的翻译key不存在时，i18next回退到默认语言（zh-CN）对应key的值的机制。确保用户始终看到文本而非key路径。

**插值（Interpolation）**
: 翻译文本中嵌入动态变量的机制，如`"运行时间：{{uptime}}"`中的`{{uptime}}`在运行时替换为实际值。

**i18next-parser**
: 自动扫描源代码中的翻译函数调用（如`t()`），提取翻译key并生成翻译资源文件骨架的工具。用于保证翻译key的无遗漏覆盖。

**语言检测管道（Language Detection Pipeline）**
: 确定用户首选语言的优先级链：浏览器语言设置→localStorage持久化偏好→系统默认中文（zh-CN）。

**ErrorCodeMapper国际化**
: 将ErrorCodeMapper中硬编码的中文错误消息改为通过i18n翻译函数动态获取，使错误提示支持中英文切换。

**WS枚举值翻译（WS Enum Translation）**
: 后端通过WebSocket推送的英文枚举值（如regime名称panic、bull_trend、chop、bubble；服务名称data_ingestion、hmm_engine等），前端负责将其翻译为中文展示。

# **3. 角色与边界**

## **3.1 核心角色**

- **前端开发者**：实施i18n基础设施搭建、文本提取、翻译key替换、语言切换UI开发、TDD测试编写
- **产品经理**：审核金融术语对照表、确认上下文适配规则、验收中英文UI展示效果
- **测试工程师**：验证翻译key覆盖率、测试语言切换功能、执行E2E中英文切换回归测试

## **3.2 外部系统**

- **react-i18next**：React生态的i18n核心库，提供`useTranslation` Hook和`Trans`组件，负责翻译函数注入和语言切换响应
- **i18next**：i18n框架核心，提供翻译资源管理、语言检测、插值、Fallback等基础能力
- **i18next-parser**：翻译key自动提取工具，扫描源码生成翻译资源骨架
- **Zustand Store**：前端状态管理库，语言偏好需与Zustand Store集成，确保语言切换触发UI重渲染
- **localStorage**：浏览器本地存储，用于持久化用户语言偏好

## **3.3 交互上下文**

```plantuml
@startuml
left to right direction

actor "前端开发者" as fe_dev
actor "产品经理" as pm
actor "测试工程师" as qa

rectangle "前端国际化系统" as i18n {
  usecase "i18n基础设施搭建\n(react-i18next + i18next)" as infra
  usecase "全量文本提取与翻译\n(11个namespace)" as extract
  usecase "语言切换机制\n(localStorage + Zustand)" as switch
  usecase "ErrorCodeMapper国际化" as errormap
  usecase "WS枚举值翻译" as ws_enum
  usecase "TDD测试套件\n(key覆盖率≥95%)" as tdd
}

cloud "react-i18next" as lib
cloud "i18next-parser" as parser
database "localStorage" as ls
database "Zustand Store" as store

fe_dev --> infra : 配置初始化
fe_dev --> extract : 提取替换
fe_dev --> switch : 开发切换
fe_dev --> errormap : 重构映射
fe_dev --> ws_enum : 添加翻译
fe_dev --> tdd : 编写测试

pm --> extract : 审核术语
pm --> ws_enum : 确认翻译

qa --> tdd : 验证覆盖率
qa --> switch : E2E测试

infra --> lib : 依赖
extract --> parser : 自动提取
switch --> ls : 持久化
switch --> store : 状态集成

@enduml
```

# **4. DFX约束**

## **4.1 性能**

1. 语言切换响应时间不得超过100ms（从用户点击切换到UI文本全部更新完成）
2. 翻译资源文件初始加载不得超过50KB（gzip后），按namespace懒加载时单个文件不得超过10KB
3. i18n初始化不得阻塞React应用首次渲染，必须在App组件挂载前完成
4. `useTranslation` Hook不得引入不必要的重渲染，翻译组件必须使用`memo`优化
5. 翻译文件懒加载时，已加载的namespace不得重复请求

## **4.2 可靠性**

1. 任何翻译key缺失时必须Fallback到zh-CN默认值，禁止显示key路径（如`nav:dashboard`）给用户
2. localStorage语言偏好损坏或被篡改时，必须回退到浏览器语言检测→默认中文的管道
3. 翻译资源文件加载失败时，应用不得崩溃，必须显示Fallback文本
4. 插值变量缺失时（如`{{uptime}}`未传入），必须显示变量名占位而非空白

## **4.3 安全性**

1. 翻译文本中禁止使用`dangerouslySetInnerHTML`渲染，防止XSS注入
2. 翻译资源文件必须通过构建工具打包，禁止运行时从外部CDN加载
3. 语言偏好存储在localStorage中不得包含敏感信息

## **4.4 可维护性**

1. 翻译key命名必须遵循`namespace:section.item`三级结构，禁止使用无语义的编号key
2. 每个namespace的翻译文件必须包含zh-CN和en-US两个语言版本，且key结构完全一致
3. 新增UI文本必须同步添加翻译key，pre-commit hook必须检查缺失key
4. 翻译资源文件必须按namespace独立维护，禁止跨namespace引用key
5. 金融术语翻译必须与OKX中文版保持一致，术语对照表必须作为项目文档维护

## **4.5 兼容性**

1. i18n改造必须保持所有现有功能行为不变，仅替换文本展示方式
2. URL路径和路由配置不得因国际化而改变
3. 后端API请求和响应结构不得因前端国际化而改变
4. ErrorCodeMapper国际化后，错误码映射逻辑和触发条件必须与现有行为一致
5. TypeScript类型定义不得因i18n引入而降低类型安全性

# **5. 核心能力**

## **5.1 双语架构搭建**

### **5.1.1 业务规则**

1. **i18n初始化规则**：应用必须在入口文件（main.tsx）中初始化i18next实例，配置语言检测管道、Fallback语言、namespace加载策略，且初始化必须在React DOM渲染前完成
   - 验收条件：[应用启动] → [i18next实例已初始化，默认语言为zh-CN，Fallback语言为zh-CN，所有11个namespace已注册]

2. **语言检测管道规则**：语言检测必须按以下优先级确定用户首选语言：localStorage中存储的语言偏好→浏览器`navigator.language`→系统默认zh-CN
   - 验收条件：[用户首次访问且浏览器语言为en-US] → [界面显示英文]；[用户手动切换为中文后刷新页面] → [界面显示中文]；[localStorage语言偏好被清除且浏览器语言为zh-CN] → [界面显示中文]

3. **Namespace划分规则**：翻译资源必须按以下11个namespace分文件组织，每个namespace对应一个业务模块
   - common：通用文本（加载中、确认、取消、保存、导出等）
   - nav：导航栏文本（页面标签、状态指示器名称、版本号）
   - hud：HUD仪表盘文本（HMM体制矩阵、OBI指标、风控指标、NLP指标、宏观指标）
   - command：指令中心文本（RL参数、风控参数、Agent列表）
   - pricing：定价页面文本（期权链、Greeks、IV曲面、列标题）
   - settings：系统设置文本（网络连接、API密钥、终端偏好、系统信息）
   - auth：认证相关文本（登录、密码修改、密钥验证）
   - alerts：告警中心文本（告警级别、筛选、操作）
   - audit：审计日志文本（列标题、操作按钮）
   - activity：活动日志文本（系统日志、执行流、列标题）
   - errors：错误消息文本（ErrorCodeMapper所有映射、API客户端错误）
   - 验收条件：[审计翻译资源文件] → [11个namespace文件均存在，且每个namespace包含zh-CN和en-US两个语言版本]

4. **语言偏好持久化规则**：用户选择的语言偏好必须持久化到localStorage的`i18n_lang`键，并在Zustand Store中维护语言状态，确保语言切换触发UI重渲染
   - 验收条件：[用户切换语言为英文] → [localStorage中`i18n_lang`值为"en-US"，Zustand Store中language状态更新为"en-US"，所有使用`useTranslation`的组件重渲染]

5. **翻译函数注入规则**：所有组件必须通过`useTranslation(namespace)` Hook获取翻译函数`t`，禁止直接引用翻译资源对象
   - 验收条件：[组件中使用t('key')替换硬编码文本] → [运行时根据当前语言返回对应翻译]

6. **禁止项**：禁止在组件中直接import翻译JSON文件并读取key
   - 验收条件：[全局搜索前端代码] → [无`import ... from '../../locales/zh-CN/...'`之类的直接引用]

### **5.1.2 交互流程**

```plantuml
@startuml
participant "用户" as user
participant "App.tsx" as app
participant "i18next" as i18n
participant "localStorage" as ls
participant "Zustand Store" as store
participant "React组件" as comp

user -> app : 访问系统
app -> i18n : 初始化i18next
i18n -> ls : 读取i18n_lang
alt localStorage有语言偏好
    ls --> i18n : "en-US"
else 无语言偏好
    i18n -> i18n : 检测navigator.language
end
i18n -> i18n : 加载对应语言翻译资源
i18n --> app : 初始化完成
app -> comp : 渲染组件
comp -> i18n : useTranslation('nav').t('dashboard')
i18n --> comp : "HUD 仪表盘" / "HUD Dashboard"

user -> comp : 点击语言切换
comp -> store : setLanguage('en-US')
store -> ls : 持久化i18n_lang='en-US'
store -> i18n : i18n.changeLanguage('en-US')
i18n --> comp : 触发重渲染，t()返回英文

@enduml
```

### **5.1.3 异常场景**

1. **i18n初始化失败**
   - 触发条件：翻译资源文件加载失败或i18next配置错误
   - 系统行为：i18next使用空翻译资源初始化，所有t()调用返回key路径
   - 用户感知：界面显示翻译key路径而非正常文本

2. **localStorage语言偏好被篡改**
   - 触发条件：localStorage中`i18n_lang`被设置为不支持的值（如"fr-FR"）
   - 系统行为：i18next语言检测管道跳过无效值，回退到浏览器语言→默认中文
   - 用户感知：界面显示浏览器语言对应的文本或中文

3. **Namespace加载超时**
   - 触发条件：按需加载的namespace翻译文件网络请求超时
   - 系统行为：i18next使用Fallback语言加载该namespace，控制台输出警告
   - 用户感知：该namespace对应的组件文本显示Fallback语言文本

## **5.2 全量汉化执行**

### **5.2.1 业务规则**

1. **文本提取完整性规则**：前端所有用户可见的硬编码中英文文本必须被提取为翻译key，提取范围包括：
   - 页面组件中的JSX文本内容（如`<h1>Command Center</h1>`）
   - 组件属性中的字符串（如`label="Margin Ratio"`、`placeholder="API Key"`）
   - TypeScript逻辑中的字符串（如`setError("加载失败")`、`"KILL SWITCH"`）
   - 常量数组中的标签（如NAV_ITEMS的label字段、OPTION_COLUMNS的label字段）
   - ErrorCodeMapper中的映射值（OKX_ERROR_MAP、HTTP_STATUS_MAP、BUSINESS_CODE_MAP）
   - 验收条件：[运行i18next-parser扫描所有.tsx/.ts文件] → [提取的翻译key覆盖所有硬编码文本，人工review确认无遗漏]

2. **金融术语一致性规则**：所有金融术语的中文翻译必须与OKX中文版保持一致，核心术语对照如下：
   - regime → 体制
   - margin → 保证金
   - delta → 德尔塔
   - greeks → 希腊字母
   - OBI (Order Book Imbalance) → 订单簿不平衡度
   - position → 持仓（交易上下文）
   - implied volatility (IV) → 隐含波动率
   - strike → 行权价
   - option_type → 期权类型
   - bid/ask → 买价/卖价
   - sniper mode → 狙击模式
   - sortino → 索提诺比率
   - walk-forward → 滚动前进
   - PPO (Proximal Policy Optimization) → 近端策略优化
   - HMM (Hidden Markov Model) → 隐马尔可夫模型
   - 验收条件：[审计所有金融术语翻译key] → [翻译与OKX中文版一致，对照表作为项目文档归档]

3. **上下文适配规则**：同一英文词在不同业务上下文中必须有独立的翻译key，禁止一个key多场景复用
   - "position"：交易上下文→持仓（`hud:positions.title`），UI布局上下文→位置（不适用于本系统）
   - "margin"：交易上下文→保证金（`hud:risk.margin_ratio`），CSS布局上下文→边距（不翻译）
   - "level"：告警上下文→级别（`alerts:filter.level`），日志上下文→级别（`audit:column.level`）
   - 验收条件：[审计翻译key] → [同一英文词在不同上下文使用不同key，翻译结果正确]

4. **WS枚举值翻译规则**：后端通过WS推送的英文枚举值，前端必须维护翻译映射表并在展示时翻译
   - Regime名称映射：panic→恐慌、bull_trend→牛市趋势、chop→震荡、bubble→泡沫
   - 服务名称映射：data_ingestion→数据接入、hmm_engine→HMM引擎、rl_optimizer→RL优化器、redis_bus→Redis总线
   - 告警级别映射：CRITICAL→严重、WARNING→警告、INFO→信息
   - 验收条件：[后端WS推送regime="panic"] → [前端HudDashboard显示"恐慌"而非"panic"]

5. **ErrorCodeMapper国际化规则**：ErrorCodeMapper中的3组硬编码中文映射必须改为通过i18n翻译函数获取，错误码作为翻译key
   - 验收条件：[调用mapErrorCode("MARGIN_EXCEEDED")] → [中文环境下返回"保证金不足"，英文环境下返回"Insufficient margin"]

6. **双语资源同步规则**：zh-CN和en-US翻译文件的key结构必须完全一致，新增key必须同步添加到两个语言文件
   - 验收条件：[比较zh-CN和en-US所有namespace文件] → [key集合完全一致，无仅存在于单一语言的key]

7. **禁止项**：禁止在翻译文本中使用HTML标签或React组件引用
   - 验收条件：[审计翻译资源文件] → [所有翻译值为纯文本或含`{{var}}`插值的文本，无HTML标签]

### **5.2.2 交互流程**

```plantuml
@startuml
participant "开发者" as dev
participant "i18next-parser" as parser
participant "翻译资源文件" as locale
participant "React组件" as comp
participant "用户" as user

dev -> parser : 扫描所有.tsx/.ts文件
parser -> locale : 生成翻译key骨架
dev -> locale : 填写zh-CN和en-US翻译
dev -> comp : 替换硬编码文本为t()调用

user -> comp : 查看页面
comp -> locale : t('hud:regime.panic')
locale --> comp : "恐慌" / "Panic"

note over dev,locale: 金融术语需对照OKX中文版\n上下文适配需独立key

@enduml
```

### **5.2.3 异常场景**

1. **翻译key遗漏**
   - 触发条件：i18next-parser未能自动提取某些动态构造的文本（如模板字符串中的文本）
   - 系统行为：t()调用返回key路径，用户看到如`hud:regime.panic`的原始key
   - 用户感知：界面出现翻译key路径而非正常文本

2. **金融术语翻译不一致**
   - 触发条件：同一术语在不同namespace中使用了不同的中文翻译
   - 系统行为：不同页面展示的同一术语中文翻译不同
   - 用户感知：用户对术语含义产生困惑

3. **上下文适配错误**
   - 触发条件：同一英文词在不同上下文使用了相同翻译key
   - 系统行为：翻译文本在某个上下文中语义不正确
   - 用户感知：如"position"在交易表格中显示为"位置"而非"持仓"

4. **WS枚举值翻译缺失**
   - 触发条件：后端新增了regime名称或服务名称，前端翻译映射表未同步更新
   - 系统行为：前端展示原始英文枚举值
   - 用户感知：HUD仪表盘或状态指示器显示英文而非中文

## **5.3 TDD交付纪律**

### **5.3.1 业务规则**

1. **测试用例规范规则**：每个namespace必须至少包含3个测试用例
   - Key存在性测试：验证该namespace下所有翻译key在zh-CN和en-US中均存在
   - 插值正确性测试：验证含`{{variable}}`插值的翻译key在传入变量后返回正确文本
   - Fallback行为测试：验证en-US中缺失某个key时，Fallback到zh-CN的对应值
   - 验收条件：[运行翻译测试套件] → [11个namespace×3个测试用例=至少33个测试全部通过]

2. **红绿重构流程规则**：翻译key的实现必须遵循TDD流程
   - 红：先编写失败测试（断言翻译key存在且返回正确值）
   - 绿：在翻译资源文件中添加key和翻译值，使测试通过
   - 重构：优化翻译key命名、调整namespace归属，确保测试仍然通过
   - 验收条件：[审计git提交记录] → [每个翻译key的添加均有对应的先置测试提交]

3. **翻译key覆盖率规则**：翻译key覆盖率必须≥95%
   - 覆盖率计算：已提取为翻译key的硬编码文本数 / 硬编码文本总数 × 100%
   - 验收条件：[运行覆盖率检查脚本] → [翻译key覆盖率≥95%，未覆盖项有明确的排除理由]

4. **CI拦截规则**：pre-commit hook和CI流水线必须检查翻译完整性
   - pre-commit hook：检查新增的.tsx/.ts文件中是否包含未提取的硬编码中英文文本
   - TypeScript编译检查：确保t()调用的key参数类型正确
   - CI流水线：比较zh-CN和en-US的key集合，发现不一致则构建失败
   - 验收条件：[开发者提交包含硬编码文本的代码] → [pre-commit hook拒绝提交并提示提取翻译key]

5. **禁止项**：禁止跳过测试直接添加翻译key
   - 验收条件：[审计git提交记录] → [无翻译key添加提交缺少对应的测试提交]

### **5.3.2 交互流程**

```plantuml
@startuml
participant "开发者" as dev
participant "测试套件" as test
participant "翻译资源" as locale
participant "CI/CD" as ci

dev -> test : 编写失败测试（红）
test --> dev : ❌ 测试失败
dev -> locale : 添加翻译key和翻译值（绿）
dev -> test : 运行测试
test --> dev : ✅ 测试通过
dev -> locale : 重构key命名（重构）
dev -> test : 运行测试
test --> dev : ✅ 测试仍通过
dev -> ci : 提交代码
ci -> ci : 检查key覆盖率≥95%
ci -> ci : 比较zh-CN/en-US key一致性
ci --> dev : ✅ 构建通过

@enduml
```

### **5.3.3 异常场景**

1. **翻译key覆盖率低于95%**
   - 触发条件：CI流水线检测到翻译key覆盖率低于95%
   - 系统行为：CI构建失败，输出未覆盖的硬编码文本列表
   - 用户感知：开发者收到构建失败通知，需补充翻译key

2. **zh-CN和en-US key不一致**
   - 触发条件：CI流水线检测到某个namespace的zh-CN和en-US key集合不同
   - 系统行为：CI构建失败，输出缺失key的语言和namespace
   - 用户感知：开发者收到构建失败通知，需同步翻译文件

3. **pre-commit hook误报**
   - 触发条件：pre-commit hook将非文本字符串（如CSS类名、API路径）误判为硬编码文本
   - 系统行为：合法代码被拒绝提交
   - 用户感知：开发者需手动绕过hook或调整检测规则

## **5.4 生产级质量保障**

### **5.4.1 业务规则**

1. **方案特性分析规则**：react-i18next方案必须在项目文档中记录以下分析
   - 优势：React生态主流方案、社区活跃、与React Hook深度集成、支持namespace和懒加载、TypeScript支持良好
   - 劣势：翻译资源为JSON格式不支持复数形式的高级语法、运行时翻译有微小的性能开销、翻译文件需手动维护同步
   - 适用场景：中大型React应用的国际化需求，特别是需要按模块拆分翻译资源的场景
   - 验收条件：[项目文档包含react-i18next方案特性分析] → [分析覆盖优势、劣势、适用场景]

2. **与主流方案对比规则**：必须在项目文档中记录react-i18next与以下方案的对比结论
   - react-intl：ICU MessageFormat语法更强大（支持复数、性别），但API更重、namespace支持弱、bundle体积更大
   - lingui：编译时提取更安全、bundle更小，但社区较小、文档较少、与Zustand集成需额外处理
   - rosetta：极轻量，但功能过于简单、不支持namespace和懒加载
   - 结论：react-i18next在本系统中最优，因需要namespace拆分、Zustand集成、React Hook原生支持
   - 验收条件：[项目文档包含方案对比表] → [对比维度包含功能、性能、社区、TypeScript支持、与本系统适配度]

3. **性能优化规则**：i18n实现必须包含以下性能优化措施
   - 翻译文件按namespace懒加载：仅加载当前页面需要的namespace
   - `useTranslation` Hook的组件使用`React.memo`包装，避免语言无关的state变化触发重渲染
   - 翻译函数`t`使用`useCallback`缓存，避免每次渲染创建新函数引用
   - 大型翻译资源（如errors namespace的ErrorCodeMapper）使用`i18next-http-backend`按需加载
   - 验收条件：[Chrome DevTools Performance分析] → [语言切换操作不触发超过2次不必要的组件重渲染]

4. **快照测试规则**：关键页面的翻译输出必须包含快照测试，确保翻译变更不会意外修改UI文本
   - 验收条件：[运行快照测试] → [HudDashboard、CommandCenter、SystemSettings、LoginPage的翻译输出与快照一致]

5. **E2E中英文切换测试规则**：必须包含E2E测试验证语言切换功能
   - 测试场景1：中文→英文切换，验证所有页面文本切换为英文
   - 测试场景2：英文→中文切换，验证所有页面文本切换为中文
   - 测试场景3：刷新页面后语言偏好保持
   - 验收条件：[运行E2E测试] → [3个语言切换场景全部通过]

6. **禁止项**：禁止在翻译资源文件中存储业务逻辑
   - 验收条件：[审计翻译资源文件] → [所有翻译值为纯文本或含插值的文本，无条件判断、函数调用等逻辑]

### **5.4.2 交互流程**

```plantuml
@startuml
participant "开发者" as dev
participant "性能分析工具" as perf
participant "E2E测试" as e2e
participant "快照测试" as snap

dev -> perf : Chrome DevTools Performance录制
perf -> perf : 分析语言切换重渲染次数
perf --> dev : 重渲染≤2次 ✅

dev -> e2e : 执行中英文切换E2E测试
e2e -> e2e : 中文→英文→刷新→英文
e2e -> e2e : 英文→中文→刷新→中文
e2e --> dev : 3个场景全部通过 ✅

dev -> snap : 运行关键页面翻译快照测试
snap -> snap : 对比HudDashboard/CommandCenter/\nSystemSettings/LoginPage翻译输出
snap --> dev : 快照一致 ✅

@enduml
```

### **5.4.3 异常场景**

1. **语言切换导致布局错乱**
   - 触发条件：中文文本比英文长（或反之），导致固定宽度容器溢出
   - 系统行为：文本换行或截断，UI布局变形
   - 用户感知：导航栏、表格列、按钮等元素布局异常

2. **快照测试频繁失败**
   - 触发条件：翻译文本的正常迭代修改导致快照不一致
   - 系统行为：CI构建因快照不匹配而失败
   - 用户感知：开发者需频繁更新快照，降低测试价值

3. **E2E测试语言切换不稳定**
   - 触发条件：语言切换后部分组件未及时重渲染，导致E2E断言时文本仍为旧语言
   - 系统行为：E2E测试偶发失败
   - 用户感知：CI流水线不稳定，需多次重跑

# **6. 数据约束**

## **6.1 翻译Key**

1. **key格式**：必须遵循`namespace:section.item`三级结构，section和item使用snake_case
2. **key命名**：必须使用有语义的英文命名，禁止使用编号（如`nav:dashboard`而非`nav:item1`）
3. **key唯一性**：同一namespace内key必须唯一，跨namespace允许同名（如`common:loading`和`audit:loading`可独立存在）
4. **key稳定性**：已发布的key禁止重命名或删除，只能标记为deprecated

## **6.2 翻译资源文件**

1. **文件路径**：`frontend/src/locales/{lang}/{namespace}.json`，其中lang为`zh-CN`或`en-US`
2. **文件编码**：必须使用UTF-8无BOM
3. **JSON格式**：必须使用2空格缩进，key按字母排序
4. **文件大小**：单个namespace文件gzip后不得超过10KB

## **6.3 语言偏好**

1. **localStorage键名**：`i18n_lang`
2. **有效值**：仅允许`zh-CN`和`en-US`两个值
3. **默认值**：未设置时默认为`zh-CN`
4. **持久化时机**：用户手动切换语言时立即写入，应用启动时读取

## **6.4 Namespace与文件映射**

1. **common** → `common.json`：通用文本（加载中、确认、取消、保存、导出、无数据等）
2. **nav** → `nav.json`：导航栏文本（7个页面标签、4个状态指示器名称、版本信息）
3. **hud** → `hud.json`：HUD仪表盘文本（HMM体制矩阵、OBI指标、风控指标、NLP指标、宏观指标、持仓表格）
4. **command** → `command.json`：指令中心文本（RL参数标签、风控参数标签、Agent列表、参数提示文本）
5. **pricing** → `pricing.json`：定价页面文本（期权链列标题、Greeks名称、IV曲面、加载状态）
6. **settings** → `settings.json`：系统设置文本（网络连接、API密钥、终端偏好、系统信息、风控配置）
7. **auth** → `auth.json`：认证相关文本（登录表单、密码修改、密钥验证、引导页面）
8. **alerts** → `alerts.json`：告警中心文本（告警级别、筛选选项、操作按钮、空状态）
9. **audit** → `audit.json`：审计日志文本（列标题、操作按钮、加载状态、空状态）
10. **activity** → `activity.json`：活动日志文本（系统日志、执行流、列标题、操作按钮）
11. **errors** → `errors.json`：错误消息文本（OKX错误码、HTTP状态码、业务错误码、通用错误）

## **6.5 金融术语对照表**

1. **regime** → 体制（OKX中文版一致）
2. **margin** → 保证金
3. **margin_ratio** → 保证金率
4. **delta** → 德尔塔
5. **gamma** → 伽马
6. **theta** → 西塔
7. **vega** → 维加
8. **vanna** → 万纳
9. **charm** → 魅力
10. **vomma** → 沃马
11. **rho** → 柔
12. **greeks** → 希腊字母
13. **OBI** → 订单簿不平衡度
14. **position** → 持仓（交易上下文）
15. **implied_vol** → 隐含波动率
16. **strike** → 行权价
17. **option_type** → 期权类型
18. **bid** → 买价
19. **ask** → 卖价
20. **sniper_mode** → 狙击模式
21. **sortino** → 索提诺比率
22. **walk_forward** → 滚动前进
23. **PPO** → 近端策略优化
24. **HMM** → 隐马尔可夫模型
25. **sentiment_score** → 情绪评分
26. **hawk_dove_index** → 鹰鸽指数
27. **panic** → 恐慌
28. **bull_trend** → 牛市趋势
29. **chop** → 震荡
30. **bubble** → 泡沫

## **6.6 WS枚举值翻译映射**

1. **Regime名称**：panic→恐慌、bull_trend→牛市趋势、chop→震荡、bubble→泡沫
2. **服务名称**：data_ingestion→数据接入、hmm_engine→HMM引擎、rl_optimizer→RL优化器、redis_bus→Redis总线
3. **告警级别**：CRITICAL→严重、WARNING→警告、INFO→信息
4. **交易方向**：buy→买入、sell→卖出
5. **系统状态**：ONLINE→在线、OFFLINE→离线、DEGRADED→降级
6. **启动状态**：ALL PASSED→全部通过、DEGRADED→降级运行、FAILED→启动失败