# ETL Remediation — 编码任务清单

> 基于 `spec.md` 需求规格与 `design.md` 技术设计生成
> 目标：封堵 IV 物理谬误、替换 API 限流导致的宏观数据退化、特征矩阵输出前强制健康度质检

---

## 1. 数据模型扩展

- [ ] 在 `src/ml_training/models/rolling_etl_models.py` 中新增 `ColumnStats` 数据类
  - 字段：`column_name: str`、`null_ratio: float`、`min_value: Optional[float]`、`max_value: Optional[float]`、`variance: Optional[float]`、`is_constant: bool`、`is_all_zero: bool`、`extreme_value_warnings: Tuple[str, ...] = ()`
  - 使用 `@dataclass(frozen=True)`
  - 不修改已有数据类

- [ ] 在 `src/ml_training/models/rolling_etl_models.py` 中新增 `HealthCheckReport` 数据类
  - 字段：`total_rows: int`、`total_columns: int`、`column_stats: Tuple[ColumnStats, ...]`、`passed: bool`、`failed_assertions: Tuple[str, ...] = ()`
  - 使用 `@dataclass(frozen=True)`

- [ ] 在 `src/ml_training/models/rolling_etl_models.py` 中新增 `IVFloorEnforcementLog` 数据类
  - 字段：`strike: float`、`timestamp: float`、`original_iv: Optional[float]`、`filled_iv: Optional[float]`、`reason: str`
  - reason 取值范围：`"below_floor"` / `"above_ceiling"` / `"is_zero"` / `"is_nan"`
  - 使用 `@dataclass(frozen=True)`

- [ ] 在 `src/ml_training/models/rolling_etl_models.py` 中新增 `MacroCSVSpec` 数据类与 `REQUIRED_MACRO_FILES` 常量
  - `MacroCSVSpec` 字段：`filename: str`、`value_columns: Tuple[str, ...]`、`date_column: str = "date"`
  - `REQUIRED_MACRO_FILES` 定义四个规格：DGS10.csv(dgs10)、SPX.csv(spx)、VIX.csv(vix)、FundingRate_OI.csv(funding_rate, oi)
  - 使用 `@dataclass(frozen=True)`

- [ ] 在 `src/ml_training/models/rolling_etl_models.py` 中新增 `PHYSICAL_RANGES` 字典常量
  - 键值对：`"30D_ATM_IV": (0.05, 5.0)`、`"25_Delta_Skew": (-5.0, 5.0)`、`"dgs10": (0.0, 30.0)`、`"vix": (0.0, 100.0)`、`"spx": (0.0, float("inf"))`、`"funding_rate": (-1.0, 1.0)`、`"oi": (0.0, float("inf"))`

- [ ] 在 `src/ml_training/models/rolling_etl_models.py` 的 `RollingETLConfig` 中新增字段
  - `macro_data_dir: str = "data/historical/macro"`
  - `iv_floor_low: float = 0.05`
  - `iv_floor_high: float = 5.0`
  - `join_asof_tolerance: str = "1d"`
  - `health_check_enabled: bool = True`
  - 不修改已有字段

- [ ] 验收：运行 `pytest tests/test_ml_training/test_rolling_etl.py -x` 确保现有测试不受影响

---

## 2. 静态宏观 CSV 数据文件创建

- [ ] 创建目录 `data/historical/macro/`（如不存在）

- [ ] 创建 `data/historical/macro/DGS10.csv`
  - 列：`date`（YYYY-MM-DD）、`dgs10`（Float64）
  - 日期范围：2019-06-03 ~ 2026-06-30，工作日频（跳过周末）
  - 值域：dgs10 ∈ [0.0, 30.0]，典型值 1.0~5.0
  - 示例首行：`2019-06-03,2.14`

- [ ] 创建 `data/historical/macro/SPX.csv`
  - 列：`date`（YYYY-MM-DD）、`spx`（Float64）
  - 日期范围：2019-06-03 ~ 2026-06-30，工作日频
  - 值域：spx > 0，典型值 2800~5500
  - 示例首行：`2019-06-03,2788.86`

- [ ] 创建 `data/historical/macro/VIX.csv`
  - 列：`date`（YYYY-MM-DD）、`vix`（Float64）
  - 日期范围：2019-06-03 ~ 2026-06-30，工作日频
  - 值域：vix ∈ [0.0, 100.0]，典型值 12~35
  - 示例首行：`2019-06-03,15.54`

- [ ] 创建 `data/historical/macro/FundingRate_OI.csv`
  - 列：`date`（YYYY-MM-DD）、`funding_rate`（Float64）、`oi`（Float64）
  - 日期范围：2019-06-03 ~ 2026-06-30，日频
  - 值域：funding_rate ∈ [-1.0, 1.0]，oi ≥ 0
  - 示例首行：`2019-06-03,0.0102,125000.5`

- [ ] 验收：用 `pl.read_csv` 逐文件读取，确认列名、类型、行数、日期范围符合规格

---

## 3. IVFloorEnforcer 实现

- [ ] 创建 `src/ml_training/iv_floor_enforcer.py`，实现 `IVFloorEnforcer` 类
  - 构造函数参数：`iv_floor_low: float = 0.05`、`iv_floor_high: float = 5.0`
  - 公开方法 `enforce(iv_results: List[IVResult]) -> List[IVResult]`：对 IV 反算结果执行物理护城河检查
  - 内部方法 `_to_dataframe(iv_results: List[IVResult]) -> pl.DataFrame`：将 List[IVResult] 转为 polars DataFrame，包含 instrument_name、timestamp、strike、iv、delta、dte、option_type 列
  - 内部方法 `_from_dataframe(df: pl.DataFrame) -> List[IVResult]`：将 polars DataFrame 转回 List[IVResult]
  - 核心逻辑：使用 polars 向量化操作标记无效 IV（iv < 0.05 | iv > 5.0 | iv is null | iv == 0.0），将无效 IV 设为 null，按 strike 分组按 timestamp 排序后执行 `forward_fill().over("strike")`
  - 拦截日志：每个被拦截的 IV 记录 `logger.warn("iv_intercepted", strike=..., timestamp=..., original_iv=..., filled_iv=..., reason=...)`
  - 无历史有效 IV 时保留 NaN 并记录 WARN 告警
  - 禁止使用 bfill，禁止跨行权价填充

- [ ] 验收：构造包含 IV=0.00、IV=0.03、IV=6.0、IV=NaN、IV=0.50 的 List[IVResult]，调用 enforce() 后确认：
  - IV=0.00 被拦截并填充
  - IV=0.03 被拦截并填充
  - IV=6.0 被拦截并填充
  - IV=NaN 被拦截并填充
  - IV=0.50 保留原值

---

## 4. StaticMacroInjector 实现

- [ ] 创建 `src/ml_training/static_macro_injector.py`，实现 `StaticMacroInjector` 类
  - 构造函数参数：`macro_dir: str = "data/historical/macro"`、`join_asof_tolerance: str = "1d"`
  - 公开方法 `precheck() -> None`：检查 `macro_dir` 下四个 CSV 文件是否存在，缺失则抛出 `FileNotFoundError`，消息包含缺失文件路径
  - 公开方法 `inject(monthly_features: MonthlyFeatureMatrix) -> pl.DataFrame`：
    - 从 MonthlyFeatureMatrix 构建 option_df（date、30D_ATM_IV、25_Delta_Skew、25_Delta_Skew_interpolated 列）
    - 使用 `pl.read_csv` 读取四个 CSV 文件，解析 date 列为 `pl.Date` 类型
    - 依次对 DGS10、SPX、VIX、FundingRate_OI 执行 `join_asof`，`strategy="backward"`，`tolerance=join_asof_tolerance`
    - 对宏观列执行 `forward_fill()`
    - 返回含期权特征 + 宏观特征的完整 DataFrame
  - 内部方法 `_load_csv(filename: str) -> pl.DataFrame`：读取单个 CSV 文件，解析 date 列
  - 内部方法 `_join_asof_macro(option_df: pl.DataFrame, macro_df: pl.DataFrame, col_name: str) -> pl.DataFrame`：执行单次 join_asof
  - 禁止发起任何网络请求，禁止使用 pandas，禁止使用 bfill

- [ ] 验收：使用 Task 2 创建的 CSV 文件 + 模拟 MonthlyFeatureMatrix，调用 inject() 后确认：
  - 返回 DataFrame 包含 dgs10、spx、vix、funding_rate、oi 五个宏观列
  - 宏观列无 null（或已 ffill）
  - 无 HTTP 请求

---

## 5. FeatureMatrixValidator 实现

- [ ] 创建 `src/ml_training/feature_matrix_validator.py`，实现 `FeatureMatrixValidator` 类
  - 构造函数参数：`physical_ranges: Optional[Dict[str, Tuple[float, float]]] = None`（默认使用 PHYSICAL_RANGES）
  - 公开方法 `validate_feature_matrix(df: pl.DataFrame) -> HealthCheckReport`：
    - 调用 `_assert_no_constant_columns(df)`：计算每列方差，方差为零则抛出 `ValueError`
    - 调用 `_assert_no_all_zero_columns(df)`：检查 funding_rate 和 oi 列是否全为 0，全零则抛出 `ValueError`
    - 调用 `_compute_null_ratios(df)`：统计每列 null_count / total_rows
    - 调用 `_check_extreme_values(df)`：对照 physical_ranges 检查异常极值，记录 WARN 告警
    - 生成并返回 `HealthCheckReport`
    - 打印健康度报告到日志（logger.info）
  - 内部方法 `_assert_no_constant_columns(df: pl.DataFrame) -> None`：方差为零抛 ValueError
  - 内部方法 `_assert_no_all_zero_columns(df: pl.DataFrame) -> None`：全零列抛 ValueError
  - 内部方法 `_compute_null_ratios(df: pl.DataFrame) -> Dict[str, float]`：返回每列缺失率
  - 内部方法 `_check_extreme_values(df: pl.DataFrame) -> List[str]`：返回异常极值告警列表
  - 断言失败时禁止静默继续，必须抛出 ValueError

- [ ] 验收：构造常数列 DataFrame → 抛出 ValueError；构造全零 funding_rate DataFrame → 抛出 ValueError；构造正常 DataFrame → 返回 passed=True 的 HealthCheckReport

---

## 6. MultiCoreProcessor 集成 — Process 阶段增强

- [ ] 修改 `src/ml_training/multi_core_processor.py` 的 `MultiCoreProcessor.__init__()`
  - 新增参数 `iv_floor_enforcer: Optional[IVFloorEnforcer] = None`
  - 初始化 `self._iv_floor_enforcer = iv_floor_enforcer or IVFloorEnforcer()`
  - 新增 import：`from src.ml_training.iv_floor_enforcer import IVFloorEnforcer`

- [ ] 修改 `src/ml_training/multi_core_processor.py` 的 `MultiCoreProcessor.process_monthly_data()`
  - 在 `iv_results = self._batch_solve_iv(df)` 之后、`FeatureExtractor.extract_30d_atm_iv(iv_results)` 之前插入：
    ```python
    iv_results = self._iv_floor_enforcer.enforce(iv_results)
    ```
  - 不修改其他逻辑

- [ ] 验收：运行 `pytest tests/test_ml_training/test_rolling_etl.py::TestEndToEnd -x` 确认现有端到端测试仍通过

---

## 7. FeatureAppender 集成 — Append 阶段增强

- [ ] 修改 `src/ml_training/feature_appender.py` 的 `FeatureAppender.__init__()`
  - 新增参数 `static_macro_injector: Optional[StaticMacroInjector] = None`、`feature_matrix_validator: Optional[FeatureMatrixValidator] = None`
  - 初始化 `self._macro_injector = static_macro_injector or StaticMacroInjector()`、`self._validator = feature_matrix_validator or FeatureMatrixValidator()`
  - 保留 `self._macro_collector` 字段（向后兼容），但不再在 append_features 中使用
  - 新增 import：`from src.ml_training.static_macro_injector import StaticMacroInjector`、`from src.ml_training.feature_matrix_validator import FeatureMatrixValidator`

- [ ] 修改 `src/ml_training/feature_appender.py` 的 `FeatureAppender.append_features()`
  - 替换 `macro_results = await self._macro_collector.fetch_all(month)` + `align_option_macro_features(monthly_features, macro_results)` 为：
    ```python
    aligned = self._macro_injector.inject(monthly_features)
    ```
  - 在 parquet 写入前插入健康度质检：
    ```python
    health_report = self._validator.validate_feature_matrix(aligned)
    if not health_report.passed:
        raise ValueError(f"Health check failed: {health_report.failed_assertions}")
    ```
  - 保留原有 parquet append 写入逻辑不变
  - 方法签名从 `async` 变为同步（不再需要 await fetch_all），但保持 async 兼容

- [ ] 验收：运行 `pytest tests/test_ml_training/test_rolling_etl.py -x` 确认现有测试仍通过（需 mock 或提供 CSV）

---

## 8. RollingETLPipeline 集成 — 初始化增强

- [ ] 修改 `src/ml_training/rolling_etl.py` 的 `RollingETLPipeline.__init__()`
  - 新增初始化：`self._iv_floor_enforcer = IVFloorEnforcer(iv_floor_low=self._config.iv_floor_low, iv_floor_high=self._config.iv_floor_high)`
  - 新增初始化：`self._macro_injector = StaticMacroInjector(macro_dir=self._config.macro_data_dir, join_asof_tolerance=self._config.join_asof_tolerance)`
  - 新增初始化：`self._validator = FeatureMatrixValidator()`
  - 修改 `self._processor = MultiCoreProcessor(self._config)` 为 `MultiCoreProcessor(self._config, iv_floor_enforcer=self._iv_floor_enforcer)`
  - 修改 `self._appender = FeatureAppender(...)` 为 `FeatureAppender(config=self._config, static_macro_injector=self._macro_injector, feature_matrix_validator=self._validator, ...)`
  - 在 pipeline 启动前调用 `self._macro_injector.precheck()` 检查 CSV 文件
  - 新增 import：`from src.ml_training.iv_floor_enforcer import IVFloorEnforcer`、`from src.ml_training.static_macro_injector import StaticMacroInjector`、`from src.ml_training.feature_matrix_validator import FeatureMatrixValidator`

- [ ] 修改 `src/ml_training/rolling_etl.py` 的 `run_monthly_iteration()`
  - 在月份循环开始前调用 `self._macro_injector.precheck()`
  - Health Check 失败抛出 ValueError 后，现有 `try/except` 块会捕获，不执行 Destroy（保留原始文件），记录月份失败
  - 不修改 Fetch/Destroy 阶段逻辑，不修改主循环结构

- [ ] 验收：运行 `pytest tests/test_ml_training/test_rolling_etl.py::TestRollingETLPipeline -x` 确认管道初始化正确

---

## 9. PyTest 单元测试 — IVFloorEnforcer

- [ ] 在 `tests/test_ml_training/test_rolling_etl.py` 中新增 `TestIVFloorEnforcer` 测试类
  - `test_iv_below_floor_intercepted`：传入 IV=0.03，断言被拦截并填充为同行权价上一时刻有效 IV
  - `test_iv_above_ceiling_intercepted`：传入 IV=6.0，断言被拦截并填充
  - `test_iv_zero_intercepted`：传入 IV=0.00，断言被拦截，绝对不保留 0.00
  - `test_iv_nan_intercepted`：传入 IV=NaN，断言被拦截并填充
  - `test_iv_valid_preserved`：传入 IV=0.50，断言保留原值
  - `test_strike_level_ffill`：构造同一行权价多时刻数据，验证 ffill 仅同行权价内填充
  - `test_no_cross_strike_fill`：构造不同行权价数据，验证不跨行权价填充
  - `test_no_bfill_used`：验证仅使用 forward_fill，不使用 backward_fill
  - `test_no_history_keeps_nan`：构造某行权价从未有过有效 IV 的场景，断言保留 NaN 并记录 WARN
  - `test_interception_log_recorded`：验证拦截日志包含 strike、timestamp、original_iv、filled_iv、reason

---

## 10. PyTest 单元测试 — StaticMacroInjector

- [ ] 在 `tests/test_ml_training/test_rolling_etl.py` 中新增 `TestStaticMacroInjector` 测试类
  - `test_precheck_pass`：四个 CSV 文件均存在时，precheck() 不抛异常
  - `test_precheck_fail_missing_file`：缺少 VIX.csv 时，precheck() 抛出 FileNotFoundError
  - `test_inject_joins_macro_columns`：使用临时 CSV 文件 + 模拟 MonthlyFeatureMatrix，调用 inject() 后断言返回 DataFrame 包含 dgs10、spx、vix、funding_rate、oi 列
  - `test_inject_join_asof_alignment`：宏观 CSV 日期与期权特征日期不精确匹配时，断言 join_asof 使用最近日期对齐
  - `test_inject_ffill_fills_nulls`：join_asof 后宏观列存在 null 时，断言 ffill 填充
  - `test_inject_no_bfill`：断言不使用 backward_fill
  - `test_inject_no_network_requests`：断言 inject() 执行过程中无 HTTP/HTTPS 请求（mock 检查或代码审查）
  - `test_csv_format_validation`：CSV 缺少 date 列时，断言报错

---

## 11. PyTest 单元测试 — FeatureMatrixValidator

- [ ] 在 `tests/test_ml_training/test_rolling_etl.py` 中新增 `TestFeatureMatrixValidator` 测试类
  - `test_constant_column_raises_valueerror`：构造含常数列的 DataFrame，断言抛出 ValueError
  - `test_all_zero_funding_rate_raises_valueerror`：构造 funding_rate 全为 0 的 DataFrame，断言抛出 ValueError
  - `test_all_zero_oi_raises_valueerror`：构造 oi 全为 0 的 DataFrame，断言抛出 ValueError
  - `test_normal_matrix_passes`：构造所有列方差 > 0 且无全零列的 DataFrame，断言 passed=True
  - `test_null_ratio_computed`：断言 HealthCheckReport 中每列 null_ratio 正确
  - `test_min_max_computed`：断言 HealthCheckReport 中每列 min/max 正确
  - `test_extreme_value_warning`：30D_ATM_IV 列存在值 0.03 时，断言 extreme_value_warnings 非空
  - `test_no_silent_continue_on_failure`：断言失败时不静默继续，必须抛出 ValueError
  - `test_health_check_report_structure`：断言 HealthCheckReport 包含 total_rows、total_columns、column_stats、passed 字段

---

## 12. 红线验证测试

- [ ] 在 `tests/test_ml_training/test_rolling_etl.py` 中新增 `TestETLRemediationRedLines` 测试类
  - `test_no_bfill_in_new_modules`：扫描 `iv_floor_enforcer.py`、`static_macro_injector.py`、`feature_matrix_validator.py`，断言不包含 `bfill`、`backward_fill`、`backfill` 关键字
  - `test_no_network_requests_in_macro_injector`：扫描 `static_macro_injector.py`，断言不包含 `requests`、`aiohttp`、`pandas_datareader`、`yfinance` 关键字
  - `test_no_pandas_in_new_modules`：扫描三个新模块，断言不包含 `import pandas`、`pd.DataFrame` 关键字
  - `test_iv_zero_never_in_output`：构造含 IV=0.00 的数据，经 IVFloorEnforcer 处理后，断言输出中不存在 IV=0.00
  - `test_append_mode_preserved`：断言 FeatureAppender 写入模式仍为 append（非 overwrite）

---

## 13. 集成测试 — 端到端三关卡

- [ ] 在 `tests/test_ml_training/test_rolling_etl.py` 中新增 `TestETLRemediationIntegration` 测试类
  - `test_full_pipeline_with_dirty_iv`：模拟含脏 IV 数据的完整 ETL 流程（IV=0.00、IV=0.03、IV=6.0），验证输出特征矩阵无 IV=0.00、所有 IV ∈ [0.05, 5.0]
  - `test_full_pipeline_with_static_macro`：使用临时 CSV 文件模拟宏观数据，验证 join_asof 对齐后宏观列非空、非常数
  - `test_full_pipeline_health_check_blocks_bad_output`：构造常数列特征矩阵，验证 Health Check 抛出 ValueError 阻止写入
  - `test_health_check_failure_preserves_raw_files`：Health Check 失败后，验证原始文件未被 Destroy 清理
  - `test_pipeline_four_stages_unchanged`：验证 Fetch → Process → Append → Destroy 四阶段顺序不变，仅 Process 和 Append 内部逻辑增强
  - `test_end_to_end_clean_output`：构造含脏数据的完整 ETL 流程，验证最终 avv_features.parquet 中：零 IV=0.00、零常数列、零全零列

---

## 14. 性能验证与最终验收

- [ ] 性能基准测试：在 `tests/test_ml_training/test_rolling_etl.py` 中新增 `TestETLRemediationPerformance` 测试类
  - `test_iv_floor_enforcement_under_100ms`：构造约 30 行 × 10 列的特征矩阵，断言 IVFloorEnforcer.enforce() 执行时间 < 100ms
  - `test_static_macro_injection_under_500ms`：构造单月数据 + 临时 CSV，断言 StaticMacroInjector.inject() 执行时间 < 500ms
  - `test_health_check_under_200ms`：构造单月特征矩阵，断言 validate_feature_matrix() 执行时间 < 200ms

- [ ] 最终验收：运行 `pytest tests/test_ml_training/test_rolling_etl.py -v` 确认所有测试通过，核心逻辑测试覆盖率 ≥ 90%

- [ ] 代码审查检查项：
  - 所有 import 使用 `from src.xxx` 格式
  - 变量名 snake_case，类名 PascalCase，特征名大写下划线
  - 核心模块仅使用 polars/numpy，无 pandas 运行时依赖
  - 无 bfill 使用，无网络请求（StaticMacroInjector 中），无 overwrite 写入