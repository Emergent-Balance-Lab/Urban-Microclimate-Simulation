# 石牌真实数据 Pilot：只读预检包

采集日期：2026-08-12（UTC+8）
筛选框：WGS84 `[113.338, 23.128, 113.342, 23.132]`
状态：`HEIGHT_CANDIDATE_QC_COMPLETE_SIMULATION_BLOCKED`

这个目录证明 DEM、建筑、土地覆盖、气象、云量和降雨资产可以被实际获取、冻结、
登记许可、计算哈希并做 fail-closed 预检；另有一份独立的 3D-GloBFP 建筑高度候选源及
离线 footprint 匹配证据。它们没有进入当前 synthetic runner，也不是石牌微气候模拟
结果、观测验证或权威样区数据库。

## 1. 已登记资产

权威机器清单为 `asset_manifest.json`。所有 `local_path` 相对本目录解析。

| 角色 | 本地文件 | 内容 | 关键质量边界 |
|---|---|---|---|
| DEM | `assets/copernicus_glo90_dem_grid.json` | 7×7、49 个 GLO-90 点，高程 3–22 m | 约 90 m 原生 DSM，不能恢复街道微地形 |
| 建筑 | `assets/overture_buildings_2026-06-17.geojson` | 65 个建筑轮廓 | 高度 0/65，楼层 2/65；禁止静默补高 |
| 气象 | `assets/nasa_power_meteorology_20240601_20240602.json` | 48 小时 T2M、RH2M、WS10M、WD10M | 区域背景场，不是街谷站点 |
| 云/辐射 | `assets/nasa_power_cloud_20240601_20240602.json` | 48 小时 CLOUD_AMT、短波辐射 | 约 1° 来源，不能解释成局地阴影 |
| 降雨 | `assets/nasa_power_precipitation_20240601_20240602.json` | 48 小时 PRECTOTCORR | 原始资产保留 `mm/day`；离线 adapter 以 `/24` 转成逐小时深度并和 Daily API 做两日算术核验 |
| 土地覆盖 | `assets/overture_land_cover_2026-06-17_clipped.geojson` | 2 个裁剪要素，均为 urban | 原始 bbox 相交集另含 1 个未保留到 pilot clip 的 forest；无材料、LAI、植被生理或参数标定 |

`source/` 保存四个可重放转换或交叉核验的原始响应/中间资产：

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `copernicus_glo90_elevation_raw.json` | 296 | `e9d2dbac1d9939a272957f59c16ebab2c6b797bb3f23049a0cab0126b617e8d8` |
| `nasa_power_hourly_raw.json` | 7,230 | `29ceb13d39494cbf943cfc4ab2f28d99f90ee241bb3d315c46893e15accd1a91` |
| `nasa_power_daily_precip_crosscheck_20240601_20240602.json` | 756 | `58193f8c59144533212eed1fa90440bedd5f383a1ff7f8e9ab5dfc7a01bae247` |
| `overture_land_cover_bbox_intersections_raw.geojson` | 1,622,544 | `2b6747c692869fe264cc69c396f96acab0763632834ea2b1a5403c8b37867f53` |

`source/3d_globfp/` 另保存未纳入 active `asset_manifest.json` 的建筑高度候选源。它与
上述 71,494 bytes active assets 分开管理，不能因下载成功而自动获得 simulation role：

| 文件 | 字节 | SHA-256 | 说明 |
|---|---:|---|---|
| `2264_112.5_22.5_113.75_23.75_guangdongCN.zip` | 279,684,592 | `8f5f15004af1c1e281435f128cca02b5f14782449f9e0982966464c03185e976` | 3D-GloBFP grid 2264 官方 Figshare 单瓦片，官方 MD5 `00f97cf17bb6f4276a9ade92d9df0e6c` |
| `figshare_article_28904453_v4.json` | 100,730 | `955785eda716ebcdbffe098a2f39b5af858d824f36c06197d35aa5dba147e079` | Part IX v4 文件、许可和 MD5 元数据 |
| `zenodo_record_15487037.json` | 7,122 | `01164e318c422ec2c661de9a8029c2940604d89bdb3d37b003c9983d975b5959` | 2025 重发布目录元数据 |
| `world_grid.zip` | 78,687 | `c8a6047d085d643cd9c281151e5b93368a241b50df873e47ac535165877f6051` | 官方 WGS84 grid index；pilot 唯一命中 2264 |

完整来源、许可、替代源和筛选边界见 `source/3d_globfp/SOURCE.md` 与
`../../docs/building_height_candidate.md`。

## 2. 来源和查询

### NASA POWER 气象、云和降雨

官方 Hourly API：<https://power.larc.nasa.gov/docs/services/api/temporal/hourly/>
官方引用说明：<https://power.larc.nasa.gov/docs/referencing/>
官方数据来源说明：<https://power.larc.nasa.gov/docs/methodology/data/sources/>

请求参数：

```text
endpoint=https://power.larc.nasa.gov/api/temporal/hourly/point
parameters=T2M,RH2M,WS10M,WD10M,CLOUD_AMT,PRECTOTCORR,ALLSKY_SFC_SW_DWN
community=SB
longitude=113.34
latitude=23.13
start=20240601
end=20240602
format=JSON
time-standard=UTC
```

NASA POWER 文档说明气象来源约为 `0.5° × 0.625°`，太阳/云来源约为 `1°`。这类点
请求只是从来源网格抽取时间序列，不是 113.34°E、23.13°N 的现场仪器测量。官方
Hourly API 页面说明降水以 `mm/hour` 展示，但本次原始 JSON 的 metadata 明确写
`PRECTOTCORR=mm/day`，数值量级也不支持直接解释为每小时累计。本包因此先保留原值并
设置 `TEMPORAL_SEMANTICS_ADAPTER_REQUIRED`。

为核验时间语义，另从官方 Daily API 请求同一点、同两天的 `PRECTOTCORR`。小时响应
按每天 24 个值求和后除以 24，得到 `52.67125` 和 `8.68 mm/day`；Daily API 给出
`52.67` 和 `8.68 mm/day`。第一天差 `0.00125 mm/day`，与 Daily API 两位小数输出
一致。这支持把每个小时值解释为该小时的 `mm/day` 速率，并以 `value / 24` 得到一小时
深度；它不消除来源空间分辨率和再分析误差，adapter 必须保存转换公式、日核验残差、
容差和两个响应的哈希。

### Copernicus DEM GLO-90

Open-Meteo Elevation API：<https://open-meteo.com/en/docs/elevation-api>
Copernicus DEM 官方说明：<https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM>

API 对 7×7 个成对 WGS84 坐标返回 49 个高程值。Open-Meteo 文档声明其数据基于
Copernicus DEM 2021 GLO-90；Copernicus 文档给出的垂直基准为 EGM2008。密集采样不会
提高约 90 m 的原生空间信息。

### Overture Buildings / Land Cover

Buildings 官方说明：<https://docs.overturemaps.org/guides/buildings/>
Base 官方说明：<https://docs.overturemaps.org/guides/base/>
许可与署名：<https://docs.overturemaps.org/attribution/>

使用 DuckDB 匿名读取官方 AWS 公共 GeoParquet release `2026-06-17.0`，以 `bbox`
列做推送过滤：

```sql
SELECT ...
FROM read_parquet(
  's3://overturemaps-us-west-2/release/2026-06-17.0/'
  'theme=buildings/type=building/*',
  hive_partitioning=1
)
WHERE bbox.xmin <= 113.342 AND bbox.xmax >= 113.338
  AND bbox.ymin <= 23.132 AND bbox.ymax >= 23.128;
```

土地覆盖使用同一 release 的 `theme=base/type=land_cover`，随后用 pilot bbox 做几何
intersection；原始相交要素保存在 `source/`，裁剪文件记录其源哈希。Buildings 主题
按 ODbL 使用，署名为 `© OpenStreetMap contributors, Overture Maps Foundation`。

### 3D-GloBFP 建筑高度候选

数据论文：<https://doi.org/10.5194/essd-16-5357-2024>
2025 重发布：<https://doi.org/10.5281/zenodo.15487037>
精确分包：<https://doi.org/10.6084/m9.figshare.28904453.v4>

官方 `world_grid.zip` 将 pilot bbox 唯一定位到 `grid_ID=2264`，随后只下载 Figshare
file id `54101540`，没有下载全亚洲、全中国或 GBA.Height 的 97.96 GB 父包。源 ZIP 是
WGS84 Shapefile，共 3,671,859 个矢量 footprint；`Height` 单位为米，数据年份约 2020，
来自多源遥感、footprint 形态和 XGBoost 估计，不是 BIM、LiDAR、测绘或现场测量。

离线扫描在 pilot bbox 选择 115 个源 footprint，高度全部为有限正值；完整瓦片另有 9
条非正高度记录，但均不在 AOI。双方完整几何投影到 EPSG:32649 后，65 个 Overture
目标中 62 个有面积相交，只有 20 个达到筛选阈值 `best IoU >= 0.5`，17 个达到
`best IoU >= 0.75`。0.5 是工程筛选口径，不是已验证的实体同一性阈值；一对一匹配也
不写回 Overture。

论文中的中国比较 `R=0.67`、`RMSE=13.17 m` 只作为区域文献先验，不能变成石牌单栋
误差条。CC BY 4.0 高度与 ODbL footprint 的公开组合仍需人工许可审查；2020 高度与
2026 Overture 之间的时相差、本地误差和 45 个未达主阈值目标共同保持仿真阻断。

## 3. 预检

```bash
uv run urban-microclimate asset-preflight \
  --manifest data/shipai_pilot/asset_manifest.json

uv run urban-microclimate height-candidate-adapt \
  --candidate data/candidates/shipai_building_height_candidate.json \
  --project-root . --output-dir data/candidates
```

预期结果：exit `0`、`outcome=PASSED`、
`status=PREFLIGHT_ONLY_NOT_SIMULATION`、本地 active assets 合计 71,494 bytes。
预检只证明路径、字节、SHA-256、媒体类型和基础有限值检查通过；不证明 CRS 转换、
几何拓扑、变量物理语义、时间对齐、站点代表性或模型适用性。

高度候选命令预期 exit `8`；这表示 QC 成功但状态仍为
`MATCH_QC_COMPLETE_SIMULATION_BLOCKED / BLOCKED_CANDIDATE_ONLY`，不是命令失败，也
不是仿真成功。固定产物为：

- `data/candidates/shipai_3d_globfp_overture_height_matches.json`，30,811 bytes，
  SHA-256 `320e72f5b5d4bfa926db8ea86f0c79273ef68cec69e35b101a3bd5254db2637e`；
- `data/candidates/shipai_3d_globfp_aoi_source_footprints.geojson`，311,158 bytes，
  SHA-256 `7b70bc076d41f0e890e0576d31705be598a6d0461a253fff18dc50487b3ea795`。

命令记录 `network_access_performed=false`、`model_invoked=false`、`run_created=false`、
`target_writeback_performed=false`。

## 4. 进入模拟前的硬门槛

1. 建筑高度策略必须有本地 BIM/LiDAR/测绘依据或显式敏感性分支；当前 ML 候选只有
   20/65 达到筛选阈值，不能把其余缺失值填常数，也不能把论文区域 RMSE 当单栋误差。
2. DEM、气象、云量和降雨必须保留原生分辨率标记，插值后不得称为高分辨率观测。
3. `PRECTOTCORR` 时间语义必须由确定性 adapter 和独立测试冻结。
4. 补充本地温度、雨量、地表温度和蒸散/潜热验证数据。
5. 完成 CRS、时间窗、覆盖域、缺测、单位及守恒检查后，才能讨论 data-driven adapter。
6. 即使 adapter 通过，也必须另做网格/步长收敛、校准和独立时段验证。
