# AVV2 前端国际化（i18n）实施任务清单

> **TDD纪律**：每个任务严格遵循 红→绿→重构 流程，先写失败测试，测试通过后才允许输出业务代码。

---

## 1. 搭建i18n基础设施与测试框架

**依赖**：无（最前置任务）
**可并行**：否（所有后续任务依赖此任务）

### 1.1 安装i18n核心依赖包

- [ ] 安装4个npm包：`i18next`、`react-i18next`、`i18next-http-backend`、`i18next-browser-languagedetector`，锁定版本号
- [ ] 安装测试依赖：`vitest`、`@testing-library/react`、`@testing-library/jest-dom`、`jsdom`
- [ ] 验证命令：`cd frontend && npm ls i18next react-i18next i18next-http-backend i18next-browser-languagedetector vitest`

**修改文件**：`frontend/package.json`、`frontend/package-lock.json`

### 1.2 配置Vitest测试框架

- [ ] 在`frontend/vite.config.ts`中添加vitest配置（test字段：environment='jsdom'、globals=true、setupFiles）
- [ ] 创建`frontend/src/test/setup.ts`测试全局配置文件（导入`@testing-library/jest-dom`）
- [ ] 在`frontend/package.json`的scripts中添加`"test": "vitest run"`和`"test:watch": "vitest"`
- [ ] 编写失败测试：创建`frontend/src/test/vitest-setup.test.ts`，断言vitest环境可用（`expect(1+1).toBe(2)`）
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/test/vitest-setup.test.ts`

**修改文件**：`frontend/vite.config.ts`、`frontend/src/test/setup.ts`、`frontend/package.json`、`frontend/src/test/vitest-setup.test.ts`

### 1.3 创建i18n初始化配置文件

- [ ] 编写失败测试：创建`frontend/src/i18n.test.ts`，断言i18next实例已初始化、默认语言为zh-CN、Fallback语言为zh-CN、11个namespace已注册
- [ ] 创建`frontend/src/i18n.ts`，配置i18next实例：
  - 使用HttpBackend懒加载翻译资源
  - 使用LanguageDetector检测语言（localStorage→navigator→zh-CN）
  - 注册11个namespace：common、nav、hud、command、pricing、settings、auth、alerts、audit、activity、errors
  - fallbackLng设为'zh-CN'
  - supportedLngs设为['zh-CN', 'en-US']
  - lookupLocalStorage设为'i18n_lang'
  - react.useSuspense设为false
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/i18n.test.ts`

**修改文件**：`frontend/src/i18n.ts`、`frontend/src/i18n.test.ts`

### 1.4 创建i18nStore（Zustand语言状态管理）

- [ ] 编写失败测试：创建`frontend/src/stores/i18nStore.test.ts`，断言：
  - 初始language为'zh-CN'
  - setLanguage('en-US')后language更新为'en-US'
  - setLanguage调用后i18n.changeLanguage被触发
- [ ] 创建`frontend/src/stores/i18nStore.ts`：
  - language状态类型为`'zh-CN' | 'en-US'`
  - setLanguage方法调用i18n.changeLanguage()并更新state
  - 初始值从i18n.language读取
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/stores/i18nStore.test.ts`

**修改文件**：`frontend/src/stores/i18nStore.ts`、`frontend/src/stores/i18nStore.test.ts`

### 1.5 将i18n集成到应用入口

- [ ] 在`frontend/src/main.tsx`最顶部添加`import './i18n'`，确保i18next在React渲染前初始化
- [ ] 验证命令：`cd frontend && npx tsc --noEmit`确认无类型错误
- [ ] 验证命令：`cd frontend && npm run build`确认构建通过

**修改文件**：`frontend/src/main.tsx`

---

## 2. 创建翻译资源文件（11个namespace × 2种语言）

**依赖**：任务1（i18n基础设施）
**可并行**：2.1~2.11各namespace之间可并行开发

### 2.1 创建common namespace翻译文件与测试

- [ ] 编写失败测试：创建`frontend/src/locales/__tests__/common.test.ts`，断言：
  - zh-CN和en-US的common.json所有key一致
  - 每个key均有非空翻译值
  - 插值变量正确性（无插值变量，此测试可简化为验证key存在）
  - Fallback行为：en-US缺失key时回退到zh-CN
- [ ] 创建`frontend/src/locales/zh-CN/common.json`，包含~25个key：loading、no_data、confirm、cancel、save、export、discard、apply、clear、dismiss、acknowledge、verify、verifying、next、skip、start、starting、side.buy、side.sell、configured、not_configured、verified、not_verified、connected、not_connected、kill_switch.title、kill_switch.confirm、checking_status、status_unavailable、startup_status、startup.all_passed、startup.degraded、startup.failed
- [ ] 创建`frontend/src/locales/en-US/common.json`，key结构与zh-CN完全一致
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/locales/__tests__/common.test.ts`

**修改文件**：`frontend/src/locales/zh-CN/common.json`、`frontend/src/locales/en-US/common.json`、`frontend/src/locales/__tests__/common.test.ts`

### 2.2 创建nav namespace翻译文件与测试

- [ ] 编写失败测试：创建`frontend/src/locales/__tests__/nav.test.ts`，断言zh-CN/en-US key一致、非空、Fallback正常
- [ ] 创建`frontend/src/locales/zh-CN/nav.json`，包含~13个key：dashboard、command_center、pricing、alert_center、audit_log、activity_log、system_settings、brand_name、brand_version、service.data_ingestion、service.hmm_engine、service.rl_optimizer、service.redis_bus
- [ ] 创建`frontend/src/locales/en-US/nav.json`，key结构与zh-CN完全一致
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/locales/__tests__/nav.test.ts`

**修改文件**：`frontend/src/locales/zh-CN/nav.json`、`frontend/src/locales/en-US/nav.json`、`frontend/src/locales/__tests__/nav.test.ts`

### 2.3 创建hud namespace翻译文件与测试

- [ ] 编写失败测试：创建`frontend/src/locales/__tests__/hud.test.ts`，断言zh-CN/en-US key一致、非空、Fallback正常
- [ ] 创建`frontend/src/locales/zh-CN/hud.json`，包含~40个key：title、regime_matrix、regime.panic、regime.bull_trend、regime.chop、regime.bubble、prob_panic、prob_bull_trend、prob_chop、prob_bubble、obi.title、obi.sniper_mode_active、risk.title、risk.margin_ratio、risk.net_delta、nlp.title、nlp.sentiment_score、nlp.hawk_dove_index、nlp.dove、nlp.neutral、nlp.hawk、macro.title、positions.title、positions.loading、positions.no_positions、positions.column.symbol、positions.column.side、positions.column.qty、positions.column.entry、positions.column.pnl、positions.column.delta
- [ ] 创建`frontend/src/locales/en-US/hud.json`，key结构与zh-CN完全一致
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/locales/__tests__/hud.test.ts`

**修改文件**：`frontend/src/locales/zh-CN/hud.json`、`frontend/src/locales/en-US/hud.json`、`frontend/src/locales/__tests__/hud.test.ts`

### 2.4 创建command namespace翻译文件与测试

- [ ] 编写失败测试：创建`frontend/src/locales/__tests__/command.test.ts`，断言zh-CN/en-US key一致、非空、Fallback正常、插值正确性（window_info含current/total/sortino插值）
- [ ] 创建`frontend/src/locales/zh-CN/command.json`，包含~30个key：title、subtitle、window_info（含插值）、rl.title、rl.hmm_smoothing_coefficient、rl.hmm_smoothing_coefficient_hint、rl.kama_efficiency_sensitivity、rl.iv_delta_slope、rl.iv_delta_slope_hint、rl.soft_update_tau、rl.soft_update_tau_hint、rl.prior_strength_alpha、rl.prior_strength_alpha_hint、risk.title、risk.max_margin_ratio、risk.max_margin_ratio_hint、risk.max_delta_abs、risk.max_delta_abs_hint、agents.title、agents.no_agents
- [ ] 创建`frontend/src/locales/en-US/command.json`，key结构与zh-CN完全一致
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/locales/__tests__/command.test.ts`

**修改文件**：`frontend/src/locales/zh-CN/command.json`、`frontend/src/locales/en-US/command.json`、`frontend/src/locales/__tests__/command.test.ts`

### 2.5 创建pricing namespace翻译文件与测试

- [ ] 编写失败测试：创建`frontend/src/locales/__tests__/pricing.test.ts`，断言zh-CN/en-US key一致、非空、Fallback正常
- [ ] 创建`frontend/src/locales/zh-CN/pricing.json`，包含~25个key：title、subtitle、option_chain、loading、load_failed、greeks_summary、iv_surface、iv_surface_placeholder、column.symbol、column.strike、column.type、column.bid、column.ask、column.iv、column.delta、column.gamma、column.theta、column.vega、column.vanna、column.charm、column.vomma、greeks.delta、greeks.gamma、greeks.theta、greeks.vega、greeks.vanna、greeks.charm、greeks.vomma、greeks.rho
- [ ] 创建`frontend/src/locales/en-US/pricing.json`，key结构与zh-CN完全一致
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/locales/__tests__/pricing.test.ts`

**修改文件**：`frontend/src/locales/zh-CN/pricing.json`、`frontend/src/locales/en-US/pricing.json`、`frontend/src/locales/__tests__/pricing.test.ts`

### 2.6 创建settings namespace翻译文件与测试

- [ ] 编写失败测试：创建`frontend/src/locales/__tests__/settings.test.ts`，断言zh-CN/en-US key一致、非空、Fallback正常
- [ ] 创建`frontend/src/locales/zh-CN/settings.json`，包含~50个key：title、subtitle、discard_changes、apply_config、network.title、network.redis_endpoint、network.db_connection、api_keys.title、api_keys.add_key、api_keys.sandbox_mode、api_keys.modal_title、api_keys.fill_all_fields、api_keys.verify_failed、api_keys.verify_failed_generic、preferences.title、preferences.data_density、preferences.data_density_desc、preferences.data_density_high、preferences.data_density_normal、preferences.audio_alerts、preferences.audio_alerts_desc、system_info.title、system_info.core_version、system_info.kernel_status、system_info.uptime、system_info.memory_usage、system_info.redis、system_info.http_requests、system_info.auth_failures、system_info.rate_limit_rejections、system_info.latency_p95、kernel_status.ONLINE、kernel_status.OFFLINE、kernel_status.DEGRADED、risk_config.title、risk_config.no_data
- [ ] 创建`frontend/src/locales/en-US/settings.json`，key结构与zh-CN完全一致
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/locales/__tests__/settings.test.ts`

**修改文件**：`frontend/src/locales/zh-CN/settings.json`、`frontend/src/locales/en-US/settings.json`、`frontend/src/locales/__tests__/settings.test.ts`

### 2.7 创建auth namespace翻译文件与测试

- [ ] 编写失败测试：创建`frontend/src/locales/__tests__/auth.test.ts`，断言zh-CN/en-US key一致、非空、Fallback正常
- [ ] 创建`frontend/src/locales/zh-CN/auth.json`，包含~35个key：login.title、login.username、login.password、login.submit、login.submitting、login.failed、password_change.title、password_change.forced_title、password_change.old_password、password_change.new_password、password_change.confirm_password、password_change.submit、password_change.submitting、password_change.min_length、password_change.no_default、password_change.mismatch、password_change.failed、onboarding.welcome_title、onboarding.welcome_desc、onboarding.api_config_title、onboarding.api_config_desc、onboarding.system_check_title、onboarding.system_check_desc、onboarding.api_key_placeholder、onboarding.secret_key_placeholder、onboarding.passphrase_placeholder、onboarding.sandbox_mode、onboarding.verify、onboarding.verifying、onboarding.verify_failed、onboarding.verify_success、onboarding.checking_system、onboarding.system_check_failed、onboarding.kernel、onboarding.memory
- [ ] 创建`frontend/src/locales/en-US/auth.json`，key结构与zh-CN完全一致
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/locales/__tests__/auth.test.ts`

**修改文件**：`frontend/src/locales/zh-CN/auth.json`、`frontend/src/locales/en-US/auth.json`、`frontend/src/locales/__tests__/auth.test.ts`

### 2.8 创建alerts namespace翻译文件与测试

- [ ] 编写失败测试：创建`frontend/src/locales/__tests__/alerts.test.ts`，断言zh-CN/en-US key一致、非空、Fallback正常、插值正确性（alert_count含count插值）
- [ ] 创建`frontend/src/locales/zh-CN/alerts.json`，包含~20个key：title、clear_all、level.ALL、level.CRITICAL、level.WARNING、level.INFO、module.ALL、alert_count（含插值）、no_alerts、dismiss、critical_modal.title、critical_modal.acknowledge
- [ ] 创建`frontend/src/locales/en-US/alerts.json`，key结构与zh-CN完全一致
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/locales/__tests__/alerts.test.ts`

**修改文件**：`frontend/src/locales/zh-CN/alerts.json`、`frontend/src/locales/en-US/alerts.json`、`frontend/src/locales/__tests__/alerts.test.ts`

### 2.9 创建audit namespace翻译文件与测试

- [ ] 编写失败测试：创建`frontend/src/locales/__tests__/audit.test.ts`，断言zh-CN/en-US key一致、非空、Fallback正常
- [ ] 创建`frontend/src/locales/zh-CN/audit.json`，包含~15个key：title、export、loading、no_logs、load_failed、column.timestamp、column.module、column.level、column.message
- [ ] 创建`frontend/src/locales/en-US/audit.json`，key结构与zh-CN完全一致
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/locales/__tests__/audit.test.ts`

**修改文件**：`frontend/src/locales/zh-CN/audit.json`、`frontend/src/locales/en-US/audit.json`、`frontend/src/locales/__tests__/audit.test.ts`

### 2.10 创建activity namespace翻译文件与测试

- [ ] 编写失败测试：创建`frontend/src/locales/__tests__/activity.test.ts`，断言zh-CN/en-US key一致、非空、Fallback正常
- [ ] 创建`frontend/src/locales/zh-CN/activity.json`，包含~15个key：system_log、execution_feed、export、clear、column.timestamp、column.source、column.level、column.payload、column.sym、column.side、column.size、column.price、column.obi
- [ ] 创建`frontend/src/locales/en-US/activity.json`，key结构与zh-CN完全一致
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/locales/__tests__/activity.test.ts`

**修改文件**：`frontend/src/locales/zh-CN/activity.json`、`frontend/src/locales/en-US/activity.json`、`frontend/src/locales/__tests__/activity.test.ts`

### 2.11 创建errors namespace翻译文件与测试

- [ ] 编写失败测试：创建`frontend/src/locales/__tests__/errors.test.ts`，断言zh-CN/en-US key一致、非空、Fallback正常
- [ ] 创建`frontend/src/locales/zh-CN/errors.json`，包含~20个key：unknown、okx.51001、okx.51002、okx.51003、okx.51401、okx.51410、http.401、http.403、http.429、http.500、http.502、http.503、business.MARGIN_EXCEEDED、business.MMP_FROZEN、business.INVALID_CREDENTIALS、business.TOKEN_EXPIRED、business.RATE_LIMITED、business.WEAK_PASSWORD、business.PASSWORD_MISMATCH、business.KEY_VERIFICATION_FAILED
- [ ] 创建`frontend/src/locales/en-US/errors.json`，key结构与zh-CN完全一致
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/locales/__tests__/errors.test.ts`

**修改文件**：`frontend/src/locales/zh-CN/errors.json`、`frontend/src/locales/en-US/errors.json`、`frontend/src/locales/__tests__/errors.test.ts`

---

## 3. 创建LanguageSwitcher组件

**依赖**：任务1.4（i18nStore）
**可并行**：与任务2可并行

### 3.1 实现LanguageSwitcher组件与测试

- [ ] 编写失败测试：创建`frontend/src/components/shared/LanguageSwitcher.test.tsx`，断言：
  - 渲染"中文"和"English"两个切换按钮
  - 当前语言按钮高亮显示
  - 点击"English"后调用setLanguage('en-US')
  - 点击"中文"后调用setLanguage('zh-CN')
- [ ] 创建`frontend/src/components/shared/LanguageSwitcher.tsx`：
  - 渲染"中文 | English"切换按钮组
  - 当前语言按钮高亮（使用useI18nStore获取language状态）
  - 点击调用useI18nStore().setLanguage()
  - 支持className属性
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/components/shared/LanguageSwitcher.test.tsx`

**修改文件**：`frontend/src/components/shared/LanguageSwitcher.tsx`、`frontend/src/components/shared/LanguageSwitcher.test.tsx`

---

## 4. 改造AppShell导航栏与集成LanguageSwitcher

**依赖**：任务2.2（nav namespace）、任务3.1（LanguageSwitcher）
**可并行**：否（全局布局组件，后续页面改造依赖此任务确认布局正确）

### 4.1 改造AppShell组件国际化

- [ ] 编写失败测试：创建`frontend/src/components/layout/AppShell.test.tsx`，断言：
  - 中文环境下导航标签显示"HUD 仪表盘"等中文
  - 英文环境下导航标签显示"HUD Dashboard"等英文
  - StatusIndicator标签根据语言切换显示翻译文本
  - LanguageSwitcher组件在header区域渲染
- [ ] 修改`frontend/src/components/layout/AppShell.tsx`：
  - 添加`import { useTranslation } from 'react-i18next'`
  - 添加`const { t } = useTranslation('nav')`
  - NAV_ITEMS从模块级常量移入组件内，label改为t()调用
  - StatusIndicator的label改为t()调用
  - 版本信息改为t()调用
  - 在header区域添加LanguageSwitcher组件
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/components/layout/AppShell.test.tsx`

**修改文件**：`frontend/src/components/layout/AppShell.tsx`、`frontend/src/components/layout/AppShell.test.tsx`

---

## 5. 改造页面组件（按namespace分组，可并行）

**依赖**：任务2（对应namespace翻译文件）、任务4.1（AppShell布局确认）
**可并行**：5.1~5.7各页面改造之间可并行

### 5.1 改造HudDashboard与PositionsSection（hud namespace）

- [ ] 编写失败测试：创建`frontend/src/pages/hud/HudDashboard.test.tsx`，断言：
  - 中文环境下标题显示"HUD 仪表盘"
  - 英文环境下标题显示"HUD Dashboard"
  - regime名称翻译正确（panic→恐慌/Panic）
  - SliderIndicator markers翻译正确
- [ ] 修改`frontend/src/pages/hud/HudDashboard.tsx`：
  - 添加`const { t } = useTranslation('hud')`
  - 替换所有硬编码文本为t()调用
  - regime图例文本使用t()翻译
  - SliderIndicator的markers数组改为动态翻译
- [ ] 编写失败测试：创建`frontend/src/components/shared/PositionsSection.test.tsx`，断言中英文列标题翻译正确
- [ ] 修改`frontend/src/components/shared/PositionsSection.tsx`：
  - 添加`const { t } = useTranslation('hud')`
  - 列标题改为t()调用
  - 空状态文本改为t()调用
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/pages/hud/HudDashboard.test.tsx src/components/shared/PositionsSection.test.tsx`

**修改文件**：`frontend/src/pages/hud/HudDashboard.tsx`、`frontend/src/components/shared/PositionsSection.tsx`、`frontend/src/pages/hud/HudDashboard.test.tsx`、`frontend/src/components/shared/PositionsSection.test.tsx`

### 5.2 改造CommandCenter（command namespace）

- [ ] 编写失败测试：创建`frontend/src/pages/command-center/CommandCenter.test.tsx`，断言：
  - 中文环境下标题显示"指令中心"
  - 英文环境下标题显示"Command Center"
  - window_info插值翻译正确（含current/total/sortino变量）
  - hint文本翻译正确
- [ ] 修改`frontend/src/pages/command-center/CommandCenter.tsx`：
  - 添加`const { t } = useTranslation('command')`
  - 替换所有硬编码文本为t()调用
  - PPO状态栏使用t('command:window_info', {current, total, sortino})插值
  - hint文本改为t()调用
  - RL参数label（技术参数名如hmm_smoothing_coefficient）保持英文不变
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/pages/command-center/CommandCenter.test.tsx`

**修改文件**：`frontend/src/pages/command-center/CommandCenter.tsx`、`frontend/src/pages/command-center/CommandCenter.test.tsx`

### 5.3 改造PricingPage（pricing namespace）

- [ ] 编写失败测试：创建`frontend/src/pages/pricing/PricingPage.test.tsx`，断言：
  - 中文环境下标题显示"策略定价"
  - 英文环境下标题显示"Strategy Pricing"
  - 期权链列标题翻译正确
  - Greeks名称翻译正确
- [ ] 修改`frontend/src/pages/pricing/PricingPage.tsx`：
  - 添加`const { t } = useTranslation('pricing')`
  - OPTION_COLUMNS从模块级常量移入组件内，label改为t()调用
  - greekSummary的name字段改为翻译key
  - 所有硬编码文本替换为t()调用
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/pages/pricing/PricingPage.test.tsx`

**修改文件**：`frontend/src/pages/pricing/PricingPage.tsx`、`frontend/src/pages/pricing/PricingPage.test.tsx`

### 5.4 改造SystemSettings及关联组件（settings namespace）

- [ ] 编写失败测试：创建`frontend/src/pages/system-settings/SystemSettings.test.tsx`，断言：
  - 中文环境下标题显示"系统配置"
  - 英文环境下标题显示"System Settings"
  - 状态文本翻译正确（已配置/未配置等使用common namespace）
  - kernel_status枚举翻译正确
- [ ] 修改`frontend/src/pages/system-settings/SystemSettings.tsx`：
  - 添加`const { t } = useTranslation('settings')`
  - 替换所有硬编码中文文本为t()调用
  - 状态文本（已配置/未配置等）使用common namespace的t()调用
  - kernel_status枚举通过translateKernelStatus()翻译
- [ ] 编写失败测试：创建`frontend/src/components/shared/AddExchangeKeyModal.test.tsx`，断言中英文文本翻译正确
- [ ] 修改`frontend/src/components/shared/AddExchangeKeyModal.tsx`：
  - 添加`const { t } = useTranslation('settings')`
  - 替换所有硬编码文本为t()调用
- [ ] 编写失败测试：创建`frontend/src/components/shared/RiskConfigSection.test.tsx`，断言中英文文本翻译正确
- [ ] 修改`frontend/src/components/shared/RiskConfigSection.tsx`：
  - 添加`const { t } = useTranslation('settings')`
  - 替换所有硬编码文本为t()调用
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/pages/system-settings/SystemSettings.test.tsx src/components/shared/AddExchangeKeyModal.test.tsx src/components/shared/RiskConfigSection.test.tsx`

**修改文件**：`frontend/src/pages/system-settings/SystemSettings.tsx`、`frontend/src/components/shared/AddExchangeKeyModal.tsx`、`frontend/src/components/shared/RiskConfigSection.tsx`、`frontend/src/pages/system-settings/SystemSettings.test.tsx`、`frontend/src/components/shared/AddExchangeKeyModal.test.tsx`、`frontend/src/components/shared/RiskConfigSection.test.tsx`

### 5.5 改造LoginPage、PasswordChangeModal与OnboardingPage（auth namespace）

- [ ] 编写失败测试：创建`frontend/src/pages/login/LoginPage.test.tsx`，断言：
  - 中文环境下按钮显示"登录"
  - 英文环境下按钮显示"Login"
  - 登录失败消息翻译正确
- [ ] 修改`frontend/src/pages/login/LoginPage.tsx`：
  - 添加`const { t } = useTranslation('auth')`
  - 替换所有硬编码文本为t()调用
- [ ] 编写失败测试：创建`frontend/src/components/shared/PasswordChangeModal.test.tsx`，断言中英文表单标签和验证消息翻译正确
- [ ] 修改`frontend/src/components/shared/PasswordChangeModal.tsx`：
  - 添加`const { t } = useTranslation('auth')`
  - 替换所有硬编码文本为t()调用（包括验证消息）
- [ ] 编写失败测试：创建`frontend/src/pages/onboarding/OnboardingPage.test.tsx`，断言中英文步骤标题和按钮翻译正确
- [ ] 修改`frontend/src/pages/onboarding/OnboardingPage.tsx`：
  - 添加`const { t } = useTranslation('auth')`
  - STEPS数组从模块级常量移入组件内动态生成
  - 替换所有硬编码文本为t()调用
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/pages/login/LoginPage.test.tsx src/components/shared/PasswordChangeModal.test.tsx src/pages/onboarding/OnboardingPage.test.tsx`

**修改文件**：`frontend/src/pages/login/LoginPage.tsx`、`frontend/src/components/shared/PasswordChangeModal.tsx`、`frontend/src/pages/onboarding/OnboardingPage.tsx`、`frontend/src/pages/login/LoginPage.test.tsx`、`frontend/src/components/shared/PasswordChangeModal.test.tsx`、`frontend/src/pages/onboarding/OnboardingPage.test.tsx`

### 5.6 改造AlertCenterPage与CriticalAlertModal（alerts namespace）

- [ ] 编写失败测试：创建`frontend/src/pages/alerts/AlertCenterPage.test.tsx`，断言：
  - 中文环境下标题显示"告警中心"
  - 英文环境下标题显示"ALERT CENTER"
  - 告警级别翻译正确（CRITICAL→严重/CRITICAL）
  - alert_count插值翻译正确
- [ ] 修改`frontend/src/pages/alerts/AlertCenterPage.tsx`：
  - 添加`const { t } = useTranslation('alerts')`
  - 替换所有硬编码文本为t()调用
  - 告警级别筛选选项使用t()翻译
  - alert.level展示使用translateAlertLevel()
- [ ] 编写失败测试：创建`frontend/src/components/shared/CriticalAlertModal.test.tsx`，断言中英文文本翻译正确
- [ ] 修改`frontend/src/components/shared/CriticalAlertModal.tsx`：
  - 添加`const { t } = useTranslation('alerts')`
  - 替换硬编码文本为t()调用
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/pages/alerts/AlertCenterPage.test.tsx src/components/shared/CriticalAlertModal.test.tsx`

**修改文件**：`frontend/src/pages/alerts/AlertCenterPage.tsx`、`frontend/src/components/shared/CriticalAlertModal.tsx`、`frontend/src/pages/alerts/AlertCenterPage.test.tsx`、`frontend/src/components/shared/CriticalAlertModal.test.tsx`

### 5.7 改造AuditLogPage与ActivityLog（audit + activity namespace）

- [ ] 编写失败测试：创建`frontend/src/pages/audit/AuditLogPage.test.tsx`，断言：
  - 中文环境下标题显示"审计日志"
  - 英文环境下标题显示"AUDIT LOG"
  - 列标题翻译正确
- [ ] 修改`frontend/src/pages/audit/AuditLogPage.tsx`：
  - 添加`const { t } = useTranslation('audit')`
  - 替换所有硬编码文本为t()调用
- [ ] 编写失败测试：创建`frontend/src/pages/activity-log/ActivityLog.test.tsx`，断言中英文文本翻译正确
- [ ] 修改`frontend/src/pages/activity-log/ActivityLog.tsx`：
  - 添加`const { t } = useTranslation('activity')`
  - LOG_COLUMNS和EXEC_COLUMNS从模块级常量移入组件内动态生成
  - 替换所有硬编码文本为t()调用
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/pages/audit/AuditLogPage.test.tsx src/pages/activity-log/ActivityLog.test.tsx`

**修改文件**：`frontend/src/pages/audit/AuditLogPage.tsx`、`frontend/src/pages/activity-log/ActivityLog.tsx`、`frontend/src/pages/audit/AuditLogPage.test.tsx`、`frontend/src/pages/activity-log/ActivityLog.test.tsx`

### 5.8 改造KillSwitch与StartupProgress（common namespace扩展）

- [ ] 编写失败测试：创建`frontend/src/components/shared/KillSwitch.test.tsx`，断言中英文文本翻译正确
- [ ] 修改`frontend/src/components/shared/KillSwitch.tsx`：
  - 添加`const { t } = useTranslation('common')`
  - 替换"KILL SWITCH"和"CONFIRM KILL"为t()调用
- [ ] 编写失败测试：创建`frontend/src/components/shared/StartupProgress.test.tsx`，断言中英文文本翻译正确
- [ ] 修改`frontend/src/components/shared/StartupProgress.tsx`：
  - 添加`const { t } = useTranslation('common')`
  - 替换所有硬编码文本为t()调用
  - 启动状态枚举（ALL PASSED/DEGRADED/FAILED）翻译正确
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/components/shared/KillSwitch.test.tsx src/components/shared/StartupProgress.test.tsx`

**修改文件**：`frontend/src/components/shared/KillSwitch.tsx`、`frontend/src/components/shared/StartupProgress.tsx`、`frontend/src/components/shared/KillSwitch.test.tsx`、`frontend/src/components/shared/StartupProgress.test.tsx`

---

## 6. ErrorCodeMapper与API客户端国际化

**依赖**：任务2.11（errors namespace）、任务1.3（i18n实例）
**可并行**：6.1和6.2可并行

### 6.1 改造ErrorCodeMapper使用i18n.t()

- [ ] 编写失败测试：创建`frontend/src/utils/ErrorCodeMapper.test.ts`，断言：
  - 中文环境下mapErrorCode("MARGIN_EXCEEDED")返回"保证金不足"
  - 英文环境下mapErrorCode("MARGIN_EXCEEDED")返回"Insufficient margin"
  - 中文环境下mapErrorCode("51001")返回"账户余额不足"
  - 英文环境下mapErrorCode("51001")返回"Insufficient account balance"
  - 未知错误码返回通用消息（中英文）
  - HTTP状态码映射正确
- [ ] 修改`frontend/src/utils/ErrorCodeMapper.ts`：
  - 添加`import i18n from '../i18n'`
  - 删除3个硬编码映射表（OKX_ERROR_MAP、HTTP_STATUS_MAP、BUSINESS_CODE_MAP）
  - 改为3个key查找表（仅存key是否存在，不存翻译值）
  - mapErrorCode()内部改为调用i18n.t()获取翻译
  - 保持函数签名不变（同步调用语义）
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/utils/ErrorCodeMapper.test.ts`

**修改文件**：`frontend/src/utils/ErrorCodeMapper.ts`、`frontend/src/utils/ErrorCodeMapper.test.ts`

### 6.2 改造API客户端硬编码中文

- [ ] 编写失败测试：创建`frontend/src/api/client.test.ts`，断言：
  - Token过期时中文环境抛出"登录已过期"
  - Token过期时英文环境抛出"Session expired"
- [ ] 修改`frontend/src/api/client.ts`：
  - 添加`import i18n from '../i18n'`
  - 第71行`"登录已过期"`改为`i18n.t('errors:business.TOKEN_EXPIRED')`
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/api/client.test.ts`

**修改文件**：`frontend/src/api/client.ts`、`frontend/src/api/client.test.ts`

---

## 7. WS枚举翻译工具函数

**依赖**：任务2（对应namespace翻译文件）、任务1.3（i18n实例）
**可并行**：与任务5可并行

### 7.1 创建wsEnumTranslator工具与测试

- [ ] 编写失败测试：创建`frontend/src/utils/wsEnumTranslator.test.ts`，断言：
  - translateRegime("panic")：中文→"恐慌"，英文→"Panic"
  - translateRegime("bull_trend")：中文→"牛市趋势"，英文→"Bull Trend"
  - translateService("data_ingestion")：中文→"数据接入"，英文→"Data Ingestion"
  - translateAlertLevel("CRITICAL")：中文→"严重"，英文→"CRITICAL"
  - translateSide("buy")：中文→"买入"，英文→"Buy"
  - translateKernelStatus("ONLINE")：中文→"在线"，英文→"ONLINE"
  - 未知枚举值Fallback：translateRegime("unknown_regime")→返回"unknown_regime"
- [ ] 创建`frontend/src/utils/wsEnumTranslator.ts`：
  - 导入i18n实例
  - 实现5个翻译函数：translateRegime、translateService、translateAlertLevel、translateSide、translateKernelStatus
  - 每个函数第二个参数为Fallback值（返回原始枚举值）
- [ ] 运行测试确认通过：`cd frontend && npx vitest run src/utils/wsEnumTranslator.test.ts`

**修改文件**：`frontend/src/utils/wsEnumTranslator.ts`、`frontend/src/utils/wsEnumTranslator.test.ts`

---

## 8. 翻译资源文件部署配置

**依赖**：任务2（翻译文件已创建）
**可并行**：与任务5~7可并行

### 8.1 配置翻译文件为Vite静态资源

- [ ] 将`frontend/src/locales/`目录移动到`frontend/public/locales/`，使i18next-http-backend可通过`/locales/{{lng}}/{{ns}}.json`路径加载
- [ ] 验证i18n.ts中backend.loadPath配置与public目录结构匹配
- [ ] 验证命令：`cd frontend && npm run build`，确认构建产物中包含locales目录
- [ ] 验证命令：`cd frontend && npm run preview`，手动检查`http://localhost:4173/locales/zh-CN/common.json`可访问

**修改文件**：翻译JSON文件位置迁移、`frontend/src/i18n.ts`（如需调整loadPath）

---

## 9. 集成测试与质量验证

**依赖**：任务1~8全部完成
**可并行**：否（最终验证任务）

### 9.1 运行全量翻译key一致性检查

- [ ] 编写脚本或测试：验证所有11个namespace的zh-CN和en-US翻译JSON文件key集合完全一致
- [ ] 编写脚本或测试：验证每个key均有非空翻译值
- [ ] 编写脚本或测试：验证翻译key覆盖率≥95%（已提取为翻译key的硬编码文本数 / 硬编码文本总数）
- [ ] 运行命令：`cd frontend && npx vitest run src/locales/__tests__/`

**修改文件**：`frontend/src/locales/__tests__/consistency.test.ts`（新增）

### 9.2 运行全量单元测试

- [ ] 运行命令：`cd frontend && npx vitest run`，确认所有测试通过
- [ ] 检查无硬编码中英文文本遗漏：全局搜索组件中的中文字符串和英文UI文本，确认均已替换为t()调用
- [ ] 验证TypeScript编译无错误：`cd frontend && npx tsc --noEmit`

### 9.3 构建验证与功能回归

- [ ] 运行命令：`cd frontend && npm run build`，确认构建成功
- [ ] 手动验证：启动开发服务器`npm run dev`，逐页面检查中英文切换功能
- [ ] 手动验证：刷新页面后语言偏好保持（localStorage持久化）
- [ ] 手动验证：ErrorCodeMapper在切换语言后返回对应语言的错误消息
- [ ] 手动验证：WS枚举值（regime、服务名称）在切换语言后显示正确翻译

### 9.4 性能验证

- [ ] 使用Chrome DevTools Performance录制语言切换操作，确认重渲染次数≤2次
- [ ] 验证翻译文件gzip后总体积≤50KB，单个namespace文件≤10KB
- [ ] 验证已加载的namespace不重复请求（Network面板检查）

---

## 任务依赖关系图

```
1.1 安装依赖
  ↓
1.2 配置Vitest ←→ 1.3 创建i18n.ts ←→ 1.4 创建i18nStore
  ↓                                    ↓
1.5 集成入口                     3.1 LanguageSwitcher
  ↓                                    ↓
2.1~2.11 翻译文件（可并行）  ←→  4.1 AppShell改造
  ↓                                    ↓
5.1~5.8 页面改造（可并行）     6.1~6.2 ErrorCodeMapper
  ↓                                    ↓
7.1 WS枚举翻译               8.1 翻译文件部署配置
  ↓                                    ↓
9.1~9.4 集成测试与质量验证（全量测试）
```

---

## 关键约束提醒

1. **TDD纪律**：每个子任务必须先编写失败测试（红），再实现功能使测试通过（绿），最后重构（重构）
2. **翻译key命名**：遵循`namespace:section.item`三级结构，section和item使用snake_case
3. **禁止跨namespace引用**：使用hud namespace的组件不得引用settings的key（common namespace除外，所有组件均可引用）
4. **非React组件中使用i18n.t()**：ErrorCodeMapper、api/client.ts等非组件模块直接导入i18n实例调用，不可使用useTranslation Hook
5. **金融术语一致性**：所有金融术语翻译必须与OKX中文版保持一致，参照spec.md第6.5节术语对照表
6. **模块级常量改造**：NAV_ITEMS、OPTION_COLUMNS、STEPS等模块级常量需移入组件内通过useTranslation动态生成
7. **Fallback机制**：任何翻译key缺失时必须Fallback到zh-CN默认值，禁止显示key路径给用户