# 石牌建筑高度候选契约：3D-GloBFP 主路径与 GBA.Height 备选

## 1. 当前结论

石牌筛选框 EPSG:4326 [113.338, 23.128, 113.342, 23.132] 已精确定位到
3D-GloBFP grid_ID=2264。官方 2025 重发布中的单一文件是
2264_112.5_22.5_113.75_23.75_guangdongCN.zip：

- Figshare file id：54101540；
- bytes：279,684,592；
- 官方 MD5：00f97cf17bb6f4276a9ade92d9df0e6c；
- 本地 SHA-256：8f5f15004af1c1e281435f128cca02b5f14782449f9e0982966464c03185e976。

源归档已冻结并通过 bytes、MD5、SHA-256 与 5 个安全 Shapefile 成员检查。它是
**约 2020 年、XGBoost 基于多源 EO 和 footprint 形态得到的模型估计**，不是现场测量、
BIM、LiDAR 或测绘高度。当前只获得了可追溯的候选源；不等于 65 个 Overture footprint
已经获得可用高度，更不等于三维体素或真实微气候仿真已经解锁。

机器契约为：

- schemas/building_height_candidate.schema.json
- data/candidates/shipai_building_height_candidate.json
- 计划 AOI 裁剪：data/candidates/shipai_3d_globfp_aoi_source_footprints.geojson
- 计划匹配报告：data/candidates/shipai_3d_globfp_overture_height_matches.json

候选对象的 execution_eligibility 固定为 BLOCKED_CANDIDATE_ONLY。即使匹配 QC 完成，
状态也只能成为 MATCH_QC_COMPLETE_SIMULATION_BLOCKED；本对象不得原地提升为仿真资产。

## 2. 官方证据链

| 层级 | 官方记录 | 本地指纹 | 作用 |
|---|---|---|---|
| 重发布目录 | [Zenodo 15487037](https://doi.org/10.5281/zenodo.15487037) | zenodo JSON，7,122 bytes，SHA 01164e…5959 | 年份、方法、许可、world grid 与分包链接 |
| 世界格网 | world_grid.zip | 78,687 bytes，SHA c8a604…6051 | WGS84 world_grid 将 AOI 精确映射到 2264 |
| Part IX | [Figshare 28904453 v4](https://doi.org/10.6084/m9.figshare.28904453.v4) | Figshare JSON，100,730 bytes，SHA 955785…e079 | file id、文件名、bytes、MD5、CC BY 4.0 |
| 单瓦片 | [file 54101540](https://ndownloader.figshare.com/files/54101540) | 279,684,592 bytes，SHA 8f5f15…e976 | 冻结的原始 Shapefile ZIP |
| 方法与误差 | [ESSD 论文](https://doi.org/10.5194/essd-16-5357-2024) | DOI/引用写入契约 | 模型来源、2020、33 分区验证及局限 |

world grid 的只读解析结果为 grid_ID=2264，tile bbox 为
[112.5, 22.5, 113.75, 23.75]，完整包含 pilot bbox。

源 ZIP 含 shp、shx、dbf、prj、cpg 五个平面成员；PRJ 是 WGS84，DBF 有
Height N(24,15) 与 id N(24,15)，共 3,671,859 条。抽查显示 id 可以为 null，所以
adapter 必须用“冻结归档内的 source record index”作为稳定候选标识，不能假设原始 id
总是存在。

## 3. 空间与垂直语义

3D-GloBFP 此发布是**单栋建筑矢量 footprint + Height 属性**，不是规则栅格：

- 源几何 CRS 为 EPSG:4326；面积、距离、IoU 必须投影到 EPSG:32649 后计算；
- 矢量产品没有统一“3 m 水平分辨率”，不得沿用 GBA.Height 的 3 m 栅格描述；
- Height 单位为 m，契约只称其为 MODEL_ESTIMATED_RELATIVE_BUILDING_HEIGHT；
- release/论文没有明确 roof statistic 或垂直 datum，因此写成
  VERTICAL_REFERENCE_NOT_EXPLICIT_IN_RELEASE、vertical_datum=null；
- 它不是绝对高程，不得与 DEM 直接相加为“观测屋顶高程”；
- 从矢量高度生成 voxel 是后续派生步骤，必须另存 extrusion 参数、工作 CRS、网格分辨率、
  几何修复记录和新 SHA-256。

## 4. 只读 AOI 与匹配审计

冻结源在 AOI 内有 115 个 polygon，Height 均为有限正值：minimum 8.295392 m、
median 30.347092 m、mean 38.149738 m、maximum 91.996692 m。这只是候选数据描述统计，
不是实测分布或科学校准。全瓦片扫描另发现 9 个非正 Height（无 null），均不在当前 AOI；
因此 AOI 内 completeness=1.0 只描述本筛选框，不能写成“全瓦片高度质量完美”。

与 65 个 Overture footprint 在 EPSG:32649 中比较：

| 筛选口径 | Overture 目标数 |
|---|---:|
| 任意相交 | 62 |
| best IoU ≥ 0.50 | 20 |
| best IoU ≥ 0.75 | 17 |
| target-area coverage ≥ 0.50 | 31 |
| target-area coverage ≥ 0.90 | 22 |
| 无相交 | 3 |

“任意相交”不能作为高度赋值。主候选口径暂定 best IoU ≥ 0.50，并必须同时：

1. 为每个 Overture 目标保留 best IoU、target-area coverage 与 source record index；
2. 做全局一对一冲突检查，显式标记一对多、多对一、低阈值和无匹配；
3. 输出 0.50/0.75 IoU 与 0.50/0.90 coverage 的阈值敏感性；
4. 不写回原始 Overture GeoJSON，不对 unmatched/ambiguous 对象补常数；
5. 将 0.50 标为 SCREENING_ONLY_NOT_SCIENTIFICALLY_VALIDATED。

AOI GeoJSON 是可视化/审计用的裁剪产物；匹配计算先用 bbox 选择 source/target 候选，但
在 EPSG:32649 中使用双方**完整几何**计算 IoU 和 coverage，不能只裁 source 后与完整
target 比较而制造边界偏差。

只有 20/65 达到 best IoU ≥ 0.50，候选覆盖不足以解除真实仿真门槛。该阈值是工程筛选
口径，不是已校准的实体同一性判据。

## 5. 不确定性边界

论文报告 33 个分区模型的交叉验证 R²=0.66–0.96、RMSE=1.9–14.6 m；中国比较为
R=0.67、RMSE=13.17 m，并指出低层建筑易高估、高层建筑易低估。这些数字只作为区域
先验和风险提示，不能作为单栋误差条、不能证明石牌准确度、不能把 2020 候选解释为 2026
建筑状态，也不能替代石牌 BIM、LiDAR、测绘或分层抽样验证。

未来校验应按低/中/高层、footprint 面积、密度和形态分层，并报告 bias、MAE、RMSE、
覆盖率和异常比例；接受阈值必须由使用目的与本地证据决定。

## 6. CC BY 4.0 与 ODbL

3D-GloBFP 重发布标为 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)：
允许共享和改编，包括商业用途，但必须署名、链接许可并说明修改。契约冻结最低署名：

> 3D-GloBFP height candidate © Che et al., licensed CC BY 4.0; dataset DOI
> 10.5281/zenodo.15487037.

AOI 裁剪、标识符派生、几何匹配及后续处理都必须说明为项目所做修改。

Overture Buildings 按 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 使用。
把 CC BY 高度关联到 ODbL footprint 不再有 BY-NC 主路径冲突，但仍可能涉及归因、
Derivative Database、Produced Work 与公开再发布义务。当前固定为
HUMAN_LICENSE_REVIEW_REQUIRED 和 public_redistribution=BLOCKED_PENDING_REVIEW。
这不是法律意见；公开或商业分发组合数据库前必须形成可引用的人工审查记录。

## 7. GBA.Height 备选

[GlobalBuildingAtlas](https://github.com/zhu-xlab/GlobalBuildingAtlas) 的 GBA.Height 是
PlanetScope 推断的 3 m × 3 m raster height map，官方
[mediaTUM release](https://mediatum.ub.tum.de/1782307) 使用 CC BY-NC 4.0。官方说明应借助
height_tif.geojson / height_zip.geojson 识别瓦片，并禁止自动化 web viewer/WFS 或批量抽取。

本轮没有自动化 viewer/WFS，也没有下载约 97,955,277,662 bytes 的父归档；未取得可核验的
石牌子瓦片。因此机器门槛保持 NOT_ACQUIRED_BLOCKED、商业用途禁止（无另行许可）、
与 Overture 组合需人工审查、公开再发布阻断。GBA 的 3 m raster 与 3D-GloBFP vector
不得混为同一分辨率或同一垂直产品。

## 8. 最小适配路线

1. 核验 source、metadata、world-grid 的 path、bytes、SHA-256 和官方 MD5。
2. 安全解包到受控 staging；拒绝绝对路径、父目录、软链接、重复成员和非预期扩展名。
3. 验证 DBF/SHX/SHP 数量、有限值、WGS84 PRJ、geometry validity 与 Height 单位。
4. 按 AOI 选择候选并另写审计用裁剪 GeoJSON，冻结 bytes、SHA-256 和 feature count。
5. 将双方完整 footprint 投影到 EPSG:32649，生成一对一候选与阈值敏感性报告。
6. 保持 silent_imputation=false、writeback_to_target=false。
7. 许可复核、本地验证和覆盖门槛完成后另建 promoted asset；禁止让本候选直接成为 runtime。

当前允许 schema、metadata、integrity、受控解包、AOI clip、候选匹配、描述统计和
fail-closed 报告。禁止把 ML 高度称为实测、用任意相交赋值、静默补齐 65 栋、写回
Overture、把 vector 称为 3 m raster，或解除 voxelization/simulation gate。
