# **1. 实现模型**

## **1.1 上下文视图**

ETL Remediation 组件作为 RollingETLPipeline 的数据清洗增强层，在现有四阶段管道（Fetch → Process → Append → Destroy）的 Process 和 Append 阶段内部插入三道数据质量关卡，封堵 IV 物理谬误、替换 API 限流导致的宏观数据退化、并在特征矩阵输出前强制执行健康度质检。

```plantuml
@startuml
skinparam backgroundColor #FEFEFE
skinparam componentStyle rectangle

rectangle "RollingETLPipeline\n(现有四阶段架构)" as pipeline {
    rectangle "Fetch\n(不变)" as fetch
    rectangle "Process\n(增强)" as process {
        rectangle "IVSolver\n反算引擎" as iv
        rectangle "<<新增>>\nIVFloorEnforcer\nIV物理护城河" as floor #LightBlue
        rectangle "FeatureExtractor\n特征提取" as fe
        rectangle "InterpolationTolerance\n插值容错" as interp
    }
    rectangle "Append\n(增强)" as append {
        rectangle "<<新增>>\nStaticMacroInjector\n静态宏观注入" as macro #LightGreen
        rectangle "<<新增>>\nFeatureMatrixValidator\n健康度质检" as validator #LightSalmon
        rectangle "Parquet Append\n写入(原有)" as writer
    }
    rectangle "Destroy\n(不变)" as destroy
}

database "data/historical/\nmacro/*.csv" as csv_store
database "avv_features\n.parquet" as feature_lake
rectangle "AVV 3.0\nML训练模块" as ml

fetch --> process : 单月原始CSV
iv --> floor : IV反算结果
floor --> fe : 清洁IV序列
fe --> interp : 日度特征
interp --> append : MonthlyFeatureMatrix
csv_store --> macro : DGS10/SPX/VIX/FundingRate_OI
macro --> validator : 含宏观特征矩阵
validator --> writer : 质检通过
writer --> feature_lake : append写入
feature_lake --> ml : 下游消费

destroy --> destroy : 沙盒清理

@enduml
```

**外部系统交互**：

| 外部系统 | 交互方式 | 数据流向 |
|---------|---------|---------|
| RollingETLPipeline | 内部集成（方法调用） | Process/Append 阶段增强 |
| data/historical/macro/ | pl.read_csv 本地读取 | 宏观CSV → StaticMacroInjector |
| avv_features.parquet | pl.write_parquet append | FeatureMatrixValidator → parquet |
| AVV 3.0 ML 模块 | 文件消费 | parquet → HMM/RL 训练 |

## **1.2 服务/组件总体架构**

ETL Remediation 引入三个核心类，各自承担独立职责，以最小侵入方式嵌入现有管道：

```plantuml
@startuml
skinparam backgroundColor #FEFEFE
skinparam componentStyle rectangle

package "ETL Remediation 组件" {
    rectangle "IVFloorEnforcer\nIV物理护城河" as floor {
        note right of floor
            职责：IV ∈ [0.05, 5.0] 约束
            插入点：IVSolver输出后、特征提取前
            核心操作：polars向量化 + strike-level ffill
        end note
    }

    rectangle "StaticMacroInjector\n静态宏观注入" as macro {
        note right of macro
            职责：本地CSV读取 + join_asof对齐
            插入点：替代MacroFeatureCollector
            核心操作：pl.read_csv + join_asof + ffill
        end note
    }

    rectangle "FeatureMatrixValidator\n健康度质检" as validator {
        note right of validator
            职责：常数列/全零列断言 + 统计报告
            插入点：parquet写入前
            核心操作：方差断言 + 极值检测
        end note
    }
}

rectangle "MultiCoreProcessor\n(现有)" as processor
rectangle "FeatureAppender\n(改造)" as appender

processor --> floor : IV反算结果(List[IVResult])
floor --> processor : 清洁IV结果(List[IVResult])
macro --> appender : 宏观特征列(pl.DataFrame)
validator --> appender : 质检报告(HealthCheckReport)

@enduml
```

**三道关卡职责分离**：

| 关卡 | 类名 | 插入位置 | 输入 | 输出 | 失败策略 |
|------|------|---------|------|------|---------|
| IV Floor Enforcement | `IVFloorEnforcer` | Process阶段，IVSolver之后 | `List[IVResult]` | `List[IVResult]` | ffill填充，无可用值则保留NaN |
| Static Macro Injection | `StaticMacroInjector` | Append阶段，替代MacroFeatureCollector | `MonthlyFeatureMatrix` + CSV文件 | `pl.DataFrame`（含宏观列） | CSV缺失则启动前报错终止 |
| Health Check | `FeatureMatrixValidator` | Append阶段，parquet写入前 | `pl.DataFrame` | `HealthCheckReport` | 断言失败抛ValueError阻止写入 |

## **1.3 实现设计文档**

### **1.3.1 IVFloorEnforcer — IV 物理护城河**

**设计思路**：

IVFloorEnforcer 在 `MultiCoreProcessor.process_monthly_data()` 中、`FeatureExtractor` 调用之前插入。核心挑战是实现**行权价维度前向填充**（strike-level ffill），即当某行权价某时刻的 IV 被拦截后，仅使用该行权价上一时刻的有效 IV 进行填充，禁止跨行权价填充。

**实现策略**：

1. 将 `List[IVResult]` 转换为 polars DataFrame，包含 `instrument_name`、`timestamp`、`strike`、`iv`、`delta`、`dte`、`option_type` 列
2. 使用 polars 向量化操作标记无效 IV（IV < 0.05 或 IV > 5.0 或 IV 为 NaN 或 IV == 0.0）
3. 按 `strike` 分组，在每组内按 `timestamp` 排序后执行 `forward_fill()`，实现行权价维度 ffill
4. 记录拦截日志（original_iv → filled_iv）
5. 将清洁后的 DataFrame 转回 `List[IVResult]` 返回

```plantuml
@startuml
start
:接收 List[IVResult] (IVSolver输出);
:转换为 polars DataFrame\n(instrument_name, timestamp, strike, iv, delta, dte, option_type);
:标记无效IV\n(iv < 0.05 | iv > 5.0 | iv == NaN | iv == 0.00);
:记录拦截日志\n(strike, timestamp, original_iv, filled_iv);
:将无效IV设为null;
:按strike分组, 按timestamp排序;
:组内执行 forward_fill();
:仍有null的IV保留NaN\n(记录WARN告警);
:转回 List[IVResult];
stop
@enduml
```

**关键 polars 操作伪代码**：

```python
# 标记无效IV
is_invalid = (
    (pl.col("iv") < IV_FLOOR_LOW)
    | (pl.col("iv") > IV_FLOOR_HIGH)
    | pl.col("iv").is_null()
    | (pl.col("iv") == 0.0)
)

# 替换无效IV为null，然后按strike分组ffill
df = df.with_columns(
    pl.when(is_invalid).then(None).otherwise(pl.col("iv")).alias("iv")
).sort(["strike", "timestamp"]).with_columns(
    pl.col("iv").forward_fill().over("strike")
)
```

**插入点**：`MultiCoreProcessor.process_monthly_data()` 中，`self._batch_solve_iv(df)` 返回 `iv_results` 之后，`FeatureExtractor.extract_30d_atm_iv(iv_results)` 之前。

### **1.3.2 StaticMacroInjector — 静态宏观数据注入**

**设计思路**：

StaticMacroInjector 完全替代 `MacroFeatureCollector` 和 `align_option_macro_features()` 函数，从本地 CSV 读取宏观数据，使用 polars `join_asof` 实现日线级宏观数据与高频期权特征的近似时间匹配对齐。

**实现策略**：

1. **启动预检**：在 ETL 管道启动前，检查 `data/historical/macro/` 下四个 CSV 文件是否存在，缺失则报错终止
2. **CSV 读取**：使用 `pl.read_csv` 读取四个文件，解析 `date` 列为 `pl.Date` 类型
3. **多表 join_asof**：以期权特征表的 `date` 列为左表，依次对 DGS10、SPX、VIX、FundingRate_OI 执行 `join_asof`，tolerance=1天
4. **ffill 填充**：join_asof 后对宏观列执行 `forward_fill()`
5. **返回**：含宏观特征列的完整 DataFrame

```plantuml
@startuml
start
:预检 data/historical/macro/ 四文件\n(缺失则报错终止);
:pl.read_csv 读取 DGS10/SPX/VIX/FundingRate_OI;
:解析date列为pl.Date;
:构建期权特征DataFrame\n(date, 30D_ATM_IV, 25_Delta_Skew);
:对DGS10执行join_asof\n(strategy="backward", tolerance=1d);
:对SPX执行join_asof;
:对VIX执行join_asof;
:对FundingRate_OI执行join_asof;
:对宏观列执行forward_fill();
:返回含宏观列的完整DataFrame;
stop
@enduml
```

**关键 polars 操作伪代码**：

```python
# join_asof 近似时间匹配
aligned = option_df.join_asof(
    macro_df.sort("date"),
    on="date",
    strategy="backward",  # 等价于ffill：使用最近的过去值
    tolerance="1d",       # 容忍1天偏差
)

# ffill填充残余null
macro_cols = ["dgs10", "spx", "vix", "funding_rate", "oi"]
aligned = aligned.with_columns(
    [pl.col(c).forward_fill() for c in macro_cols]
)
```

**CSV 文件格式规范**：

| 文件名 | 必需列 | 列类型 | 值域 | 日期范围 |
|--------|-------|--------|------|---------|
| DGS10.csv | `date`, `dgs10` | Date, Float64 | dgs10 ∈ [0.0, 30.0] | 2019-06-01 ~ 2026-06-30 |
| SPX.csv | `date`, `spx` | Date, Float64 | spx > 0 | 2019-06-01 ~ 2026-06-30 |
| VIX.csv | `date`, `vix` | Date, Float64 | vix ∈ [0.0, 100.0] | 2019-06-01 ~ 2026-06-30 |
| FundingRate_OI.csv | `date`, `funding_rate`, `oi` | Date, Float64, Float64 | funding_rate ∈ [-1.0, 1.0], oi ≥ 0 | 2019-06-01 ~ 2026-06-30 |

**CSV 示例（DGS10.csv）**：
```csv
date,dgs10
2019-06-03,2.14
2019-06-04,2.12
2019-06-05,2.08
```

**CSV 示例（FundingRate_OI.csv）**：
```csv
date,funding_rate,oi
2019-06-03,0.0102,125000.5
2019-06-04,0.0098,128300.2
```

**插入点**：`FeatureAppender.append_features()` 中，替代原有 `self._macro_collector.fetch_all(month)` + `align_option_macro_features()` 逻辑。

### **1.3.3 FeatureMatrixValidator — 特征矩阵健康度质检**

**设计思路**：

FeatureMatrixValidator 在 parquet 写入前强制执行健康度质检，实现 `validate_feature_matrix(df)` 函数。该函数执行硬断言（常数列、全零列）和软告警（异常极值、高缺失率），硬断言失败则抛出 `ValueError` 阻止写入。

**实现策略**：

1. **常数列断言**：计算每列方差，方差为零则抛出 `ValueError`
2. **全零列断言**：检查 `funding_rate` 和 `oi` 列是否全为 0，全零则抛出 `ValueError`
3. **缺失值统计**：计算每列 `null_count / total_rows`
4. **极值统计**：计算每列 min/max，检查是否超出预定义物理范围
5. **生成报告**：输出结构化 `HealthCheckReport`

```plantuml
@startuml
start
:接收 pl.DataFrame;
:计算每列方差\n(pl.col.var());
if (任何列方差 == 0?) then (是)
    :抛出ValueError\n"常数列检测: {col_name}";
    :记录ERROR告警;
    stop
endif
if (funding_rate全为0?) then (是)
    :抛出ValueError\n"funding_rate全零";
    stop
endif
if (oi全为0?) then (是)
    :抛出ValueError\n"oi全零";
    stop
endif
:统计每列缺失率;
:统计每列min/max;
:检查异常极值\n(对照物理范围表);
:输出WARN告警(异常极值);
:生成HealthCheckReport;
stop
@enduml
```

**物理范围约束表**：

| 特征列 | 最小值 | 最大值 |
|--------|--------|--------|
| 30D_ATM_IV | 0.05 | 5.0 |
| 25_Delta_Skew | -5.0 | 5.0 |
| dgs10 | 0.0 | 30.0 |
| vix | 0.0 | 100.0 |
| spx | 0.0 | +∞ |
| funding_rate | -1.0 | 1.0 |
| oi | 0.0 | +∞ |

**关键 polars 操作伪代码**：

```python
# 常数列检测
variances = df.select([pl.col(c).var() for c in numeric_cols])
zero_var_cols = [c for c in numeric_cols if variances[c][0] == 0.0 or variances[c][0] is None]

# 全零列检测
funding_all_zero = (df["funding_rate"] == 0).all()
oi_all_zero = (df["oi"] == 0).all()

# 缺失率统计
null_ratios = {
    c: df[c].null_count() / df.height for c in df.columns
}
```

**插入点**：`FeatureAppender.append_features()` 中，parquet 写入操作之前。

### **1.3.4 集成方案 — 最小侵入式嵌入 RollingETLPipeline**

**设计原则**：保持 Fetch → Process → Append → Destroy 四阶段架构不变，仅在各阶段内部插入清洗逻辑。

**修改点清单**：

| 修改文件 | 修改类型 | 修改内容 |
|---------|---------|---------|
| `multi_core_processor.py` | 内部增强 | `process_monthly_data()` 中插入 `IVFloorEnforcer.enforce()` 调用 |
| `feature_appender.py` | 内部替换 | `append_features()` 中用 `StaticMacroInjector.inject()` 替代 `MacroFeatureCollector.fetch_all()` |
| `feature_appender.py` | 内部增强 | `append_features()` 中在 parquet 写入前插入 `validate_feature_matrix()` 调用 |
| `rolling_etl.py` | 构造函数增强 | 初始化 `IVFloorEnforcer`、`StaticMacroInjector`、`FeatureMatrixValidator` 实例 |
| `rolling_etl_models.py` | 新增数据模型 | 新增 `HealthCheckReport`、`IVFloorEnforcementLog` 数据类 |

**RollingETLPipeline 改造后的执行流**：

```plantuml
@startuml
start
:Stage 1: Fetch (不变);
if (Fetch成功?) then (否)
    :记录失败, continue下一月;
    stop
endif
:Stage 2: Process (增强);
    :IV反算 (原有);
    :**IVFloorEnforcer.enforce() (新增)**;
    :特征提取 (原有);
    :插值容错 (原有);
:Stage 3: Append (增强);
    :**StaticMacroInjector.inject() (新增, 替代原有)**;
    :**validate_feature_matrix() (新增)**;
    if (Health Check通过?) then (否)
        :抛出ValueError, 阻止写入;
        :保留原始文件, 不执行Destroy;
        stop
    endif
    :Parquet Append写入 (原有);
:Stage 4: Destroy (不变);
stop
@enduml
```

**关键：Health Check 失败后的处理**：

当 `validate_feature_matrix()` 抛出 `ValueError` 时，`RollingETLPipeline.run_monthly_iteration()` 的 `try/except` 块捕获异常，记录 `error_msg`，不执行 Destroy（保留原始文件供排查），记录月份失败。

---

# **2. 接口设计**

## **2.1 总体设计**

三个核心类均采用**纯函数式设计**，无状态副作用，输入→变换→输出，确保可测试性和可组合性。

```plantuml
@startuml
skinparam backgroundColor #FEFEFE

class IVFloorEnforcer {
    - iv_floor_low: float = 0.05
    - iv_floor_high: float = 5.0
    + enforce(iv_results: List[IVResult]) List[IVResult]
    - _to_dataframe(iv_results: List[IVResult]) pl.DataFrame
    - _from_dataframe(df: pl.DataFrame) List[IVResult]
    - _log_interception(original: float, filled: float, strike: float, ts: float)
}

class StaticMacroInjector {
    - macro_dir: str
    - required_files: Tuple[str, ...]
    + precheck() None
    + inject(monthly_features: MonthlyFeatureMatrix) pl.DataFrame
    - _load_csv(filename: str) pl.DataFrame
    - _join_asof_macro(option_df: pl.DataFrame, macro_df: pl.DataFrame, col_name: str) pl.DataFrame
}

class FeatureMatrixValidator {
    - physical_ranges: Dict[str, Tuple[float, float]]
    + validate_feature_matrix(df: pl.DataFrame) HealthCheckReport
    - _assert_no_constant_columns(df: pl.DataFrame) None
    - _assert_no_all_zero_columns(df: pl.DataFrame) None
    - _compute_null_ratios(df: pl.DataFrame) Dict[str, float]
    - _check_extreme_values(df: pl.DataFrame) List[ExtremeValueWarning]
}

IVFloorEnforcer --> IVResult : 输入/输出
StaticMacroInjector --> MonthlyFeatureMatrix : 输入
StaticMacroInjector --> pl.DataFrame : 输出
FeatureMatrixValidator --> pl.DataFrame : 输入
FeatureMatrixValidator --> HealthCheckReport : 输出

@enduml
```

## **2.2 接口清单**

### **2.2.1 IVFloorEnforcer.enforce()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `enforce(iv_results: List[IVResult]) -> List[IVResult]` |
| 功能 | 对 IV 反算结果执行物理护城河检查，无效 IV 使用行权价维度 ffill 填充 |
| 输入 | `iv_results`：IVSolver 产出的反算结果列表 |
| 输出 | 清洁后的 `List[IVResult]`，所有 IV ∈ [0.05, 5.0] 或为 NaN（仅限无历史有效值） |
| 副作用 | 记录拦截日志（structured logger） |
| 异常 | 无（无效值填充或保留 NaN，不抛异常） |
| 性能约束 | 单月份 ≤ 100ms |

**业务规则映射**：

| 规则 | 实现方式 |
|------|---------|
| IV ∈ [0.05, 5.0] | `pl.when((iv < 0.05) \| (iv > 5.0)).then(None).otherwise(iv)` |
| IV=0.00 封杀 | `pl.when(iv == 0.0).then(None).otherwise(iv)` |
| NaN 封杀 | `pl.when(iv.is_null()).then(None)` （polars 中 NaN 视为 null） |
| 行权价维度 ffill | `.forward_fill().over("strike")` |
| 禁止 bfill | 仅使用 `forward_fill()`，不使用 `backward_fill()` |
| 禁止跨行权价填充 | `.over("strike")` 限定分组范围 |
| 拦截日志 | `logger.warn("iv_intercepted", strike=..., timestamp=..., original_iv=..., filled_iv=...)` |

### **2.2.2 StaticMacroInjector.precheck()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `precheck() -> None` |
| 功能 | 检查 `data/historical/macro/` 下四个 CSV 文件是否存在，缺失则报错终止 |
| 输入 | 无（使用构造函数传入的 `macro_dir`） |
| 输出 | 无 |
| 异常 | `FileNotFoundError`：缺失文件时抛出，消息包含缺失文件路径 |

### **2.2.3 StaticMacroInjector.inject()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `inject(monthly_features: MonthlyFeatureMatrix) -> pl.DataFrame` |
| 功能 | 从本地 CSV 读取宏观数据，使用 join_asof 对齐到期权特征表 |
| 输入 | `monthly_features`：月度特征矩阵数据类 |
| 输出 | 含期权特征 + 宏观特征的完整 `pl.DataFrame` |
| 副作用 | 无网络请求，无 API 调用 |
| 异常 | `FileNotFoundError`：CSV 文件缺失（precheck 未提前调用时）；`ValueError`：CSV 格式异常 |
| 性能约束 | 单月份 ≤ 500ms |

**业务规则映射**：

| 规则 | 实现方式 |
|------|---------|
| 本地 CSV 强制读取 | `pl.read_csv(f"{self._macro_dir}/{filename}")` |
| join_asof 近似时间匹配 | `option_df.join_asof(macro_df, on="date", strategy="backward", tolerance="1d")` |
| ffill 填充 | `pl.col(c).forward_fill()` |
| 禁止 bfill | 不使用 `backward_fill()` |
| 禁止网络请求 | 无 `requests`/`aiohttp`/`pandas_datareader`/`yfinance` import |
| 多表顺序 join | 依次对 DGS10 → SPX → VIX → FundingRate_OI 执行 join_asof |

### **2.2.4 FeatureMatrixValidator.validate_feature_matrix()**

| 属性 | 值 |
|------|-----|
| 方法签名 | `validate_feature_matrix(df: pl.DataFrame) -> HealthCheckReport` |
| 功能 | 对特征矩阵执行健康度质检，硬断言失败抛 ValueError |
| 输入 | `df`：待输出的特征矩阵 DataFrame |
| 输出 | `HealthCheckReport`：包含每列统计摘要和断言结果 |
| 副作用 | 打印健康度报告到日志 |
| 异常 | `ValueError`：常数列或全零列检测失败时抛出 |
| 性能约束 | ≤ 200ms |

**业务规则映射**：

| 规则 | 实现方式 |
|------|---------|
| 常数列断言 | `df.select(pl.col(c).var())` 检查方差为零 |
| 全零列断言 | `(df["funding_rate"] == 0).all()` |
| 缺失率统计 | `df[c].null_count() / df.height` |
| 极值统计 | `df.select([pl.col(c).min(), pl.col(c).max()])` |
| 异常极值告警 | 对照 `physical_ranges` 字典检查 |
| 禁止静默继续 | 断言失败直接 `raise ValueError` |

---

# **4. 数据模型**

## **4.1 设计目标**

1. **类型安全**：所有数据模型使用 `@dataclass(frozen=True)` 定义，字段类型明确，禁止 `Any`
2. **与现有模型兼容**：`MonthlyFeatureMatrix`、`IVResult` 等现有模型保持不变，仅新增质检相关模型
3. **可序列化**：`HealthCheckReport` 支持结构化日志输出
4. **最小侵入**：不修改现有 `rolling_etl_models.py` 中的任何已有数据类

## **4.2 模型实现**

### **4.2.1 HealthCheckReport — 健康度质检报告**

```python
@dataclass(frozen=True)
class ColumnStats:
    """单列统计摘要"""
    column_name: str
    null_ratio: float          # 缺失值比例 [0.0, 1.0]
    min_value: Optional[float] # 最小值（全null列为None）
    max_value: Optional[float] # 最大值（全null列为None）
    variance: Optional[float]  # 方差（全null列为None）
    is_constant: bool          # 是否常数列
    is_all_zero: bool          # 是否全零列
    extreme_value_warnings: Tuple[str, ...] = ()  # 异常极值告警列表


@dataclass(frozen=True)
class HealthCheckReport:
    """特征矩阵健康度质检报告"""
    total_rows: int
    total_columns: int
    column_stats: Tuple[ColumnStats, ...]
    passed: bool                           # 所有硬断言是否通过
    failed_assertions: Tuple[str, ...] = ()  # 失败的断言描述列表
```

### **4.2.2 IVFloorEnforcementLog — IV 拦截日志**

```python
@dataclass(frozen=True)
class IVFloorEnforcementLog:
    """IV物理护城河拦截日志"""
    strike: float
    timestamp: float
    original_iv: Optional[float]  # 原始IV值（含NaN/0.00/超范围）
    filled_iv: Optional[float]    # 填充后IV值（NaN表示无可用填充）
    reason: str                   # 拦截原因: "below_floor" / "above_ceiling" / "is_zero" / "is_nan"
```

### **4.2.3 PhysicalRangeSpec — 物理范围规格**

```python
PHYSICAL_RANGES: Dict[str, Tuple[float, float]] = {
    "30D_ATM_IV": (0.05, 5.0),
    "25_Delta_Skew": (-5.0, 5.0),
    "dgs10": (0.0, 30.0),
    "vix": (0.0, 100.0),
    "spx": (0.0, float("inf")),
    "funding_rate": (-1.0, 1.0),
    "oi": (0.0, float("inf")),
}
```

### **4.2.4 StaticMacroCSVSpec — 静态宏观 CSV 文件规格**

```python
@dataclass(frozen=True)
class MacroCSVSpec:
    """静态宏观CSV文件规格"""
    filename: str
    value_columns: Tuple[str, ...]
    date_column: str = "date"


REQUIRED_MACRO_FILES: Tuple[MacroCSVSpec, ...] = (
    MacroCSVSpec(filename="DGS10.csv", value_columns=("dgs10",)),
    MacroCSVSpec(filename="SPX.csv", value_columns=("spx",)),
    MacroCSVSpec(filename="VIX.csv", value_columns=("vix",)),
    MacroCSVSpec(filename="FundingRate_OI.csv", value_columns=("funding_rate", "oi")),
)
```

### **4.2.5 RollingETLConfig 扩展**

在现有 `RollingETLConfig` 中新增以下字段（不修改已有字段）：

```python
@dataclass(frozen=True)
class RollingETLConfig:
    # ... 现有字段保持不变 ...
    
    # 新增字段
    macro_data_dir: str = "data/historical/macro"   # 静态宏观CSV目录
    iv_floor_low: float = 0.05                       # IV物理下限
    iv_floor_high: float = 5.0                       # IV物理上限
    join_asof_tolerance: str = "1d"                  # join_asof容差
    health_check_enabled: bool = True                # 健康度质检开关(仅用于测试)
```

### **4.2.6 现有模型不变性声明**

以下现有数据类**不做任何修改**：

| 数据类 | 文件 | 说明 |
|--------|------|------|
| `IVResult` | `data_models.py` | IV反算结果，字段不变 |
| `MonthlyFeatureMatrix` | `rolling_etl_models.py` | 月度特征矩阵，字段不变 |
| `AppendResult` | `rolling_etl_models.py` | 追加结果，字段不变 |
| `FetchStatus` | `rolling_etl_models.py` | 枚举，不变 |
| `DegradationEvent` | `rolling_etl_models.py` | 降级事件，不变 |
| `ETLMonthlyLog` | `rolling_etl_models.py` | 月度日志，不变 |