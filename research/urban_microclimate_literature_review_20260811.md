# 城市三维微气候动态模拟：文献、系统、数据与创新边界

更新日期：2026-08-12
范围：城市冠层（urban canopy）、三维体素/有限体积离散、建筑—地形—大气—云—降雨—地表水热耦合，以及温度与蒸发/蒸散在分钟—小时—天尺度的动态模拟。
证据说明：本报告完成一手论文、官方模型文档、官方数据目录与代码仓库的桌面调研；未复现实验、未运行 PALM/ENVI-met/WRF，也不把软件功能清单当作目标城市的精度证明。

## 1. 先给结论

这个方向**已经有大量研究和可运行系统**，但尚未发现一个“开箱即用”的系统能同时满足以下全部要求：全球或跨城市开放数据自动导入、建筑解析三维语义体素、地形—建筑—植被—土壤—大气—云—雨在线耦合、温度与蒸发/蒸散守恒输出、分钟到天多尺度运行、Python 工程接口、服务器化和完整不确定性/证据审计。

最接近的现有组合是：

1. [VoxCity](https://github.com/kunifujiwara/VoxCity) 负责开放地理数据集成、语义三维体素城市和向 ENVI-met 等系统导出；
2. [PALM](https://docs.palm-model.org/25.04-rc.1/) 负责建筑解析或冠层参数化的大气、辐射、地表、植被，并提供云微物理/降水模块；
3. [SUEWS/SuPy](https://docs.suews.io/latest/) 提供可由 Python 调用的城市能量—水量平衡和蒸散基线；
4. ENVI-met 提供商业化程度较高的建筑—土壤—植被—空气三维微气候模拟；
5. WRF-Urban、SURFEX-TEB 等负责城市—区域天气尺度；FNO/Local-FNO 等代理模型负责加速特定三维场。

因此，项目的合理研究命题不是“第一次把城市切成三维格子”或“第一次耦合温度和蒸发”，而是构建一个**可追溯、守恒、分层多保真、能把公开数据与不同求解器连接起来的城市水—热动态体素框架**，并用严格基线证明该组合在哪些条件下比现有管线更准确、更快或更易迁移。

## 2. 需要先把问题定义清楚

### 2.1 “温度”至少有四种

- 近地空气温度 $T_a$：如 2 m 高度或行人层空气温度，是天气站最容易验证的量；
- 地表温度 $T_s$：道路、屋顶、墙面、土壤或植被表皮温度，可与 Landsat/ECOSTRESS 热红外对照，但不等于空气温度；
- 平均辐射温度 $T_{mrt}$：人体热舒适的关键量，需要三维短波/长波辐射；
- 建筑围护结构/室内温度：属于建筑热模型，边界与城市空气耦合。

建议项目的主指标明确为“行人层空气温度 $T_a$”，同时把 $T_s$ 和 $T_{mrt}$ 作为诊断量。否则不同论文和数据源中的“温度”不可直接比较。

### 2.2 “蒸发”与“蒸散”不能混用

- 蒸发（evaporation）：水面、湿润铺装、屋顶截留水和土壤表面的水汽通量；
- 蒸腾（transpiration）：植物通过气孔释放水汽；
- 蒸散（evapotranspiration, ET）：蒸发与蒸腾之和。

瞬时通量可用 $\mathrm{kg\,m^{-2}\,s^{-1}}$ 或潜热通量 $LE\,(\mathrm{W\,m^{-2}})$；时间累计用 mm。推荐第二个主指标定义为网格/分区 ET，并同时保存 `evap_soil`、`evap_interception`、`evap_water`、`transpiration` 四个分量，避免用一个总量掩盖水量错误。

### 2.3 分钟、小时和天不是三套任意时间步

风、热和水汽输运的内部时间步受 CFL 条件和过程稳定性限制，通常为秒级或更小；“分钟/小时/天级”应是输出与守恒聚合层：

`内部秒级积分 → 1 min 快照/统计 → 1 h 能量与水量汇总 → 1 d 累积 ET、极值与昼夜循环`

不能把稳定的日均气象强迫直接当成逐日跳步的三维流体模拟。较长时段应使用多保真嵌套、代表日、降阶/代理或粗粒度冠层模型。

## 3. 领域地图

| 层 | 主要问题 | 典型方法/系统 | 本项目位置 |
|---|---|---|---|
| 城市几何与语义 | 建筑、地形、树木、地表材料如何进入网格 | CityGML/3D Tiles、OSM、VoxCity、PALM static driver | 自动采集、版本化、体素化、语义与不确定性 |
| 城市冠层参数化 | 不解析单栋建筑时如何给大气提供城市通量 | WRF-UCM/BEP-BEM、TEB、PALM-SLUrb、SUEWS | 全城粗网格或长期运行基线 |
| 建筑解析微气候 | 街谷风、浮力、遮阴、辐射与表面传热 | PALM-4U、ENVI-met、OpenFOAM/urbanMicroclimateFoam、CityFFD | 试点街区高保真层 |
| 城市水文与蒸散 | 降雨截留、土壤水、灌溉、径流、ET | SUEWS/SuPy、TEB、PALM-LSM/SLUrb、ENVI-met | 第二主指标及水量守恒主线 |
| 云与降雨 | 云辐射、凝结、雨滴、落地雨量 | WRF、PALM cloud microphysics、外部雷达/卫星强迫 | 先“外部强迫”，后“显式云微物理” |
| 多尺度耦合 | 区域天气如何驱动街区，分钟如何汇总到天 | WRF→PALM 嵌套、PALM 自嵌套、冠层/LES 混合 | 分层网格、时间窗、边界契约 |
| 快速代理 | 如何将高保真结果用于实时/交互 | FNO、Local-FNO、降阶模型 | 必须有物理真值、守恒残差和分布外告警 |
| 观测与验证 | 如何证明温度/ET/降雨可信 | 气象站、通量塔、热红外、雨量计、遥感 | 多源时空配准、指标分解与证据索引 |

## 4. 现有系统对比

| 系统 | 空间表达 | 温度 | 蒸发/ET | 云/雨 | 时间与部署 | 与设想的重叠和缺口 |
|---|---|---|---|---|---|---|
| [PALM 6/24+](https://docs.palm-model.org/25.04-rc.1/) | 建筑解析笛卡尔网格；也有 SLUrb 粗网格冠层 | 空气、表面、建筑/室内相关量 | 土地表面、植被、湿过程和潜热 | 有云微物理与降水模块；具体模块组合须查版本兼容性 | 秒级内部积分，HPC 并行，GPL | 物理覆盖最接近；数据准备重、计算昂贵，不能假设所有模块可同时启用 |
| [ENVI-met](https://model.envi-met.com/hg2e/doku.php?id=intro%3Amodelconept) | 0.5–10 m 典型三维规则网格，建筑/土壤/植被 | 空气、表面、墙体、热舒适 | 植物蒸散、土壤/绿屋顶水热 | 可用气象/云雨边界；不是面向天气尺度显式云微物理的主系统 | 官方称典型 1–5 s、24–48 h；部分能力需许可 | “整体三维微气候”已有成熟产品；跨城市开放自动化、长期/HPC 与开放复现受限 |
| [SUEWS/SuPy](https://docs.suews.io/latest/) | 邻里尺度七类表面，不解析三维建筑流场 | 能量平衡与诊断气象 | 强项：截留、土壤水、灌溉、径流与 ET | 降雨作外部强迫，无显式云演化 | Python 接口、计算轻、适合小时—多年 | 是水热守恒与 Python MVP 的最佳基线；缺少建筑解析三维流场 |
| WRF-Urban/BEP-BEM | 中尺度网格 + 单/多层城市冠层 | 城市—区域空气/表面温度 | 取决于陆面/植被方案 | 完整天气模式含云和降水参数化 | 区域预报/HPC，通常不解析单栋 | 可给边界和城市—区域反馈；不宜替代 1 m 街区微气候 |
| SURFEX-TEB | 城市瓦片、街谷能量平衡 | 屋顶/墙/路及冠层状态 | 湿过程由版本与耦合配置决定 | 依赖主大气系统 | 研究/业务气象耦合 | 冠层能量平衡的成熟先例；不等于三维体素求解 |
| [VoxCity](https://github.com/kunifujiwara/VoxCity) | 开放数据→语义三维体素城市 | 通过导出模拟器计算 | 通过导出模拟器计算 | 无统一求解器 | 开源 Python 数据/几何框架 | 几何与数据管线高度重叠；其本身不解决完整多场闭环 |
| urbanMicroclimateFoam / OpenFOAM | 非结构/有限体积、建筑解析多区域 | 风、热、辐射与固体传导等 | 取决于具体求解器扩展 | 非原生完整天气云雨系统 | 开源 CFD，配置与算力要求高 | 适合验证局部耦合；很难直接做全城多日 |
| CityFFD + FNO/Local-FNO | 规则三维场 + 神经算子 | FNO 早期以风为主，Local-FNO 扩到风温 | 不是论文主输出 | 无完整云雨闭环 | GPU 推理可近实时 | 已覆盖“三维动态温度加速”；ET、守恒、跨城泛化仍是缺口 |
| Wagner CA (2015) | 0.15 m 三维立方 CA | 人为热与温差传播 | 无 | 无 | 局部规则，面向快速计算 | 已覆盖三维 CA 温度和 Agent 交通热耦合；没有动量方程与水循环 |
| Wurzer Web-CA (2020) | OSM 三维城市 + 像元/体素 CA | 热岛近似与情景差异 | 无完整 ET | 无 | Web 交互、政策情景 | 已覆盖 Web/终端、三维 CA、绿化编辑与政策决策支持 |
| Leskovar 3D CA + AI (2026) | 50×50×20 m 人工街区、五类元胞 | 八层局地规则推进 30 天温度 | 无 | 无 | Python，LLM 辅助开发 | 与“三维 CA + Python + AI + 动态温度”高度重叠；仅初步人工场景 |
| [ForEdgeClim](https://github.com/qforestlab/ForEdgeClim) | 1 m 级三维森林体素，有限差分/有限体积 | 过程式温度 | 植被微气候过程但非城市 ET 系统 | 无城市云雨系统 | 开源 R，试点尺度 | 证明“体素+过程微气候”已有先例；领域是森林，不含城市建筑解析流动 |
| [UWG](https://urbanmicroclimate.scripts.mit.edu/uwg.php) | 农村、边界层、城市冠层、建筑能耗四模块 | 生成城市化天气序列 | 不是三维 ET 模型 | 天气文件/强迫路线 | 计算轻，便于建筑能耗 | 适合城市天气修正，不回答三维街区流场 |

### 最接近工作重叠判断

- **VoxCity**：与“开放数据自动收集 + 房屋离散 + 三维体素 + 环境模拟出口”强重叠；几何底座不新。
- **PALM/PALM-4U**：与“建筑—地表—大气—植被—辐射多场在线耦合”强重叠；多场本身不新。
- **PALM-SLUrb/SUEWS**：与“温度 + 蒸散 + 降雨截留 + 多时间尺度”强重叠；水热状态方程和冠层简化不新。
- **FNO/Local-FNO**：与“三维动态、分钟内更新、实时加速、温度场”强重叠；代理加速不新。
- **Wagner et al. (2015)**：与“三维 CA、城市人为热、微观 Agent 交通热耦合”直接重叠；[原文](https://doi.org/10.1016/j.procs.2015.05.480)。
- **Wurzer et al. (2020)**：与“Web 三维城市、可编辑体素/像元、热岛缓解情景和政策支持”直接重叠；[原文](https://doi.org/10.2478/sjce-2020-0010)。
- **Leskovar (2026)**：与“三维 CA、Python、AI 辅助开发、30 天温度循环”高度重叠；[原文](https://doi.org/10.18690/um.fov.5.2026.8)。
- **尚未被单项完全覆盖的组合**：带数据血缘的全球语义体素、守恒水热闭环、外部云雨观测/天气边界与局地表面反馈、多保真求解器契约、跨尺度误差传播、服务器审计和两个明确指标的共同基准。

## 5. “三维元胞自动机”应该怎样定位

严格说，城市微气候主流仍是有限体积（Finite Volume Method, FVM）、有限差分、LES/RANS、格子玻尔兹曼或冠层参数化；但 **CA 城市热模拟并非空白**。Wagner 等（2015）已用 0.15 m 三维 CA 计算人为热传播，Wurzer 等（2020）把 CA 嵌入 Web 三维城市政策工具，Leskovar（2026）又实现了 AI 辅助生成的 Python 三维 CA 城市传热原型。因此“三维 CA 温度”明确不能作为创新点。

规则体素网格只是**状态容器**；局部更新规则是否科学取决于守恒和数值稳定性。若继续用“元胞自动机”命名，建议定义为“守恒多场体素自动机（conservative multi-field voxel automaton）”：

$$
\frac{\Delta (\rho \phi)_i}{\Delta t}
= -\frac{1}{V_i}\sum_{f\in\partial i} F_{\phi,f}A_f + S_{\phi,i},
$$

其中 $\phi$ 可为能量、水汽或液态水，面通量 $F_{\phi,f}$ 在相邻元胞之间符号相反，源项 $S$ 明确对应辐射、相变、降雨、蒸发、人为热等。这样，本质接近结构网格有限体积，而不是任意 if-then 规则。

推荐的元胞/面语义：

- 空气元胞：$T, q_v, \mathbf{u}, p$；
- 云/雨相：$q_c, q_r$（后期再加入；MVP 用外部云量与降雨强迫）；
- 固体元胞：材料、热容、导热率、反照率、发射率；
- 土壤元胞：温度、含水率、饱和度、水力参数；
- 植被元胞：LAI/LAD、气孔导度、截留水；
- 元胞面：动量、显热、潜热、短波/长波与液态水通量。

首版不要同时自研三维风、云微物理、辐射、土壤水和植物生理。建议以成熟模型为高保真参照，逐个守恒模块替换，并设置能量/水量残差门槛。

## 6. 数据源与时间分辨率

| 数据层 | 推荐主来源 | 分辨率/频率与用途 | 关键限制 |
|---|---|---|---|
| 建筑轮廓/高度 | [OSM Buildings](https://wiki.openstreetmap.org/wiki/Buildings)、[Microsoft Global Building Footprints](https://github.com/microsoft/GlobalMLBuildingFootprints)、[3D-GloBFP 论文](https://doi.org/10.5194/essd-16-5357-2024)、[亚洲数据 Zenodo](https://doi.org/10.5281/zenodo.11397014)、[Figshare 分片](https://figshare.com/articles/dataset/3D-GloBFP_the_first_global_three-dimensional_building_footprint_dataset_PART_grid_ID_2000-2299_/28904453)、[Google Open Buildings 2.5D Temporal](https://sites.research.google/gr/open-buildings/temporal/)、[GlobalBuildingAtlas](https://mediatum.ub.tum.de/1520883?show_id=1782307) | 从矢量轮廓/ML 估计高度构造 LoD1 体块；3D-GloBFP 是约 2020 年单体建筑尺度产品 | 轮廓来源、覆盖、时相、高度和许可不同；全球/区域精度不等于石牌本地精度，必须按城市抽样核验，不能盲拼 |
| 地形 | [Copernicus DEM GLO-30/90](https://documentation.dataspace.copernicus.eu/Data/Others/CCM.html?q=COP-DEM_GLO-30-DGED) | 全球 30/90 m DSM；作为区域地形或城市底板 | 30 m 不能替代街区 LiDAR；DSM 含建筑/植被影响，需避免与建筑重复叠加 |
| 地表覆盖/植被 | [Dynamic World](https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_DYNAMICWORLD_V1)、Sentinel-2、地方树木清单 | 10 m、近实时分类概率；用于地表材料先验、植被/水体 | 单景分类受云、阴影与高反射地表影响；树高/LAD 仍需其他数据 |
| 区域气象边界 | [ERA5](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels?tab=overview)、[ERA5-Land](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land-timeseries?tab=overview)、本地自动站 | ERA5/ERA5-Land 小时强迫；站点用于分钟/小时校准 | 再分析是模型—观测融合，不是街区真值；网格远粗于建筑 |
| 云 | [JMA Himawari-8/9](https://www.data.jma.go.jp/mscweb/en/himawari89/space_segment/spsg_ahi.html)、Meteosat/GOES 对应区域产品 | 葵花全圆盘 10 min，区域扫描可 2.5 min；用于云辐射/云量边界 | 像元约 0.5–2 km 且为柱状遥感；不是街谷内三维云状态 |
| 降雨 | 本地雨量计/雷达、[NASA GPM IMERG](https://gpm.nasa.gov/data/imerg) | IMERG 0.1°、半小时；用于区域降雨边界、事件筛选 | 城市强对流和地形雨需地面校正；卫星不能提供建筑尺度雨量 |
| 地表温度 | [Landsat Collection 2 ST](https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature)、[ECOSTRESS V2](https://cmr.earthdata.nasa.gov/search/site/collections/directory/LPCLOUD/gov.nasa.eosdis) | Landsat 30 m 产品；ECOSTRESS 约 70 m、非固定过境时刻 | 热红外受云影响；$T_s$ 不是 2 m $T_a$，过境时间稀疏 |
| 蒸散 | [ECOSTRESS ET](https://www.earthdata.nasa.gov/data/instruments/ecostress/resources)、[MOD16 C6.1 指南](https://www.earthdata.nasa.gov/s3fs-public/2025-04/MOD16_User_Guide_V61.pdf) | ECOSTRESS 约 70 m 瞬时/日间 ET；MOD16 500 m、8 日/年 | 都是反演/模型产品而非直接量测；城市复杂表面需通量塔或水量平衡辅助验证 |
| 土壤 | SoilGrids、地方土壤/灌溉资料、ERA5-Land 土壤水 | 提供土壤层初值和先验 | 全球土壤数据远粗于街区；灌溉和铺装下土壤是主要未知量 |

### 推荐数据优先级

1. **试点城市本地数据优先**：建筑 LoD1/2、DEM/LiDAR、气象站、雨量计、树木与材料调查；
2. 缺口再用 OSM/Microsoft/Google/Copernicus/Sentinel；
3. ERA5-Land、IMERG、Himawari 用作边界/先验，不冒充 1 m 真值；
4. 每个输入保存来源 URL、版本、时间范围、许可、下载时间、空间参考、单位、哈希和填补标志。

### 6.1 3D-GloBFP 只能作为建筑高度候选

[Che et al. (2024)](https://doi.org/10.5194/essd-16-5357-2024) 用多源遥感、建筑形态特征和 XGBoost，在 33 个子区域分别建立高度估计模型，产品对应约 2020 年。作者报告的 33 区 $R^2$ 为 0.66–0.96、RMSE 为 1.9–14.6 m；中国范围比较报告的是 $R=0.67$（不是 $R^2$）和 RMSE 13.17 m。论文还明确指出，高层建筑比低层建筑不确定性更大，粗分辨率 DSM/夜间灯光、材料和 Sentinel 侧视几何都会影响估计。

对石牌试点，这些数字只支持把 3D-GloBFP 列为 ML 派生的候选高度源，不能称为本地校准。当前项目对 grid 2264 与 Overture 轮廓的离线 QC 中，65 个目标轮廓只有 20 个达到 best IoU ≥ 0.50；**20/65 是本项目的几何匹配工程结果，不是论文结果、不是高度精度、也不是观测覆盖率。** 通过 IoU 阈值的候选仍需本地实测/LiDAR/规划高度校验，并应进入不确定性情景，而不是自动写回体素或解除真实仿真门槛。论文与项目边界详见[同名中文笔记](../reference/Che_3D_GloBFP_2024.md)。

## 7. 建议的多场耦合结构

### 7.1 首个可验证闭环

`短长波辐射 → 表面/墙体/土壤能量 → 空气显热与浮力 → 湿度输运 → 截留/土壤水 → 蒸发/蒸腾 → 潜热反馈温度`

降雨作为时变边界进入截留、入渗、积水与径流；云量先作为短波直散分解和长波天空辐射边界。这样已经能回答“雨后城市降温和 ET 的分钟—天响应”，且验证路径清晰。

### 7.2 第二阶段再加入的过程

- 建筑室内—围护结构—室外双向传热与空调废热；
- 三维植被冠层 LAD、气孔与水分胁迫；
- 城市排水和地表积水；
- WRF/PALM 嵌套的边界层反馈；
- 仅在科学问题确实需要时启用显式云微物理。

### 7.3 不应在 MVP 混为一体的尺度

局地云形成尺度、卫星云像元、区域天气网格和 1 m 建筑体素差异巨大。MVP 应把“云层数据”定义为外部辐射边界，把“降雨量”定义为网格化地表通量；不要声称 1 m 元胞直接从城市形态生成可信云和降雨。

## 8. 可检验的创新边界

### 已有，不能单独当创新

- 城市建筑三维网格/体素化；
- 用三维 CA 传播城市温度/人为热；
- 将三维 CA 放入 Web 终端供用户修改绿化情景；
- 用 LLM/AI 辅助生成 Python 三维 CA 传热代码；
- 风—温—辐射—建筑/植被/土壤的多场耦合；
- 城市能量与水量平衡、蒸发/蒸散；
- WRF/PALM 等云雨与城市地表模块；
- Python 调用城市模型；
- 用神经算子实时预测三维风温场；
- 使用开放建筑、DEM、再分析与遥感数据。

### 有希望，但必须用实验支持

1. **语义守恒体素契约**：把建筑/地形/植被/土壤和各求解器的状态、面通量、单位、掩膜映射到统一数据契约，并量化体素化误差；
2. **多保真动态切换**：同一场景在 SUEWS/SLUrb 的长期粗层和 PALM/CFD 的短期细层间切换，证明通量边界与日累计不漂移；
3. **雨后水—热响应基准**：围绕降雨截留—土壤水—ET—温度建立分钟到天的开放基准，比单纯晴天热岛更聚焦；
4. **观测约束的云雨边界**：把 Himawari 云、IMERG/雷达雨、本地站与三维城市模型做时间同步和不确定性传播，而不是把卫星值直接下采样；
5. **可审计服务器管线**：数据版本、配置哈希、随机种子、求解器版本、守恒残差、失败原因和证据索引随每次运行保存；
6. **温度—ET 联合代理**：在能量/水量守恒约束下做代理加速，并报告分布外城市与极端天气的失效边界。

建议论文主张写成：“提出并验证一种面向城市雨后水—热过程的多保真语义体素耦合与审计框架”，而不是“提出全球首个三维城市微气候模拟器”。

## 9. 建议的研究问题和评价

### RQ1：语义体素化损失多少信息？

比较不同分辨率（例如 1/2/5/10 m）下建筑体积、迎风面积、天空可视因子、树冠体积和材料面积误差；报告内存/时间增长。

### RQ2：水—热闭环是否守恒？

报告能量残差 $R_E$ 与水量残差 $R_W$，同时检查雨量、截留、入渗、径流、储量变化与 ET 的闭合；不能只给温度 RMSE。

### RQ3：多尺度结果是否一致？

用相同强迫比较 SuPy/SUEWS、PALM-SLUrb、建筑解析层和自研体素层的小时均值、日累计及峰值时刻。模型间一致不是绝对真值，但能暴露定义/单位/边界问题。

### RQ4：观测验证能否跨晴天和雨后？

- $T_a$：MAE/RMSE/偏差、昼夜振幅、峰值时刻；
- $T_s$：按道路/屋顶/植被分层，与热红外过境对照；
- ET/$LE$：通量塔或涡度相关优先，遥感仅作空间/事件辅助；
- 降雨：雨量计/雷达优先，IMERG 作区域背景；
- 事件：晴热、灌溉、短历时降雨、雨后 24–72 h 恢复。

### RQ5：服务器化带来什么科学价值？

不是“能部署”本身，而是能否让相同输入和版本得到可重复输出，能否缓存静态几何、断点续跑、隔离任务、追踪数据许可，并拒绝把预检/代理结果标为高保真仿真。

## 10. 数值敏感性 ≠ 科学验证

这一边界对当前简化 voxel 原型尤其重要。[Oberkampf 与 Trucano](https://doi.org/10.2172/793406)把代码验证、具体解的数值误差评估和与真实实验对照的模型验证分开；[Celik et al.](https://doi.org/10.1115/1.2960953)给出基于 Richardson 外推的离散不确定度/GCI 报告程序；[COST 732](https://www.cost.eu/publication/model-evaluation-guidance-and-protocol-document/)则强调城市微尺度模型应先声明用途和适用域，再围绕合适数据开展模型评价。这三层不能合并成一句“验证通过”。

| 证据层 | 回答的问题 | 当前原型可以做什么 | 不能推出什么 |
|---|---|---|---|
| 代码验证 | 更新规则是否按设计实现 | 制造/解析基准、零强迫不变性、共享面通量成对抵消、雨水账本单元测试 | 规则代表真实城市物理 |
| 解验证/敏感性 | 给定离散计算受 $h$、$\Delta t$ 和容差影响多大 | 固定物理域、强迫与参数，分别做空间和时间步细化；比较温度、蒸发、峰值时刻和账本残差 | 与观测一致，或已经进入 Richardson 渐近区 |
| 守恒审计 | 数值账本是否闭合 | 每步及分钟/小时/日累计能量、水量绝对/相对残差；闭域内部通量净和 | 辐射、蒸发系数、边界和缺失过程正确 |
| 模型验证 | 目标用途下是否与现实一致 | 冻结参数后，用未参与校准的站点/时段对照同高度温度与同支持尺度的 $LE$/ET，并传播测量不确定性 | 所有城市、天气和尺度都有效 |

### 10.1 当前原型的最小敏感性设计

1. **空间细化**：至少三层系统性分辨率，保持相同物理域、强迫、参数和输出支持尺度。Celik 等建议三组显著不同网格，经验上细化比宜大于 1.3；但这是进入 GCI 分析的起点，不是自动合格线。
2. **时间细化**：固定空间网格，再用至少三层内部时间步；分钟、小时、天是输出/守恒聚合窗口，不能替代内部 $\Delta t$ 测试。显式原型还应记录 CFL/扩散限制和实际子步数。
3. **量必须逐项检查**：行人层空气温度均值/极值、地表温度、瞬时蒸发率、累计蒸发、峰值时刻、能量与水量残差可能以不同速度变化。不能用一个域均温代表全部收敛。
4. **比较必须同尺度**：细网格结果要先聚合到共同空间/时间支持再比较；否则差异同时混入“更细观察尺度”和“数值误差”。
5. **先单因素、后交叉复核**：先分别固定 $\Delta t$ 或 $h$ 做敏感性，最后在最细两层做一次空间—时间交叉检查，避免把时间误差误认成空间误差。

### 10.2 何时不能报告 Richardson/GCI

经典 Richardson 外推依赖相同方程/参数、可比较的细化族、足够光滑的目标量、已知或经验观察到的收敛阶，以及主导误差项控制的渐近区。当前原型含建筑掩膜、湿/干切换、有限水库截断和阈值规则；网格细化还可能改变建筑体积、表面积和元胞类别。因此：

- 若三层结果非单调、观测阶异常、细化时物理语义改变，报告原值、相对变化和“未观察到渐近收敛”，不要给形式化 GCI；
- 只有在几何一致的嵌套构造、相同物理问题和目标量的渐近行为得到证据后，才计算 GCI；
- GCI 是离散不确定度，不是模型误差、观测误差或总预测区间。

### 10.3 LES 规范当前不适用

[Pope (2004)](https://doi.org/10.1088/1367-2630/6/1/035)指出 LES 统计量同时依赖湍流分辨尺度 $\Delta$ 与数值尺度 $h$，分辨率稳定也可能只是中间渐近状态。[Celik et al. (2005)](https://doi.org/10.1115/1.1990201)更明确把 LES 分辨质量称为验证指标，而不是准确模型的证明。当前 NumPy voxel 原型没有解析湍流、滤波宽度或亚格子能量分解，故不能套用 LES-IQ、能谱或“解析湍能比例”。这些要求只在 PALM/LES 真正接入后适用；届时还需结合 [AIJ 城市风 CFD 指南](https://www.aij.or.jp/%20jpn/publish/cfdguide/index_e.htm)的入口边界层、建筑附近网格、域尺寸和风洞/现场对照。

### 10.4 独立观测验证的最低边界

- 温度观测要与模型的变量、传感器高度、遮蔽和时间平均一致；地表温度不能代替 2 m 空气温度。
- 蒸发/蒸散优先用涡度相关潜热通量或可信水量平衡；遥感 ET 是反演/模型产品，只能作空间与事件辅助。
- 校准期/站点与评价期/站点必须分开。已有 [SUEWS 植被评价](https://doi.org/10.5194/gmd-15-3041-2022)在绝大多数站点使用独立评价时段（论文明确 AU-Gin 是资料不足的例外），把 5 min 模拟聚合到 30/60 min 观测支持，并在指标阈值中考虑通量测量不确定性；这比拿同一时段反复调参后报 RMSE 更接近可复用协议。
- 每个比较保留观测来源、QC、缺测处理、空间代表性、测量误差、模型—观测配准规则和未匹配样本。一次晴天拟合不能外推到降雨/雨后恢复。

结论是：网格/时间步稳定、守恒闭合和单元测试可以把工程状态从“未知”推进到“数值行为有证据”；只有冻结后的独立观测比较，才能把科学状态从 `NOT_VALIDATED` 往前推进。

## 11. 推荐阅读顺序

1. [Wagner 2015](../reference/Wagner_CA_Anthropogenic_Heat_2015.md)、[Wurzer 2020](../reference/Wurzer_Web_3D_UHI_CA_2020.md)、[Leskovar 2026](../reference/Leskovar_3D_CA_AI_Urban_Heat_2026.md)：先划清三维 CA、Web 平台和 AI 辅助代码的已知边界；
2. [Toparlar et al. 2017](../reference/Toparlar_CFD_Urban_Microclimate_Review_2017.md)：理解 CFD 微气候的验证陷阱；
3. [SuPy/SUEWS 2019](../reference/SuPy_SUEWS_Python_2019.md) 与 [SUEWS 植被评价 2022](../reference/SUEWS_Vegetated_Areas_2022.md)：掌握能量—水量—ET 基线；
4. [PALM 6.0](../reference/PALM_Model_System_6_2020.md) 与 [PALM-SLUrb 2025](../reference/PALM_SLUrb_2025.md)：理解高保真和冠层参数化的分工；
5. [3D-GloBFP 2024](../reference/Che_3D_GloBFP_2024.md)、[PALM 地理输入](../reference/PALM_Geospatial_Input_2020.md) 与 [VoxCity](../reference/VoxCity_2025_arXiv.md)：区分 ML 建筑高度候选、静态驱动和数据—体素管线；
6. [FNO 2024](../reference/FNO_Real_Time_3D_Urban_Microclimate_2023_arXiv.md) 和 [Local-FNO 2025](../reference/Local_FNO_Multivariable_3D_Urban_Microclimate_2024_arXiv.md)：最后考虑加速，避免代理先于真值；
7. [Oberkampf & Trucano 2002](../reference/Oberkampf_Trucano_VV_CFD_2002.md)：先区分代码验证、解验证、校准和独立观测验证；
8. [Pope 2004](../reference/Pope_LES_Ten_Questions_2004.md)：仅为未来 LES 层理解分辨尺度依赖，不能套到当前 CA；
9. [ForEdgeClim 2026](../reference/ForEdgeClim_3D_Voxel_Microclimate_2026.md)：参考体素过程、敏感性和校准组织方式。

完整 PDF、同名中文笔记、哈希和来源见 [`reference/manifest.csv`](../reference/manifest.csv)。

## 12. 建议的第一轮工程边界（不是已完成实验）

- 空间：一个 0.5–2 km² 试点街区，而非整座城市；
- 几何：VoxCity/OSM/本地建筑数据生成 5–10 m MVP 网格，再对重点区域细化；
- 强迫：本地站优先，ERA5-Land 补齐；云量/Himawari和雨量计/IMERG作为外部边界；
- 求解：SuPy/SUEWS 做小时—天基线，自研守恒体素只实现表面能量、水量和简化空气热湿输运；
- 输出：$T_a$、$T_s$、ET 分量、能量/水量残差，分钟输出与小时/日聚合；
- 验证：先做合成守恒试验，再做一个晴天和一个降雨事件；
- 高保真：PALM/ENVI-met/OpenFOAM 仅用于小域对照，不能在未运行前写成已验证结果；
- 服务端：每次运行保存 run ID、输入/配置哈希、版本、状态、失败原因和证据索引。

## 13. 调研限制

- 截止日期为 2026-08-12，官方开发版文档和软件兼容性会继续变化；
- 没有对所有商业 ENVI-met 功能、WRF/SURFEX 各版本组合做许可证级或源码级审计；
- 下载并配套中文笔记的 16 份论文/公开技术报告是代表性核心包，不是 PRISMA 式穷尽文献集合；
- 论文中的性能、误差和案例结果均为作者报告，本次未独立复现；
- “尚未发现完整统一系统”是基于本次检索的谨慎判断，不等于证明“没有人做”。

## 14. 主要一手入口

- PALM 论文：[系统 6.0](https://doi.org/10.5194/gmd-13-1335-2020)、[地理输入](https://doi.org/10.5194/gmd-13-5833-2020)、[SLUrb](https://doi.org/10.5194/gmd-18-5725-2025)
- SUEWS/SuPy：[SuPy 论文](https://doi.org/10.5194/gmd-12-2781-2019)、[植被评价](https://doi.org/10.5194/gmd-15-3041-2022)、[官方文档](https://docs.suews.io/latest/)
- 体素与代理：[VoxCity](https://doi.org/10.1016/j.compenvurbsys.2025.102366)、[FNO](https://doi.org/10.1016/j.buildenv.2023.111063)、[Local-FNO](https://doi.org/10.1016/j.buildenv.2025.112668)、[ForEdgeClim](https://doi.org/10.5194/gmd-19-4661-2026)
- CA 最邻近工作：[Wagner et al. 2015](https://doi.org/10.1016/j.procs.2015.05.480)、[Wurzer et al. 2020](https://doi.org/10.2478/sjce-2020-0010)、[Leskovar 2026](https://doi.org/10.18690/um.fov.5.2026.8)
- 建筑高度数据：[3D-GloBFP 论文](https://doi.org/10.5194/essd-16-5357-2024)、[亚洲数据 Zenodo](https://doi.org/10.5281/zenodo.11397014)、[grid 2000–2299 Figshare](https://figshare.com/articles/dataset/3D-GloBFP_the_first_global_three-dimensional_building_footprint_dataset_PART_grid_ID_2000-2299_/28904453)
- 数值验证：[Oberkampf & Trucano 公开报告](https://doi.org/10.2172/793406)、[Celik et al. GCI 程序](https://doi.org/10.1115/1.2960953)、[COST 732 模型评价协议](https://www.cost.eu/publication/model-evaluation-guidance-and-protocol-document/)、[Pope LES 方法论](https://doi.org/10.1088/1367-2630/6/1/035)、[AIJ 城市风 CFD 指南](https://www.aij.or.jp/%20jpn/publish/cfdguide/index_e.htm)
- 其他数据：[ERA5-Land](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land-timeseries?tab=overview)、[GPM IMERG](https://gpm.nasa.gov/data/imerg)、[Himawari](https://www.data.jma.go.jp/mscweb/en/himawari89/space_segment/spsg_ahi.html)、[Landsat ST](https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature)、[ECOSTRESS](https://cmr.earthdata.nasa.gov/search/site/collections/directory/LPCLOUD/gov.nasa.eosdis)、[Dynamic World](https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_DYNAMICWORLD_V1)
