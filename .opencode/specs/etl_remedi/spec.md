# **1. 组件定位**

## **1.1 核心职责**

本组件负责对 RollingETLPipeline 的数据清洗管线进行根除性修复，封堵 IV 物理谬误、替换 API 限流导致的宏观数据退化、并在特征矩阵输出前强制执行健康度质检，彻底消除 GIGO 问题。

## **1.2 核心输入**

1. **RollingETLPipeline 现有管线输出**：`avv_features.parquet` 中可能包含 IV=0.00、NaN、常数列等脏数据的特征矩阵。
2. **本地静态宏观 CSV 文件**：存放于 `data/historical/macro/` 目录下的 DGS10.csv、SPX.csv、VIX.csv、FundingRate_OI.csv，包含 7 年跨度的日线级历史数据。
3. **IV 反算中间结果**：由 `IVSolver` 和 `FeatureExtractor` 产出的原始 IV 序列，在进入特征矩阵前需经过物理护城河拦截。

## **1.3 核心输出**

1. **清洁特征矩阵**：经过 IV Floor Enforcement、Static Macro Injection、Health Check 三道关卡后的 `avv_features.parquet`，保证零物理谬误、零常数列、零全零列。
2. **健康度质检报告**：每次 ETL 输出时打印的特征矩阵统计摘要，包含每列的缺失率、最大值、最小值、方差。
3. **拦截日志**：被物理护城河拦截的 IV 数据点记录、被健康度质检拦截的异常极值记录。

## **1.4 职责边界**

1. **不负责**：IV 反算算法本身的正确性（Newton-Raphson / 二分法），本组件仅在反算结果之上添加物理约束。
2. **不负责**：宏观 CSV 数据的采集与更新，本组件仅消费已存在的本地 CSV 文件。
3. **不负责**：HMM / RL 模型训练逻辑，本组件仅保证输入特征矩阵的数据质量。
4. **不负责**：RollingETLPipeline 的 Fetch / Process / Destroy 阶段逻辑，本组件仅修改 Process 和 Append 阶段中的数据清洗逻辑。
5. **不负责**：Deribit 原始数据的下载与拉取。

# **2. 领域术语**

**IV Floor Enforcement（IV 物理护城河）**
: 在 IV 反算结果流入特征矩阵之前，强制执行 IV ∈ [0.05, 5.0] 的物理合理范围约束；超出范围的值视为无效报价，必须使用该行权价上一时刻的有效 IV 进行前向填充。

**Static Macro Injection（静态宏观数据注入）**
: 放弃通过 pandas_datareader / yfinance 等实时 API 拉取宏观数据，改为从本地预设目录 `data/historical/macro/` 读取预置的日线级 CSV 文件，通过 polars `join_asof` 近似时间匹配拼接到高频期权特征表上。

**Health Check Node（特征矩阵健康度质检节点）**
: 在特征矩阵输出给 HMM 和 RL 之前插入的强制验证器函数 `validate_feature_matrix(df)`，断言任何列方差不为零、Funding Rate 和 OI 不全为零、统计并拦截异常极值。

**GIGO（Garbage In, Garbage Out）**
: 当前系统因数据清洗缺失导致脏数据流入特征矩阵，使 HMM 训练出 bull_trend 状态 IV=0.00 等荒谬结果的现象。

**常数列退化（Constant Column Degradation）**
: 宏观数据因 API 限流全部返回同一值（如 VIX=0.00、DGS10=0.00），导致特征矩阵中该列方差为零，无法提供有效信号。

**前向填充（ffill）**
: 使用最近的过去有效值填充缺失值的方法，确保不引入未来信息。在 IV Floor Enforcement 中，当 IV 被拦截后使用该行权价上一时刻的有效 IV 进行 ffill。

**join_asof（近似时间匹配）**
: polars 提供的时序数据连接操作，将两个不同频率的时间序列按最近时间戳对齐，无需精确匹配，适用于日线级宏观数据与高频期权特征的对齐。

**行权价维度前向填充（Strike-Level ffill）**
: 在 IV Floor Enforcement 中，当某行权价某时刻的 IV 被拦截后，使用该行权价上一时刻的有效 IV 进行填充，而非跨行权价填充。

# **3. 角色与边界**

## **3.1 核心角色**

1. **量化研究员**：审查特征矩阵健康度报告、确认拦截阈值合理性、决定是否调整 IV Floor 范围。
2. **数据工程师**：维护 `data/historical/macro/` 目录下的静态 CSV 文件、排查数据质量问题。

## **3.2 外部系统**

1. **RollingETLPipeline**：上游 ETL 管道，产出 IV 反算中间结果和期权特征，本组件在其 Process 和 Append 阶段之间插入清洗逻辑。
2. **data/historical/macro/ 目录**：本地静态宏观 CSV 文件存储，包含 DGS10.csv、SPX.csv、VIX.csv、FundingRate_OI.csv。
3. **AVV 3.0 ML 训练模块**：下游消费本组件输出的清洁特征矩阵，要求零物理谬误、零常数列。

## **3.3 交互上下文**

```plantuml
@startuml
skinparam backgroundColor #FEFEFE
skinparam componentStyle rectangle

rectangle "ETL Remediation\n数据清洗管线" as remediation

actor "量化研究员" as researcher
actor "数据工程师" as engineer

rectangle "RollingETLPipeline\n(上游ETL)" as etl
database "data/historical/\nmacro/" as macro_csv
database "avv_features\n.parquet" as feature_lake
rectangle "AVV 3.0\nML训练模块" as ml

researcher --> remediation : 审查健康度报告/调整阈值
engineer --> macro_csv : 维护静态CSV文件

etl --> remediation : IV反算中间结果/期权特征
macro_csv --> remediation : DGS10/SPX/VIX/FundingRate_OI CSV

remediation --> feature_lake : 写入清洁特征矩阵
feature_lake --> ml : 下游消费

@enduml
```

# **4. DFX约束**

## **4.1 性能**

1. **IV Floor Enforcement 性能**：IV 物理护城河检查必须以向量化方式在 polars DataFrame 上执行，单月份特征矩阵（约 30 行 × 10 列）的处理时间不得超过 100ms。
   - 验收条件：[单月份特征矩阵执行 IV Floor Enforcement] → [处理时间不超过 100ms]

2. **Static Macro Injection 性能**：从本地 CSV 读取并 join_asof 对齐宏观数据的操作，单月份处理时间不得超过 500ms。
   - 验收条件：[单月份执行 Static Macro Injection] → [处理时间不超过 500ms]

3. **Health Check 性能**：`validate_feature_matrix(df)` 函数执行时间不得超过 200ms，不得成为 ETL 管道的性能瓶颈。
   - 验收条件：[执行特征矩阵健康度质检] → [处理时间不超过 200ms]

## **4.2 可靠性**

1. **零物理谬误保证**：经过三道关卡后的特征矩阵中，IV 列（30D_ATM_IV）绝对不允许出现 < 0.05 或 > 5.0 的值，绝对不允许出现 0.00 或 NaN。
   - 验收条件：[特征矩阵输出后检查 IV 列] → [所有 IV 值 ∈ [0.05, 5.0]，无 0.00 和 NaN]

2. **零常数列保证**：特征矩阵中任何列的方差不得为零，彻底封杀常数列退化。
   - 验收条件：[特征矩阵输出后检查所有列方差] → [所有列方差 > 0]

3. **零全零列保证**：Funding Rate 和 OI 列不得全为 0。
   - 验收条件：[特征矩阵输出后检查 Funding Rate 和 OI 列] → [两列均不全为 0]

4. **7 年跨度完整性**：静态宏观 CSV 必须覆盖 2019-06 至 2026-06 的完整时间跨度，缺失日期通过 ffill 填充。
   - 验收条件：[加载静态宏观 CSV 并检查日期范围] → [覆盖 2019-06-01 至 2026-06-30，缺失日期已 ffill]

## **4.3 安全性**

1. **未来数据泄露红线**：所有填充操作必须使用前向填充（ffill），严禁使用后向填充（bfill），此约束与 RollingETLPipeline 保持一致。
   - 验收条件：[任何数据填充操作] → [仅使用 ffill，绝对未使用 bfill]

2. **禁止 overwrite**：特征矩阵写入必须使用 append 模式，严禁覆盖已有数据，此约束与 RollingETLPipeline 保持一致。
   - 验收条件：[特征矩阵写入操作] → [写入模式为 append，已有数据未被覆盖]

3. **禁止全量下载**：严禁在宏观数据注入环节发起任何网络请求，必须 100% 从本地 CSV 读取。
   - 验收条件：[Static Macro Injection 执行时] → [无任何 HTTP/HTTPS 网络请求，仅读取本地文件]

## **4.4 可维护性**

1. **健康度质检报告**：每次 ETL 输出时必须打印特征矩阵统计摘要，包含每列的缺失率、最大值、最小值、方差。
   - 验收条件：[ETL 管道完成单月份处理] → [输出包含所有列统计摘要的健康度报告]

2. **拦截日志**：被 IV Floor Enforcement 拦截的数据点必须记录到结构化日志，包含行权价、时间戳、原始 IV 值、填充后 IV 值。
   - 验收条件：[IV 值被物理护城河拦截] → [日志记录包含 instrument/strike/ts/original_iv/filled_iv]

3. **静态 CSV 文件缺失告警**：当 `data/historical/macro/` 下缺少必要的 CSV 文件时，系统必须在 ETL 启动前即报错终止，而非在运行时静默降级。
   - 验收条件：[启动 ETL 时缺少 DGS10.csv/SPX.csv/VIX.csv/FundingRate_OI.csv 中任一文件] → [系统报错终止并提示缺失文件名]

## **4.5 兼容性**

1. **Python 版本**：系统必须兼容 Python 3.11 及以上版本。
   - 验收条件：[在 Python 3.11 环境下运行] → [所有模块正常工作，无版本兼容性错误]

2. **polars 版本**：必须使用 polars（非 pandas），所有数据操作使用 polars DataFrame / LazyFrame API。
   - 验收条件：[代码审查] → [核心模块仅使用 polars API，无 pandas DataFrame 操作]

3. **AVV 3.0 ML 模块对接兼容**：本组件输出的特征矩阵格式必须与 AVV 3.0 ML 训练模块的输入格式兼容，列名和数据类型保持一致。
   - 验收条件：[本组件输出特征矩阵] → [AVV 3.0 ML 训练模块可直接加载使用，无需格式转换]

4. **RollingETLPipeline 向后兼容**：本组件的修改必须以最小侵入方式集成到现有 RollingETLPipeline 中，不破坏已有的 Fetch / Process / Append / Destroy 四阶段架构。
   - 验收条件：[集成后 RollingETLPipeline 执行] → [四阶段架构不变，仅 Process 和 Append 阶段内部逻辑增强]

## **4.6 技术约束**

1. **核心依赖锁定**：必须使用 polars（LazyFrame API）、numpy 作为核心依赖，禁止引入 pandas 作为运行时依赖。
   - 验收条件：[代码审查] → [核心模块仅使用 polars/numpy，无 pandas 运行时依赖]

2. **import 路径规范**：所有内部模块引用使用 `from src.xxx` 格式。
   - 验收条件：[代码审查] → [import 语句均使用 from src.xxx 格式]

3. **命名规范**：变量名使用 snake_case，类名使用 PascalCase，特征名使用大写下划线（如 30D_ATM_IV、25_Delta_Skew）。
   - 验收条件：[代码审查] → [命名规范完全一致]

4. **TDD 纪律**：所有核心逻辑（IV Floor Enforcement、Static Macro Injection、Health Check）必须在实现前编写测试用例，测试覆盖率不低于 90%。
   - 验收条件：[代码提交] → [核心逻辑测试覆盖率 ≥ 90%，所有测试通过]

# **5. 核心能力**

## **5.1 IV Floor Enforcement（IV 物理护城河）**

### **5.1.1 业务规则**

1. **IV 物理范围约束规则**：When IV 反算结果产出后流入特征矩阵前，the ETL Remediation 系统 shall 强制检查 IV 值是否满足 IV ≥ 0.05 且 IV ≤ 5.0；If IV < 0.05 或 IV > 5.0 或 IV 为 NaN 或 IV 为 0.00，the 系统 shall 将该 IV 值视为无效报价。
   - 验收条件：[IV 反算产出 IV=0.03] → [系统识别为无效报价，触发填充逻辑]
   - 验收条件：[IV 反算产出 IV=6.0] → [系统识别为无效报价，触发填充逻辑]
   - 验收条件：[IV 反算产出 IV=NaN] → [系统识别为无效报价，触发填充逻辑]
   - 验收条件：[IV 反算产出 IV=0.00] → [系统识别为无效报价，触发填充逻辑]
   - 验收条件：[IV 反算产出 IV=0.50] → [系统识别为有效报价，保留原值]

2. **行权价维度前向填充规则**：When 某行权价某时刻的 IV 被识别为无效报价，the 系统 shall 使用该行权价上一时刻的有效 IV 进行前向填充（ffill），禁止跨行权价填充。
   - 验收条件：[行权价 K=50000 在 2024-01-15 的 IV 被拦截，且 K=50000 在 2024-01-14 的有效 IV=0.65] → [填充为 0.65]
   - 验收条件：[行权价 K=50000 在 2024-01-15 的 IV 被拦截，且 K=50000 无任何历史有效 IV] → [保留 NaN 并记录 WARN 告警]

3. **0.00 IV 绝对封杀规则**：The 系统 shall 绝对禁止 IV=0.00 流入特征矩阵，此为最高优先级红线，任何情况下不得绕过。
   - 验收条件：[特征矩阵输出后检查 30D_ATM_IV 列] → [不存在任何 IV=0.00 的值]

4. **NaN IV 绝对封杀规则**：The 系统 shall 绝对禁止未经处理的 NaN IV 流入特征矩阵；If 行权价维度前向填充后仍为 NaN，the 系统 shall 记录 WARN 告警并在特征矩阵中保留 NaN（由下游 Health Check 节点拦截）。
   - 验收条件：[特征矩阵输出后检查 30D_ATM_IV 列] → [不存在未经 IV Floor Enforcement 处理的 NaN]

5. **拦截日志规则**：When IV 值被物理护城河拦截，the 系统 shall 记录结构化日志，包含行权价（strike）、时间戳（timestamp）、原始 IV 值（original_iv）、填充后 IV 值（filled_iv）。
   - 验收条件：[IV=0.03 被拦截并填充为 0.65] → [日志记录 strike=50000, timestamp=..., original_iv=0.03, filled_iv=0.65]

6. **禁止项**：系统禁止使用 bfill 进行 IV 填充，禁止跨行权价填充，禁止将 0.00 作为有效 IV 保留。
   - 验收条件：[IV 填充操作执行时] → [仅使用 ffill，仅同行权价，0.00 绝对不保留]

### **5.1.2 交互流程**

```plantuml
@startuml
participant "IVSolver\n反算引擎" as iv
participant "IV Floor\nEnforcement" as floor
participant "行权价维度\nffill" as ffill
participant "特征矩阵" as matrix

iv -> floor : IV反算结果序列
floor -> floor : 检查 IV ∈ [0.05, 5.0]

alt IV 有效
    floor --> matrix : 保留原值
else IV 无效(< 0.05 / > 5.0 / NaN / 0.00)
    floor -> ffill : 查找同行权价上一时刻有效IV
    alt 有历史有效IV
        ffill --> floor : 返回填充值
        floor --> matrix : 写入填充值
    else 无历史有效IV
        ffill --> floor : 无可用填充值
        floor --> matrix : 保留NaN(由Health Check拦截)
    end
end

@enduml
```

### **5.1.3 异常场景**

1. **行权价维度无任何历史有效 IV**
   - 触发条件：某行权价从 ETL 开始至今从未产出过有效 IV（如新上市行权价）
   - 系统行为：保留 NaN，记录 WARN 告警，由下游 Health Check 节点决定是否拦截
   - 用户感知：系统日志记录 WARN 告警，标注行权价与缺失日期

2. **连续多时刻 IV 均被拦截**
   - 触发条件：某行权价连续多个时刻的 IV 均被物理护城河拦截
   - 系统行为：使用该行权价最近一个有效 IV 进行 ffill，若从未有过有效 IV 则保留 NaN
   - 用户感知：系统日志记录 WARN 告警，标注连续拦截的时长

3. **IV Floor Enforcement 处理后仍有 NaN**
   - 触发条件：部分行权价因从未产出有效 IV 导致填充后仍为 NaN
   - 系统行为：NaN 保留在特征矩阵中，由 Health Check 节点统计缺失率并决定是否拦截
   - 用户感知：健康度质检报告中显示该列缺失率

## **5.2 Static Macro Injection（静态宏观数据注入）**

### **5.2.1 业务规则**

1. **本地 CSV 强制读取规则**：The 系统 shall 强制从本地预设目录 `data/historical/macro/` 下读取 DGS10.csv、SPX.csv、VIX.csv 和 FundingRate_OI.csv 四个静态宏观 CSV 文件，禁止发起任何网络请求。
   - 验收条件：[Static Macro Injection 执行时] → [仅读取本地 CSV 文件，无 HTTP/HTTPS 请求]

2. **CSV 文件预检规则**：When ETL 管道启动时，the 系统 shall 检查 `data/historical/macro/` 目录下是否存在 DGS10.csv、SPX.csv、VIX.csv、FundingRate_OI.csv 四个文件；If 任一文件缺失，the 系统 shall 报错终止并提示缺失文件名。
   - 验收条件：[启动 ETL 时缺少 VIX.csv] → [系统报错终止，提示 "Missing required macro file: data/historical/macro/VIX.csv"]
   - 验收条件：[启动 ETL 时四个文件均存在] → [系统正常启动，无报错]

3. **polars 读取规则**：The 系统 shall 使用 polars 的 `pl.read_csv` 或 `pl.scan_csv` 读取静态宏观 CSV 文件，禁止使用 pandas。
   - 验收条件：[读取静态宏观 CSV 时] → [使用 polars API，无 pandas 调用]

4. **join_asof 近似时间匹配规则**：The 系统 shall 使用 polars 的 `join_asof` 操作将日线级宏观 CSV 数据与高频期权特征表按时间戳对齐，tolerance 设置不超过 1 天（86400 秒）。
   - 验收条件：[宏观 CSV 日期为 2024-01-15，期权特征日期为 2024-01-15 08:00:00] → [成功对齐，宏观值拼接到对应行]
   - 验收条件：[宏观 CSV 日期为 2024-01-15，期权特征日期为 2024-01-16 08:00:00 且无 2024-01-16 宏观数据] → [使用 2024-01-15 的宏观值（ffill 效果）]

5. **多表 join_asof 顺序规则**：The 系统 shall 依次对 DGS10、SPX、VIX、FundingRate_OI 四个宏观表执行 `join_asof`，每次 join 后检查结果完整性。
   - 验收条件：[四表 join_asof 执行后] → [特征矩阵包含 dgs10、spx、vix、funding_rate、oi 五个宏观列]

6. **前向填充规则**：join_asof 操作后，宏观列中可能存在因日期不匹配导致的缺失值，the 系统 shall 对宏观列执行 ffill 填充。
   - 验收条件：[join_asof 后某行 dgs10 列为 null] → [使用该列最近的前向有效值填充]

7. **禁止 bfill 规则**：The 系统 shall 严禁在宏观数据对齐和填充过程中使用 bfill。
   - 验收条件：[宏观数据填充操作执行时] → [仅使用 ffill，绝对未使用 bfill]

8. **CSV 格式约束规则**：静态宏观 CSV 文件必须包含 `date` 列（YYYY-MM-DD 格式）和对应的数值列；DGS10.csv 包含 `dgs10` 列，SPX.csv 包含 `spx` 列，VIX.csv 包含 `vix` 列，FundingRate_OI.csv 包含 `funding_rate` 和 `oi` 列。
   - 验收条件：[读取 DGS10.csv] → [包含 date 和 dgs10 两列]
   - 验收条件：[读取 FundingRate_OI.csv] → [包含 date、funding_rate、oi 三列]

9. **禁止项**：系统禁止在 Static Macro Injection 环节发起任何网络请求（包括但不限于 pandas_datareader、yfinance、aiohttp），禁止使用 pandas DataFrame，禁止使用 bfill。
   - 验收条件：[Static Macro Injection 执行时] → [零网络请求、零 pandas 调用、零 bfill 使用]

### **5.2.2 交互流程**

```plantuml
@startuml
participant "ETL Remediation\n主流程" as etl
database "data/historical/\nmacro/DGS10.csv" as dgs10
database "data/historical/\nmacro/SPX.csv" as spx
database "data/historical/\nmacro/VIX.csv" as vix
database "data/historical/\nmacro/FundingRate_OI.csv" as fr_oi
participant "polars\njoin_asof" as join
participant "特征矩阵" as matrix

etl -> dgs10 : pl.read_csv
etl -> spx : pl.read_csv
etl -> vix : pl.read_csv
etl -> fr_oi : pl.read_csv

dgs10 --> join : DGS10日线数据
spx --> join : SPX日线数据
vix --> join : VIX日线数据
fr_oi --> join : FundingRate/OI日线数据

join -> join : join_asof 近似时间匹配
join -> join : ffill 填充缺失值
join --> matrix : 拼接宏观特征列

@enduml
```

### **5.2.3 异常场景**

1. **静态宏观 CSV 文件缺失**
   - 触发条件：`data/historical/macro/` 目录下缺少 DGS10.csv、SPX.csv、VIX.csv 或 FundingRate_OI.csv 中的任一文件
   - 系统行为：ETL 启动前即报错终止，提示缺失文件名，不进入运行时降级
   - 用户感知：系统输出 ERROR 信息，标注缺失文件路径

2. **静态宏观 CSV 格式异常**
   - 触发条件：CSV 文件缺少 `date` 列或对应的数值列
   - 系统行为：解析失败时记录 ERROR 告警并终止，不静默跳过
   - 用户感知：系统输出 ERROR 信息，标注文件名与缺失列名

3. **宏观 CSV 日期范围不足**
   - 触发条件：某宏观 CSV 文件的日期范围未覆盖 ETL 所需的完整时间跨度（2019-06 至 2026-06）
   - 系统行为：记录 WARN 告警，缺失日期范围使用 ffill 填充（使用最近的前向有效值）
   - 用户感知：系统日志记录 WARN 告警，标注缺失日期范围

4. **join_asof 后宏观列全为 null**
   - 触发条件：宏观 CSV 的日期范围与期权特征表的日期范围完全不重叠
   - 系统行为：记录 ERROR 告警，宏观列保留 null，由 Health Check 节点拦截
   - 用户感知：系统日志记录 ERROR 告警，健康度质检报告显示宏观列缺失率 100%

## **5.3 Health Check Node（特征矩阵健康度质检）**

### **5.3.1 业务规则**

1. **强制执行规则**：The 系统 shall 在特征矩阵输出给 HMM 和 RL 之前，强制调用 `validate_feature_matrix(df)` 函数进行健康度质检，此步骤不可跳过、不可绕过。
   - 验收条件：[特征矩阵准备输出] → [系统必须先执行 validate_feature_matrix，无跳过路径]

2. **常数列断言规则**：When `validate_feature_matrix(df)` 执行时，the 系统 shall 断言任何数值列的方差不为零；If 任何列方差为零，the 系统 shall 抛出 `ValueError` 并记录 ERROR 告警，阻止该特征矩阵流入下游。
   - 验收条件：[特征矩阵中 dgs10 列方差为 0] → [抛出 ValueError，阻止输出，记录 ERROR 告警]
   - 验收条件：[特征矩阵中所有列方差均 > 0] → [断言通过，允许输出]

3. **Funding Rate 和 OI 全零断言规则**：When `validate_feature_matrix(df)` 执行时，the 系统 shall 断言 Funding Rate 列和 OI 列不全为零；If 任一列全为零，the 系统 shall 抛出 `ValueError` 并记录 ERROR 告警。
   - 验收条件：[Funding Rate 列全为 0] → [抛出 ValueError，阻止输出，记录 ERROR 告警]
   - 验收条件：[OI 列全为 0] → [抛出 ValueError，阻止输出，记录 ERROR 告警]
   - 验收条件：[Funding Rate 和 OI 列均不全为 0] → [断言通过，允许输出]

4. **缺失值统计规则**：When `validate_feature_matrix(df)` 执行时，the 系统 shall 统计并打印每列特征的缺失值比例（null_count / total_rows）。
   - 验收条件：[执行健康度质检] → [输出每列缺失值比例，格式为 "column_name: null_ratio=X.XX"]

5. **极值统计规则**：When `validate_feature_matrix(df)` 执行时，the 系统 shall 统计并打印每列特征的最大值和最小值。
   - 验收条件：[执行健康度质检] → [输出每列最大值和最小值，格式为 "column_name: min=X.XX, max=X.XX"]

6. **异常极值拦截规则**：If 任何特征的值超出预定义的物理合理范围，the 系统 shall 记录 WARN 告警并标注异常值；预定义范围如下：
   - 30D_ATM_IV: [0.05, 5.0]
   - 25_Delta_Skew: [-5.0, 5.0]
   - dgs10: [0.0, 30.0]
   - vix: [0.0, 100.0]
   - spx: [0.0, +∞]
   - funding_rate: [-1.0, 1.0]
   - oi: [0.0, +∞]
   - 验收条件：[30D_ATM_IV 列存在值 0.03] → [记录 WARN 告警，标注异常值]
   - 验收条件：[vix 列存在值 150.0] → [记录 WARN 告警，标注异常值]
   - 验收条件：[所有列值均在物理合理范围内] → [无 WARN 告警]

7. **健康度报告输出规则**：When `validate_feature_matrix(df)` 执行完成，the 系统 shall 输出结构化的健康度报告，包含：每列名称、缺失值比例、最小值、最大值、方差、是否通过断言。
   - 验收条件：[健康度质检完成] → [输出包含所有列统计摘要的结构化报告]

8. **禁止项**：系统禁止在 Health Check 失败时静默继续输出特征矩阵，禁止跳过 Health Check 直接输出，禁止将 Health Check 降级为仅打印日志而不拦截。
   - 验收条件：[Health Check 断言失败] → [系统阻止特征矩阵输出，不静默继续]

### **5.3.2 交互流程**

```plantuml
@startuml
participant "特征矩阵\n(待输出)" as matrix
participant "validate_feature\n_matrix()" as validator
participant "健康度报告" as report
participant "下游ML模块" as ml

matrix -> validator : 传入特征矩阵DataFrame

validator -> validator : 断言：所有列方差 > 0
validator -> validator : 断言：funding_rate不全为0
validator -> validator : 断言：oi不全为0
validator -> validator : 统计：每列缺失率/最大值/最小值
validator -> validator : 检查：异常极值

alt 所有断言通过
    validator -> report : 输出健康度报告
    validator -> ml : 允许特征矩阵输出
else 断言失败
    validator -> report : 输出健康度报告(含失败项)
    validator -> validator : 抛出ValueError
end

@enduml
```

### **5.3.3 异常场景**

1. **常数列断言失败**
   - 触发条件：特征矩阵中某列方差为零（如 dgs10 全为同一值）
   - 系统行为：抛出 ValueError，记录 ERROR 告警，阻止特征矩阵输出
   - 用户感知：系统输出 ERROR 信息，标注常数列名称与固定值

2. **Funding Rate 或 OI 全零断言失败**
   - 触发条件：Funding Rate 列或 OI 列所有值均为 0
   - 系统行为：抛出 ValueError，记录 ERROR 告警，阻止特征矩阵输出
   - 用户感知：系统输出 ERROR 信息，标注全零列名称

3. **异常极值检测**
   - 触发条件：某列特征值超出预定义的物理合理范围
   - 系统行为：记录 WARN 告警，标注列名、异常值、物理范围，但不阻止输出（仅告警）
   - 用户感知：系统日志记录 WARN 告警，健康度报告中标注异常值

4. **缺失率过高**
   - 触发条件：某列特征的缺失值比例超过 50%
   - 系统行为：记录 WARN 告警，标注列名与缺失率，但不阻止输出（仅告警）
   - 用户感知：系统日志记录 WARN 告警，健康度报告中标注高缺失率

## **5.4 集成规则（与 RollingETLPipeline 的对接）**

### **5.4.1 业务规则**

1. **Process 阶段增强规则**：When MultiCoreProcessor 完成 IV 反算后，the 系统 shall 在特征提取（30D_ATM_IV / 25_Delta_Skew）之前插入 IV Floor Enforcement 逻辑。
   - 验收条件：[IV 反算完成] → [先执行 IV Floor Enforcement，再执行特征提取]

2. **Append 阶段增强规则**：When FeatureAppender 准备拼接宏观特征时，the 系统 shall 使用 Static Macro Injection 替代原有的 MacroFeatureCollector（pandas_datareader / yfinance）逻辑。
   - 验收条件：[特征追加阶段执行时] → [宏观特征来自本地 CSV，非 API 拉取]

3. **输出前强制质检规则**：When 特征矩阵准备写入 `avv_features.parquet` 前，the 系统 shall 强制调用 `validate_feature_matrix(df)` 进行健康度质检；If 质检失败，the 系统 shall 阻止写入并记录 ERROR 告警。
   - 验收条件：[特征矩阵准备写入 parquet] → [先执行 Health Check，通过后才写入]

4. **四阶段架构不变规则**：The 系统 shall 保持 RollingETLPipeline 的 Fetch → Process → Append → Destroy 四阶段架构不变，仅在各阶段内部插入清洗逻辑。
   - 验收条件：[ETL 管道执行] → [四阶段顺序不变，仅 Process 和 Append 内部逻辑增强]

5. **禁止项**：系统禁止修改 Fetch 阶段和 Destroy 阶段的逻辑，禁止修改月份迭代主循环，禁止修改 append 写入模式。
   - 验收条件：[代码审查] → [Fetch/Destroy/主循环/append 模式未被修改]

### **5.4.2 交互流程**

```plantuml
@startuml
participant "Fetch\n(不变)" as fetch
participant "Process\n(增强)" as process
participant "Append\n(增强)" as append
participant "Destroy\n(不变)" as destroy

fetch -> process : 单月原始数据
process -> process : IV反算(原有)
process -> process : **IV Floor Enforcement(新增)**
process -> process : 特征提取(原有)
process -> process : 插值容错(原有)

process -> append : 月度特征矩阵
append -> append : **Static Macro Injection(新增, 替代原有)**
append -> append : **Health Check(新增)**
append -> append : append写入(原有)

append -> destroy : 追加成功信号
destroy -> destroy : 沙盒清理(原有)

@enduml
```

### **5.4.3 异常场景**

1. **IV Floor Enforcement 与插值容错冲突**
   - 触发条件：IV Floor Enforcement 填充后的 IV 值与后续插值容错逻辑产生不一致
   - 系统行为：IV Floor Enforcement 优先级高于插值容错，插值容错不得覆盖已填充的 IV 值
   - 用户感知：系统日志记录 WARN 告警，标注冲突位置

2. **Static Macro Injection 与原有 MacroFeatureCollector 共存**
   - 触发条件：代码中同时存在新旧两种宏观特征采集逻辑
   - 系统行为：必须完全移除原有 MacroFeatureCollector 的 API 拉取逻辑，仅保留 Static Macro Injection
   - 用户感知：代码审查确认无 API 拉取残留

3. **Health Check 阻止写入后原始文件处理**
   - 触发条件：Health Check 失败导致特征矩阵未写入 parquet，但原始文件已被 Fetch 阶段下载
   - 系统行为：保留原始文件以供排查，不执行 Destroy，记录 ERROR 告警
   - 用户感知：系统日志记录 ERROR 告警，标注保留的原始文件路径

## **5.5 TDD 测试驱动开发**

### **5.5.1 业务规则**

1. **IV Floor Enforcement 测试规则**：必须构造测试用例，验证 IV < 0.05、IV > 5.0、IV=NaN、IV=0.00 四种场景均被正确拦截并填充。
   - 验收条件：[传入 IV=0.03] → [被拦截，填充为同行权价上一时刻有效 IV]
   - 验收条件：[传入 IV=0.00] → [被拦截，绝对不保留 0.00]
   - 验收条件：[传入 IV=NaN] → [被拦截，填充为同行权价上一时刻有效 IV]
   - 验收条件：[传入 IV=0.50] → [保留原值，不触发填充]

2. **Static Macro Injection 测试规则**：必须构造测试用例，验证从本地 CSV 读取宏观数据并通过 join_asof 正确对齐。
   - 验收条件：[本地 CSV 存在且格式正确] → [成功读取并 join_asof 对齐]
   - 验收条件：[本地 CSV 缺失] → [报错终止，提示缺失文件名]
   - 验收条件：[宏观 CSV 日期与期权特征日期不精确匹配] → [join_asof 使用最近日期对齐]

3. **Health Check 测试规则**：必须构造测试用例，验证常数列断言、全零列断言、缺失值统计、异常极值检测四种场景。
   - 验收条件：[特征矩阵中存在常数列] → [抛出 ValueError]
   - 验收条件：[funding_rate 列全为 0] → [抛出 ValueError]
   - 验收条件：[特征矩阵所有列方差 > 0 且无全零列] → [断言通过]
   - 验收条件：[30D_ATM_IV 列存在值 0.03] → [WARN 告警]

4. **端到端集成测试规则**：必须构造测试用例，模拟完整 ETL 流程，验证 IV Floor Enforcement → Static Macro Injection → Health Check 三道关卡的正确集成。
   - 验收条件：[模拟含脏数据的完整 ETL 流程] → [输出特征矩阵无 IV=0.00、无常数列、无全零列]

5. **bfill 禁用测试规则**：必须构造自动化测试，断言 ETL Remediation 代码中不存在任何 bfill 调用。
   - 验收条件：[执行 bfill 禁用测试] → [测试通过，确认无 bfill 使用]

6. **网络请求禁用测试规则**：必须构造自动化测试，断言 Static Macro Injection 代码中不存在任何 HTTP/HTTPS 网络请求。
   - 验收条件：[执行网络请求禁用测试] → [测试通过，确认无网络请求]

### **5.5.2 交互流程**

```plantuml
@startuml
participant "测试套件" as test
participant "IV Floor\nEnforcement" as floor
participant "Static Macro\nInjection" as macro
participant "Health Check" as check

test -> floor : 传入IV=0.00 → 断言被拦截
test -> floor : 传入IV=0.50 → 断言保留原值
test -> macro : 模拟本地CSV → 断言join_asof对齐
test -> macro : 模拟CSV缺失 → 断言报错终止
test -> check : 传入常数列 → 断言ValueError
test -> check : 传入全零funding_rate → 断言ValueError
test -> check : 传入正常矩阵 → 断言通过

@enduml
```

### **5.5.3 异常场景**

1. **测试用例失败**
   - 触发条件：任一 TDD 测试用例断言失败
   - 系统行为：阻止代码合并，输出失败的测试用例名称与断言详情
   - 用户感知：CI/CD 流水线测试失败，报告具体失败用例

# **6. 数据约束**

## **6.1 IV 反算中间结果**

1. **IV 值**：必须为正浮点数或 NaN，经 IV Floor Enforcement 后必须满足 IV ∈ [0.05, 5.0] 或为 NaN（仅限无历史有效值时）。
2. **行权价**：必须为正浮点数。
3. **时间戳**：必须为 UNIX 时间戳，精度不低于秒级。

## **6.2 静态宏观 CSV 文件**

1. **文件路径**：必须位于 `data/historical/macro/` 目录下。
2. **文件列表**：必须包含 DGS10.csv、SPX.csv、VIX.csv、FundingRate_OI.csv 四个文件。
3. **日期列**：必须包含 `date` 列，格式为 `YYYY-MM-DD`，严格递增。
4. **DGS10.csv 数值列**：必须包含 `dgs10` 列，非负浮点数，单位为百分比。
5. **SPX.csv 数值列**：必须包含 `spx` 列，正浮点数。
6. **VIX.csv 数值列**：必须包含 `vix` 列，非负浮点数。
7. **FundingRate_OI.csv 数值列**：必须包含 `funding_rate` 列（浮点数，[-1.0, +1.0]）和 `oi` 列（非负浮点数）。
8. **日期覆盖范围**：必须覆盖 2019-06-01 至 2026-06-30，缺失日期通过 ffill 填充。

## **6.3 清洁特征矩阵**

1. **文件路径**：必须为 `avv_features.parquet`。
2. **写入模式**：必须为追加写入（append），禁止覆盖（overwrite）。
3. **IV 列约束**：30D_ATM_IV 列值必须满足 IV ∈ [0.05, 5.0]，绝对不允许 0.00 或未经处理的 NaN。
4. **Skew 列约束**：25_Delta_Skew 列值必须满足 |Skew| ≤ 5.0。
5. **宏观列约束**：dgs10、spx、vix、funding_rate、oi 列不得为常数列（方差 > 0），funding_rate 和 oi 列不得全为 0。
6. **时间列**：必须包含 `date` 列，格式为 `YYYY-MM-DD`，严格递增。
7. **空值约束**：经 IV Floor Enforcement 处理后的 IV 列不允许存在未经处理的 NaN；宏观列允许存在少量 null（由 ffill 尽力填充），但缺失率不得超过 50%。

## **6.4 健康度质检报告**

1. **列名称**：必须为字符串，与特征矩阵列名一一对应。
2. **缺失值比例**：必须为 [0.0, 1.0] 范围的浮点数。
3. **最小值 / 最大值**：必须为浮点数或 NaN（仅限全 null 列）。
4. **方差**：必须为非负浮点数，常数列方差为 0。
5. **断言结果**：必须为布尔值，True 表示通过，False 表示失败。

## **6.5 IV 拦截日志**

1. **行权价（strike）**：必须为正浮点数。
2. **时间戳（timestamp）**：必须为 UNIX 时间戳。
3. **原始 IV 值（original_iv）**：必须为浮点数（含 NaN / 0.00 / 超范围值）。
4. **填充后 IV 值（filled_iv）**：必须为 [0.05, 5.0] 范围的浮点数或 NaN（仅限无历史有效值时）。