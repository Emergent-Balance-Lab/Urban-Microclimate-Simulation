# 石牌 Pilot 数据适配与标准化契约

## 1. 当前结论

`schemas/data_adapter.schema.json` 与 `schemas/normalized_pilot_bundle.schema.json` 定义了一个
离线、可复核的数据适配边界。它可以允许生成规范化强迫文件，但**不能让石牌场景进入真实
仿真**。阻断原因是建筑几何不满足三维体素化最低条件：65 个 footprint 中直接高度为 0，
楼层数仅 2 个，禁止静默补高。

本契约区分三个结论：

1. 原始文件 bytes/hash 一致；
2. 某个变量转换和质量检查通过；
3. 整个场景具备仿真资格。

前两项通过不能推导第三项。规范化 bundle 必须返回：

```text
adapter_status = QC_COMPLETE_SIMULATION_BLOCKED
simulation_eligibility = BLOCKED_MISSING_BUILDING_HEIGHTS
building_geometry_gate.gate_status = FAIL_CLOSED
```

## 2. NASA POWER 降雨单位冲突

[NASA POWER Hourly API 官方说明](https://power.larc.nasa.gov/docs/services/api/temporal/hourly/)
写明 Hourly API 提供按小时平均值，并将 precipitation 描述为 `mm/hour`。但本次冻结的 Hourly
API v2.9.8 响应与项目内规范化原始值明确报告 `PRECTOTCORR units = mm/day`，且 48 个小时值
随时间变化。因此不能把它们解释成“同一个日值重复 24 次”，也不能直接当作一小时累计量。

受控解释是：

```text
source semantics = hourly_mean_rate_expressed_as_mm_per_day
hourly_depth_mm = PRECTOTCORR_mm_per_day / 24
```

每个输出记录必须同时保留原始 `PRECTOTCORR_mm_per_day`，负值、fill value、每天不足/超过
24 条记录都 fail closed。

### 2.1 Daily API 交叉检查

交叉检查原始文件：

```text
data/shipai_pilot/source/nasa_power_daily_precip_crosscheck_20240601_20240602.json
bytes  = 756
sha256 = 58193f8c59144533212eed1fa90440bedd5f383a1ff7f8e9ab5dfc7a01bae247
```

逐 UTC 日计算：

```text
converted_daily_depth = sum(hourly_PRECTOTCORR / 24)
residual = converted_daily_depth - Daily_API_PRECTOTCORR
```

| UTC 日 | hourly rate 合计 | /24 后日深 | Daily API | residual |
|---|---:|---:|---:|---:|
| 2024-06-01 | 1264.11 | 52.67125 mm | 52.67 mm | +0.00125 mm |
| 2024-06-02 | 208.32 | 8.68 mm | 8.68 mm | 0 mm |

绝对容差为 `0.01 mm/day`，比较规则为 `abs(residual) <= tolerance`。依据是保守组合：Hourly
两位小数 rate 聚合后的舍入影响最多约 0.005 mm/day，加上 Daily API 两位小数输出最多
0.005 mm/day。该容差只处理输出量化，不是传感器误差、产品不确定性或科学接受阈值。

两天检查说明 `/24` 解释与 Daily API 在输出舍入范围内一致；它不证明降水产品对石牌准确，
也不能替代雨量计、雷达或更长时段验证。任何 API/产品版本或元数据改变都必须重新检查。

## 3. 其他强迫转换

规范化 bundle 的 48 条记录采用 UTC、一小时区间，并保存原值：

| 输出字段 | 公式 | 说明 |
|---|---|---|
| `air_temperature_K` | `T2M_C + 273.15` | 保留原始摄氏值 |
| `relative_humidity_fraction` | `RH2M_percent / 100` | 强制落在 `[0,1]` |
| `wind_u_east_m_s` | `-WS10M * sin(theta)` | `theta` 是 WD10M direction-from，正东为正 |
| `wind_v_north_m_s` | `-WS10M * cos(theta)` | direction-from 不能误当 direction-to |
| `cloud_fraction` | `CLOUD_AMT_percent / 100` | 强制落在 `[0,1]` |
| `precipitation_depth_mm` | `PRECTOTCORR_mm_per_day / 24` | 一小时区间深度 |

`surface_shortwave_w_m2` 保留 POWER 返回值及其单位，实际 adapter 仍要复核该变量在当前 API
响应中的统计窗口。转换后的风分量必须用速度回算和基准方向单元测试验证。

## 4. 空间支持域

- NASA POWER 是一个区域源网格的 point request，只能作为 pilot 背景/边界强迫；
- GLO-90 原生约 90 m，7×7 点采样不能变成 10 m 体素观测；
- 裁剪或插值到模型网格只改变表示，不增加局地信息；
- bundle 必须携带 `BOUNDARY_FORCING_NOT_VOXEL_RESOLUTION_OBSERVATION`；
- DEM `upsampled_to_voxel_grid` 在本轮必须为 `false`，不得提前生成伪高分辨率资产。

## 5. 结构化空间 QC 与建筑阻断

NormalizedPilotBundle 必须登记：

- DEM：样本数、有限值数、二维 shape、高程 min/max、原生分辨率、是否上采样；
- 建筑：feature/有效几何数、height/floors 非空数、是否静默补值；
- land cover：feature/有效几何数、是否已裁剪、是否已栅格化、subtype 集合；
- 单独的 `building_geometry_gate`，不能把 blocking failure 埋在 warning 字符串中。

当前门槛固定为：

```text
feature_count = 65
height_non_null_count = 0
floors_non_null_count = 2
silent_height_imputation = false
failure_reason = BUILDING_HEIGHTS_MISSING_65_OF_65
```

即使降雨、温湿风和云量转换全部通过，仍必须拒绝真实三维仿真。未来只能通过经批准且有不确定
性传播的高度补充方案、独立高度数据或现场/BIM/LiDAR 数据解除阻断；不能用一个常数楼高。

## 6. 路径、哈希与产物语义

- `source_assets.project_root_relative_path` 从 `urban_microclimate/` 项目根解析；
- `artifacts.bundle_relative_path` 从 bundle 文件所在目录解析；
- 两者都必须是安全 POSIX 相对路径，拒绝绝对路径、反斜杠、`..` 和符号链接逃逸；
- source bytes/hash 必须在转换前复核；生成 artifact 后再写 bytes/hash；
- `null` artifact bytes/hash 只允许 contract-only、尚未写出的候选，不得称为已生成产物；
- 原始 source 文件保持不可变，转换永远生成新文件。

## 7. 证据边界

本轮最高证据仍是 V0/V1 工程级契约、完整性和受控算术检查：

- 不是城市微气候模拟；
- 没有温度或蒸发现实结果；
- 没有雨量计/雷达验证；
- 没有建筑高度；
- 没有证明 POWER/GLO-90 是街谷真值；
- 没有解除 `preflight_only`。
