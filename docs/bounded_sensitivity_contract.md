# 有界合成数值敏感性筛查契约

状态：`TARGET_DESIGN_NOT_RUNTIME_WIRED`
科学状态：`NOT_VALIDATED`
允许的最高声明：`ENGINEERING_SENSITIVITY_SCREEN_ONLY_NOT_CONVERGENCE_PROOF`

## 1. 目的与边界

本契约只把 V1 前置缺口变成一个可审计、可失败关闭的**合成数值敏感性筛查**。它要求在同一物理域、同一 seed、同一强迫和同一物理参数下完成两组成对比较：

1. 时间步加密：6 s 与 3 s，固定总时长 1 h，`auto_substep=false`；
2. 空间加密：`8×7×4 @ 40/40/10 m` 与 `16×14×8 @ 20/20/5 m`，物理域都为 `320×280×40 m`。

当前文件只是 target-only 设计。现有 CLI、API 和 `experiments/sensitivity_r7` **没有因 schema 存在而自动接线**；示例状态保持 `PENDING/NOT_RUN`，没有温度、蒸发或残差实验结果。

禁止真实数据、联网、服务器、GPU、正式模拟及任何生产准入。本筛查即使通过，也只说明预注册的五个聚合指标在这两组成对配置下没有超过阈值，不能证明离散格式收敛、不能估计收敛阶/GCI、不能证明模型机理正确，更不能替代观测验证。

## 2. 为什么空间族必须平坦、均匀、无建筑

当前 `generate_synthetic_domain()` 按离散网格使用 RNG 生成建筑矩形。同一个 seed 在不同网格上不会生成嵌套或几何等价的建筑，因此把程序化城市场景用于网格加密会同时改变“输入几何”和“离散分辨率”，两者无法归因。

主空间族因此强制：

```text
scene_mode = FLAT_HOMOGENEOUS_NO_BUILDING
base_elevation_m = 0
dem_amplitude_m = 0
building_fraction = 0
building_min_height_m = 0
building_max_height_m = 0
```

程序化城市族若未来保留，只能标记为
`INPUT_PIPELINE_ROBUSTNESS_ONLY_NOT_SPATIAL_REFINEMENT`，不得进入空间敏感性 PASS/FAIL，也不得称为 solver spatial convergence。

## 3. 时间族与自动子步陷阱

当前稳定性逻辑可把较大的外部步长自动拆为近似相同的内部步长。如果只改变 10/5/2.5 分钟外部输出步而保留 `auto_substep=true`，比较主要受稳定门槛控制，不能作为独立的时间离散加密。

所以主时间族固定：

| 成员 | 外部/内部目标步长 | steps | auto_substep | 总时长 |
|---|---:|---:|---|---:|
| coarse | 6 s | 600 | false | 3600 s |
| refined | 3 s | 1200 | false | 3600 s |

执行器将来必须先验证两者都满足当前显式稳定门槛且实际 `internal_substeps=1`。若任一配置不稳定，应标 `INVALID_COMPARISON` 或 `EXECUTION_FAILED`，不能偷偷打开自动子步。自动子步族最多作为运行控制实验，解释时必须同时报告 effective internal dt 和 internal substeps，不能进入主时间敏感性结论。

## 4. 可比与不可比输出

只比较相同物理支持域和相同最终时刻的全域/全表面聚合量：

| metric_id | 含义 | 单位 | 判定运算 |
|---|---|---|---|
| `final_mean_air_temperature_c` | 最终全空气元胞均温 | degC | pair absolute delta |
| `final_mean_surface_temperature_c` | 最终全表面元胞均温 | degC | pair absolute delta |
| `cumulative_evaporation_mean_kg_m2` | 全表面累计蒸发面均 | kg m-2 | pair absolute delta |
| `augmented_water_residual_mean_kg_m2` | 增广水量闭合残差面均 | kg m-2 | pair 中较大绝对值 |
| `surface_energy_residual_mean_j_m2` | 简化表面温度更新能量残差面均 | J m-2 | pair 中较大绝对值 |

水/能量 residual 是当前简化 bucket/表面温度更新的闭合诊断，不是完整城市水量或总域能量闭合。

不同网格的逐 voxel 温度、湿度、建筑 mask、surface mask、局部极值位置和逐格蒸发**不可直接一一比较**。本契约不定义插值、保守重映射或核心区算子；若未来需要比较空间场，必须另建带支持域和映射误差的契约。

## 5. 阈值注册和唯一允许的判定

五个阈值必须在读取任何 family result 前登记，并保存 registry hash、登记时间、引用和依据。当前示例故意全部为 `null`，状态为 `PENDING_PRE_REGISTRATION`，因此 execution admission 为 `BLOCKED_PENDING_THRESHOLD_REGISTRATION`。

禁止根据已看到的结果反向调阈值以求 PASS。阈值应来自数值精度分析、下游用途或预先冻结的工程容差，而不能冒充仪器误差或科学接受标准。

只有两名成员均成功、所有 cross-field invariants 为真、资源门槛满足且五项预注册阈值都有判定时，一个 family 才可标：

- `SENSITIVITY_SCREEN_PASS`：五项全部满足；
- `SENSITIVITY_SCREEN_FAIL`：至少一项不满足。

缺阈值或比较域不一致用 `INVALID_COMPARISON`，并要求所有 cross-field check 已求值且至少一项
为 false；运行失败用 `EXECUTION_FAILED`，并要求至少一名 member 为 `FAILED`；未运行用
`NOT_RUN`，所有 checks/values 保持 null。总状态必须至少有一个同名 family 状态；总状态 PASS
要求两个 family 都 PASS，任一 family FAIL 时总状态只能 FAIL。PASS/FAIL 之后仍固定
`NOT_VALIDATED` 和 `NOT_READY`。

## 6. 有界资源与可追溯性

设计上限为 4 runs、每个 run 最多 100,000 cells/100,000 internal updates、总 wall time 900 s、内存 4 GB、磁盘 1 GB、单 worker、CPU-only。任何实际运行还必须保存 run ID、manifest/config/code/domain-input/forcing/physics SHA-256 和实际资源用量。资源超限不得生成 PASS。

当前 schema 不能独立复算以下关系，未来确定性 validator 必须检查：

- `nx*dx, ny*dy, nz*dz` 是否等于共同物理域；
- time pair 是否同网格、总时长一致且 refined dt 更小；
- spatial pair 是否同外部时间格、整数各向加密且 physical extent 相同；
- grid `cell_count` 是否等于三维维数乘积；
- 五个 metric ID 是否恰好各一个（schema 仅确保每类至少存在一次）；
- 哈希是否由 exact bytes 独立复算，结果时间是否晚于阈值登记；
- 实际 run 数、cells、internal updates、wall/memory/disk 是否未超限；
- PASS/FAIL 算术是否由原始 evidence 重算，而不是信任提交标签。

## 7. 机器可读文件

- Spec schema：`schemas/sensitivity_experiment_spec.schema.json`
- Result schema：`schemas/sensitivity_experiment_result.schema.json`
- PENDING spec：`configs/bounded_sensitivity.pending.example.json`
- NOT_RUN result：`examples/sensitivity_result.not_run.example.json`

这两个示例只是 schema fixture，不是执行配置和实验产物。
