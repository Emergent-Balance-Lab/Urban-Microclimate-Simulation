# 广州石牌真实数据预检包

## 1. 结论先行

本包新增的是**真实来源候选资产的 V0 预检契约**，不是已经下载的数据集，也不是一次真实城市仿真。受控文件为：

- `schemas/asset_manifest.schema.json`：资产 manifest 的严格结构；
- `data/manifests/shipai_pilot_assets.json`：广州石牌约 1 km 筛选框的候选资产清单；
- `data/shipai_pilot/asset_manifest.json`：约 0.4 km 筛选框的六个本地校验资产；
- `scenarios/shipai_microclimate_pilot/scenario.json`：绑定本地 manifest 哈希的 target Scenario；
- `scenarios/shipai_microclimate_pilot/run_request.json`：`mode=dry_run`、`execution_eligibility=preflight_only` 的 target RunRequest。

远端候选 manifest 的五个资产全部 `not_downloaded`；本地 manifest 则登记六个已落盘文件
的精确相对路径、bytes 和 SHA-256。两者都仍为 `preflight_only`。对象通过 JSON/Schema
校验只表示字段结构可审计。当前 CLI 已有只读
`asset-preflight`，会检查 manifest 元数据和本地文件路径/bytes/hash（若声明了本地资产），
但不下载远端内容、不执行适配或启动仿真。当前数值 runner 仍不消费真实资产，也没有把
DEM、建筑、ERA5、云或 IMERG 接入模型。

另有 schemas/building_height_candidate.schema.json 与
data/candidates/shipai_building_height_candidate.json，定义 3D-GloBFP grid 2264 的
fail-closed 建筑高度候选；它不是 AssetManifest 的 runtime 扩展。

## 2. 路径与状态语义

manifest 的 `path_base=manifest_directory` 固定以下规则：

1. `local_path` 若非空，只能解释为相对于 manifest 所在目录的路径；
2. 绝对路径、`..` 父目录穿越、符号链接逃逸必须由确定性预检器拒绝；
3. `source_uri` 是远端官方目录/产品入口，不能代替本地资产；
4. `download_status=not_downloaded` 时，schema 强制 `local_path/bytes/sha256` 全为 `null`；
5. `verified_local` 至少需要本地路径、非负字节数、SHA-256 和 `quality.status=verified`，但这些条件仍不足以自动获得运行资格；
6. manifest 的 `execution_eligibility` 只有通过 adapter、单位/CRS/时间、许可、质量和兼容性门槛后才可由独立流程提升为 `runtime_eligible`。

Scenario/RunRequest 的引用路径采用**项目根目录 `urban_microclimate/` 相对路径**，不是相对 request 文件路径。石牌示例为 `preflight_only`；`configs/mvp.example.yaml` 是 `target_design_not_runtime`，因此不能交给当前 `SimulationConfig` 执行。

## 3. Pilot 范围与候选来源

筛选框为 WGS84 `west=113.335, south=23.120, east=113.345, north=23.130`。它只用于构造可重复的目录查询，不是石牌行政边界、地籍边界或经测量批准的研究样区。

| 角色 | 候选产品 | 本地状态 | 预期用途 | 禁止的解释 |
|---|---|---|---|---|
| DEM | Copernicus DEM GLO-30 | 未下载 | 地形背景候选 | 街谷、路缘或屋顶真值 |
| 建筑 | OSM building + Overpass | 未下载 | 建筑轮廓与高度标签候选 | 地籍或完整三维建筑真值 |
| 气象 | ERA5 single levels | 未下载 | 区域背景强迫候选 | 石牌街道 2 m 实测 |
| 云 | ERA5 total cloud cover | 未下载 | 区域云量参数候选 | 局地云底/遮阴观测 |
| 降雨 | GPM IMERG Final V07 | 未下载 | 半小时降水边界候选 | 街道雨量计或立面风驱雨真值 |

上表是“尚未下载的可替换候选路线”。项目内同时冻结了一个更小的真实下载 pilot：WGS84
`[113.338, 23.128, 113.342, 23.132]`，包括 Copernicus GLO-90 7×7 点采样、Overture
Buildings 65 个要素、Overture land-cover 裁剪后 2 个要素，以及 NASA POWER 48 小时的
气象、云/短波和降雨 JSON。六个文件合计 `71,494` bytes，通过本地 bytes/SHA-256/基础内容
检查，但尚未接入任何真实数据 adapter。

建筑 `height` 完整率为 0/65，`num_floors` 为 2/65；因此该数据不能构建可信三维建筑体素。
POWER hourly 官方文档说明小时 API 返回按小时平均且降雨通常以 mm/hour 展示，但本次
`PRECTOTCORR` 响应元数据记录 `mm/day`。这项来源—响应语义冲突必须由确定性 adapter
依据原始响应和产品定义处理；在解决前禁止进入降雨方程。

第六轮另冻结 3D-GloBFP 的 grid 2264 原始 ZIP（279,684,592 bytes，SHA-256
8f5f1500…e976），并绑定 Figshare v4、Zenodo record 与 world_grid 的本地 metadata
指纹。它是约 2020 年的机器学习相对建筑高度候选，不是实测。只读 AOI 审计有 115 个源
polygon；与 65 个 Overture footprint 比较，任意相交为 62，但 best IoU ≥ 0.50 仅 20，
best IoU ≥ 0.75 仅 17，因此不得按“任意相交”赋高。完整定义见
[建筑高度候选契约](building_height_candidate.md)。

官方页面在 2026-08-11 核对：

- [Copernicus DEM 产品、访问和署名说明](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM)；
- [Copernicus DEM GLO-30 许可文本](https://dataspace.copernicus.eu/sites/default/files/media/files/2025-06/copernicus_contributing_mission_data_access_v2_cop_dem_licenses.pdf)；
- [ERA5 小时单层数据与下载许可页](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels?tab=download)；
- [NASA GES DISC 的 GPM_3IMERGHH_07 目录结果](https://disc.gsfc.nasa.gov/datasets?keywords=GPM_3IMERGHH_07&page=1)；
- [NASA Earthdata 数据使用与引用政策](https://www.earthdata.nasa.gov/engage/open-data-services-software/data-use-policy)；
- [OpenStreetMap 版权、ODbL 与署名要求](https://www.openstreetmap.org/copyright)。
- [NASA POWER Hourly API](https://power.larc.nasa.gov/docs/services/api/temporal/hourly/) 与
  [引用说明](https://power.larc.nasa.gov/docs/referencing/)；
- [Overture Buildings](https://docs.overturemaps.org/guides/buildings/) 与
  [许可/署名](https://docs.overturemaps.org/attribution/)。

这些链接的可达性不等于已经接受许可、成功认证、提交查询或下载任何字节。访问规则和许可可能更新，实际取得资产时必须重新记录 `terms_checked_at`、产品版本和精确引用。

## 4. 确定性预检门槛

未来的 preflight 实现至少应顺序执行：

1. 按 Draft 2020-12 校验 manifest、Scenario 与 RunRequest；
2. 将所有项目根相对引用解析到批准的项目根内，将所有 `local_path` 解析到 manifest 目录内；
3. 验证 `asset_id` 唯一，且 DEM、建筑、气象、云、降雨五种核心角色至少各有一个；
   `land_cover` 是可登记的扩展角色，数据驱动的本地 pilot 在进入 adapter 前应提供；schema
   不限制总资产数，允许同角色多版本/多源；
4. 对远端候选只做目录/许可/查询语义检查，不创建虚构的 bytes/hash；
5. 对本地资产核对普通文件、字节数、SHA-256、media type 和不可变快照；
6. 核对 CRS、垂直基准、bbox 交集、时间覆盖、变量、单位与 rate/accumulation 语义；
7. 验证强迫覆盖模拟时段；任何缺口以错误或显式分支处理；
8. 估算重投影后网格与资源，拒绝超过 RunRequest 上限的对象；
9. 确认许可、署名、衍生数据库/再分发要求已由责任人复核；
10. 只有相应 adapter、兼容性测试和输入哈希链已冻结时，才可生成新的 `runtime_eligible` manifest；不得原地改写预检记录。

当前 `asset-preflight` 已实现第 1 步的一部分、基础安全路径/本地完整性和远端 HTTPS 元数据
检查；尚未实现 schema 自动校验、联网获取、许可判定、CRS/时间/单位语义或 adapter 兼容性。
候选 manifest 的五个资产均为 `not_downloaded`，报告 `local_bytes_checked=0`；本地
manifest 的六个资产报告 `local_bytes_checked=71494`。两者状态都停在
`PREFLIGHT_ONLY_NOT_SIMULATION`。

建筑高度候选还必须安全解包，在 EPSG:32649 计算一对一 IoU，记录 IoU 与 target-area
coverage 阈值敏感性，保持 silent imputation/writeback 为 false，并完成石牌独立高度验证
及 CC BY 4.0 + ODbL 人工许可复核。候选对象自身不得直接提升为 runtime asset。

## 5. 粗分辨率边界不是街谷真值

目标模型网格即使设为 10 m、5 m 或更细，也不会提高源数据的信息分辨率。GLO-30、ERA5 0.25° 和 IMERG 0.1° 经过裁剪、重采样或插值后仍分别是粗地形/区域再分析/卫星降水边界。输出和前端必须同时展示：

- `model_grid_resolution`；
- 每项强迫的 `native_resolution`；
- `COARSE_BOUNDARY_FORCING` 或等价质量标志；
- “模拟值/边界值/观测值”的来源标签。

局地建筑几何需要经核查的高度、屋顶、材料和街道调查；温度验证需要独立屏蔽式站点/移动观测；蒸发或蒸散验证需要通量、水量或能量观测。不得用 ERA5/IMERG 输入再验证自身，也不得把同一 ERA5 来源拆成“气象”和“云”后当作两份独立证据。

## 6. 从预检到最小接线（尚未实现）

1. 将现有只读 manifest loader 扩展为 schema、角色唯一性和跨字段完整验证；
2. 单独实现需显式授权的远端下载器，把原始响应写入不可变 staging 目录并记录 bytes/SHA-256/响应头；
3. 为每个产品实现独立 adapter 与 QC，生成规范化资产而不覆盖原始文件；
4. 实现 Scenario–manifest–RunRequest compatibility validator；
5. 先让真实数据只进入输入诊断/可视化 dry-run，验证 CRS、时间和单位；
6. 再加入限定规模的 adapter-driven 数值运行，并创建新的 EvidenceBundle normalizer；
7. 完成网格/时间收敛、守恒、现场校准和独立验证后，才讨论现实精度。

其中任何一步的“通过”都必须绑定命令、版本、哈希和失败原因。当前文档没有声称以上路线已经接通。

第五轮已加入一个不会启动模型的离线 `pilot-adapt`，只完成已保存数据的确定性转换与 QC；
它返回 `BLOCKED_MISSING_BUILDING_HEIGHTS`。POWER 降雨 `/24`、Daily API 交叉检查、风向公式与
NormalizedPilotBundle 见 [`data_adapter_contract.md`](data_adapter_contract.md)。
