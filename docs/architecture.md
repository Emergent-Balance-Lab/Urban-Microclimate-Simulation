# 系统架构与多场耦合

## 1. 总体分层

```text
数据源
  DEM / 建筑 / 土地覆盖 / 气象 / 云 / 降雨 / 本地观测
       ↓
资产 manifest 与只读预检
  URI / query / release / license / bbox / local bytes + SHA-256
       ↓
DataAdapter 与 NormalizedPilotBundle
  原值保留 / 单位公式 / 跨时间尺度 QC / 空间支持域 / admission gate
       ↓
摄取与规范化
  CRS、单位、时间轴、质量控制、来源与哈希
       ↓
三维场景编译
  地表与建筑体素化、表面提取、材料映射、边界面
       ↓
确定性求解内核
  辐射 → 降雨/截留 → 风 → 热湿输运 → 表面能量与蒸发 → 状态提交
       ↓
聚合与证据
  分钟快照 / 小时统计 / 日统计 / 守恒与稳定性诊断
       ↓
服务层
  CLI / REST / 任务队列 / 对象存储 / 只读前端
```

LLM 或智能 Agent 可用于整理文献、生成受约束候选参数集和解释已存在的证据，但不得直接更新数值状态、生成测量值或覆盖验证器结论。

## 2. Python 仓库目标结构

```text
urban_microclimate/
├── configs/                 # runtime-equivalent YAML + target-design YAML
├── schemas/                 # active SimulationConfig + target rich contracts
├── docs/                    # 科学定义、架构、数据、验证和接口
├── src/urban_microclimate/
│   ├── cli.py
│   ├── api/
│   ├── config/
│   ├── io/                  # raster/vector/netCDF readers
│   ├── provenance/          # hash、manifest、evidence index
│   ├── grid/                # 体素化、邻接、表面提取
│   ├── forcing/             # 时间对齐、插值、边界强迫
│   ├── physics/
│   │   ├── radiation.py
│   │   ├── wind.py
│   │   ├── heat.py
│   │   ├── moisture.py
│   │   ├── rainfall.py
│   │   └── evaporation.py
│   ├── coupling/            # 固定顺序、子步进、守恒检查
│   ├── aggregation/
│   └── reporting/
├── tests/
│   ├── contract/
│   ├── unit/
│   ├── conservation/
│   ├── benchmarks/
│   └── regression/
├── scenarios/
├── runs/                    # 不可变/可恢复运行产物
└── reports/
```

上述目录多数仍是目标结构。当前已实现的范围包括合成运行内核、只允许 bounded synthetic 的
RunRequest bridge，以及 metadata/local-integrity `asset-preflight`；真实数据下载、规范化、
体素化 adapter 和科学校准仍未实现。

建筑高度在场景编译之前增加独立候选层：3D-GloBFP vector Height 只做 AOI selection、
full-geometry metric matching、阈值敏感性和许可/QC。候选状态不能被场景编译器解释为
runtime eligibility；只有另建且经本地验证的 promoted asset 才能进入第 3 步体素化。

## 3. 场景编译

1. 选择投影 CRS；街区尺度不得直接在经纬度角度网格上做米制差分。
2. DEM 重投影到分析网格，记录重采样方法与垂直基准。
3. 建筑 footprint 与高度体素化；高度缺失保持未知并使场景校验失败或进入明确的替代分支。
4. 生成固体/空气掩膜、六邻域或扩展邻域、暴露表面、表面法向和材料索引。
5. 土地覆盖映射到材料参数；未映射类别不得自动当作普通土壤。
6. 气象/云/降雨映射到统一 UTC 时间轴，并保留原始时间语义。
7. 输出冻结场景资产、转换日志、质量报告和 SHA-256 索引。

水平网格与垂直网格可以不同，但所有梯度、面积和体积计算必须显式使用 `dx_m/dy_m/dz_m`，不能假设立方元胞。

## 4. 固定耦合顺序

每个宏时间步 `Δt` 使用确定性的算子分裂：

1. 读取并插值外部强迫；
2. 计算太阳位置、建筑遮挡、短波和长波辐射；
3. 更新降雨到达、屋顶/地表截留、下渗和可选径流；
4. 更新或读取风场，并验证不可穿透固体边界；
5. 对空气温度和水汽做平流—扩散子步；
6. 求解表面能量平衡，得到显热与潜热通量；
7. 用蒸发量扣减表面/土壤/截留水，并把水汽与潜热反馈到空气；
8. 更新固体导热；
9. 执行守恒、范围、CFL 和非有限值检查；
10. 同步提交新状态，禁止逐格原地更新引入扫描方向偏差；
11. 到达输出窗时写快照和聚合量。

科学完整版可采用 Strang splitting 或隐式耦合；MVP 必须记录算子顺序误差并通过减半时间步敏感性测试。

## 5. 场间依赖

| 来源场 | 目标场 | 机制 | 反馈 |
|---|---|---|---|
| 建筑/地形 | 辐射 | 遮阴、天空视域、表面朝向 | 表温变化影响长波 |
| 云量 | 辐射 | 衰减短波、调制下行长波 | MVP 单向 |
| 风 | 热/湿 | 平流、湍流交换、表面阻力 | 温差可选浮力反馈 |
| 降雨 | 表面水 | 截留、积水、下渗 | 湿表面增强蒸发 |
| 热 | 蒸发 | 饱和水汽压、可用能量 | 蒸发潜热冷却表面 |
| 湿 | 蒸发 | 空气饱和亏缺 | 蒸发增加近地水汽 |
| 植被 | 热/湿 | 遮阴、截留、蒸腾 | 科学完整版双向 |

“多场耦合”必须能通过开关形成消融：无建筑遮阴、无云、无降雨、无潜热反馈、无风输运等。消融只证明模型内机制，不自动证明现实因果。

## 6. 风场分级

- L0：均匀外部风，经建筑固体掩膜做不可穿透修正；只用于管线测试。
- L1（MVP）：诊断型街区风场或外部预计算风场，按风向/风速索引插值；需要质量守恒与壁面检查。
- L2：RANS/城市冠层模型适配器。
- L3：LES/CFD 双向耦合或离线高保真库。

报告必须写明使用的层级。L0 结果不得用于街谷通风定量结论。

## 7. 可复现运行结构

```text
runs/{scenario_id}/{run_id}/
├── run_manifest.json
├── scenario.snapshot.json
├── config.snapshot.yaml
├── inputs.sha256
├── status.json
├── diagnostics/
│   ├── stability.parquet
│   ├── conservation.parquet
│   └── quality_flags.json
├── outputs/
│   ├── minute/
│   ├── hourly/
│   └── daily/
├── evidence_index.json
└── logs/
```

`run_manifest` 至少包含 run ID、状态、失败原因、代码版本/源码哈希、配置哈希、每个输入哈希、随机种子、开始/结束时间、硬件、求解器模式、时间步统计与证据索引。失败运行不得删除。

## 8. 部署形态

- 单机开发：CLI + 本地文件；
- 服务器 MVP：无状态 API、任务队列、CPU worker、PostgreSQL 元数据、S3/MinIO 运行资产；
- 加速版：按场景/时间块调度 CPU/GPU worker，仍保留相同契约；
- 前端：地图与三维体素只读浏览、时间滑块、温度/蒸发图层、诊断与下载；
- 终端：提交任务、查询状态、下载证据包，不允许直接改服务器运行目录。

任何正式长时/大域模拟均应采用显式批准文件或调度策略；dry-run、schema 校验和小型守恒测试不属于正式模拟。
