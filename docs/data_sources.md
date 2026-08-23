# 数据源分层与接入策略

本表记录候选源，不表示数据已下载、授权已审查或已通过本地质量验证。正式接入前需冻结产品版本、许可快照、变量字典、下载查询与原始文件哈希。

> 真实数据候选的机器可校验清单与广州石牌受控例见
> [`real_data_preflight.md`](real_data_preflight.md) 和
> `data/manifests/shipai_pilot_assets.json`。该 manifest 为 `preflight_only`：
> 所有 `local_path/bytes/sha256` 均为 `null`，没有下载或接入任何真实资产。

另有 `data/shipai_pilot/asset_manifest.json` 登记六个已落盘的小型受控资产，精确 bytes/hash
已通过只读 preflight。它仍是 `execution_eligibility=preflight_only`：建筑高度 0/65、楼层
2/65，粗分辨率气象/云/降雨/DEM 也不是街谷真值，因此“数据存在”不等于“可用于模拟”。

POWER 降雨单位冲突、`value/24` 小时深度转换、Daily API 交叉检查、风向 direction-from
分量公式及建筑 fail-closed 规则见 [`data_adapter_contract.md`](data_adapter_contract.md)。

建筑高度另有一条独立候选证据链：3D-GloBFP 2025 重发布的 vector footprint + Height
Shapefile 已精确定位并冻结到 grid 2264；它是约 2020 年的 ML 估计，不是实测。源、许可、
垂直语义、IoU/coverage 阈值敏感性与 no-promotion 门槛见
[建筑高度候选契约](building_height_candidate.md)。该候选不改变现有 Overture
height 0/65 的事实，也没有解除真实仿真阻断。

## 1. 优先级

| 资产 | MVP 可用底图 | 科学验证优先源 | 使用边界 |
|---|---|---|---|
| DEM | Copernicus DEM GLO-30 | 本地测绘/LiDAR 裸地 DEM | 30 m 不能恢复街道级微地形 |
| 建筑 | Overture/OSM footprint；3D-GloBFP ML 高度候选 | 城市 BIM/CityGML/实测高度/LiDAR DSM 差分 | ML 高度非实测；匹配、时态、许可与本地误差未通过时 fail closed |
| 气象 | ERA5/ERA5-Land 小时数据 | 本地自动站、机场站、城市传感器 | 再分析用于边界强迫，不是街谷真值 |
| 云量 | ERA5 总云量 | 区域静止卫星/地面云观测 | 云量到辐射的参数化需本地校验 |
| 降雨 | GPM IMERG 半小时 | 本地雨量计/雷达定量降水 | 卫星网格远粗于元胞，仅为外部强迫 |
| 土地覆盖 | 开放遥感/本地地类 | 实地材料与植被调查 | 类别到材料参数存在模型不确定性 |
| 温度验证 | 不使用再分析自证 | 屏蔽式 2 m 站、红外地表温度 | 空气/地表温度必须分开 |
| 蒸发验证 | 不用模型输入自证 | EC 潜热、蒸渗仪、水量平衡 | ET 与单独蒸发需区分 |

## 2. 官方链接

- [Copernicus DEM 数据集说明](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM)：GLO-30 标称 30 m 全球产品；许可和访问条件必须随下载日期复核。
- [Copernicus DEM API 文档](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/DEM.html)：程序化获取与数据实例说明。
- [ERA5 小时单层数据](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels?tab=overview)：0.25° 小时再分析，可提供背景温湿风、辐射和总云量等变量。
- [ERA5-Land 小时数据](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land?tab=overview)：陆面变量时间序列，可作为土壤/地表边界候选。
- [NASA GPM IMERG](https://gpm.nasa.gov/data/imerg)：全球半小时降水估计，并有不同延迟/质量等级产品。
- [OpenStreetMap 版权与许可](https://www.openstreetmap.org/copyright)：建筑和道路的候选开放数据源，须遵守 ODbL 和署名要求。
- [3D-GloBFP 2025 Zenodo 重发布](https://doi.org/10.5281/zenodo.15487037)、
  [Part IX Figshare v4](https://doi.org/10.6084/m9.figshare.28904453.v4) 与
  [ESSD 方法论文](https://doi.org/10.5194/essd-16-5357-2024)：单栋 vector footprint
  及 ML-estimated Height；石牌对应 grid 2264。
- [GlobalBuildingAtlas / GBA.Height](https://github.com/zhu-xlab/GlobalBuildingAtlas)：
  3 m raster 高度备选，CC BY-NC 4.0；本轮未取得石牌子瓦片，禁止 viewer/WFS 自动抽取。
- [USGS 3DEP/LidarExplorer](https://www.usgs.gov/tools/lidarexplorer)：仅美国适用的高分辨率 LiDAR/DEM 示例；其他地区优先寻找当地测绘部门产品。

## 3. 接入字段字典

每个资产登记：

```text
asset_id, role, provider, product, product_version,
source_uri, query_or_tile_ids, acquired_at, valid_time_start/end,
native_crs, vertical_datum, native_resolution, temporal_resolution,
variable_name, units, missing_value, scale/offset,
license, attribution, local_path, sha256,
transformations[], quality_flags[], known_limitations[]
```

`schemas/asset_manifest.schema.json` 已把上述核心字段固化为严格契约，并补充
`download_status`、`media_type`、CRS/时间/单位、许可检查时间、查询参数和执行资格。
资产数组只要求五个核心角色至少各出现一次，并允许登记扩展的 `land_cover`，不硬编码资产
总数，因而可登记同角色的多源、多版本或质量层。数据驱动的本地 pilot 在进入 adapter 前
应同时提供 land-cover 资产。`path_base=manifest_directory` 时，本地路径只能相对 manifest 目录解析；
路径逃逸仍需确定性 preflight validator 拒绝。

气象变量尤其要登记统计语义：瞬时值、时间平均、时间累计或预报时效。辐射和降雨常是累计量，不按产品说明解码会造成量级错误。

## 4. 空间与时间尺度匹配

公开的全球 DEM、再分析和卫星降雨只提供背景与初始条件。街区细网格值来自模型下尺度，不是新增观测。每个输出应保存 `forcing_native_resolution` 与 `model_grid_resolution`，并在图例中避免把插值后的细网格视觉效果误解为观测精度。

优先流程：公开数据完成全球可复现 MVP → 引入本地建筑/LiDAR 提升几何 → 引入本地气象和雨量计校准边界 → 引入独立温度/蒸发观测验证。

## 5. 缺测和冲突

- 原始资产只读保存；修复/插值生成新资产；
- 关键高度或气象强迫缺失时优先失败或分支场景，不用常数偷偷填补；
- 同一物理量的多源数据保留来源依赖，不能将再分析及其派生产品当作独立证据重复计数；
- 冲突源通过对照场景和敏感性分析传播到结果，不提前压成“唯一真值”；
- 产品升级后不得覆盖旧文件，应创建新版本并重新计算哈希。
