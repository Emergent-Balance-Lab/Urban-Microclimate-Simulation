# 服务端、终端与前端接口

## 0. 当前接口与目标接口

本文件同时记录“当前合成 MVP”与“目标生产架构”。两者不能混称：

- **当前 active runtime**：`SimulationConfig` 映射；schema 为 `schemas/simulation_config.schema.json`；CLI 支持同一结构的 JSON/YAML/YML；当前服务只有同步 `GET /health`、`POST /runs`、`GET /runs/{run_id}`。
- **active YAML 示例**：`configs/runtime.synthetic.example.yaml` 与 `examples/synthetic_minute.json` 语义相当，可由当前 CLI 直接读取；YAML 路径需要安装 PyYAML。
- **rich contracts**：Scenario/RunRequest/EvidenceBundle 已有只允许显式 bounded synthetic 的
  CLI bridge；两份 target YAML 与真实数据 Scenario 仍不能驱动 runner，目标 REST v1 也未实现。
- **real-data preflight**：`AssetManifest` 与 `scenarios/shipai_microclimate_pilot/`；当前只读
  `asset-preflight` 可做元数据/本地完整性检查，不适配、不仿真。远端候选 manifest 未下载；
  本地 pilot manifest 有六个小型已校验文件，但仍不得提交到当前 runner。
- **offline pilot adapter contract**：`DataAdapter`/`NormalizedPilotBundle` 可表达 48 小时强迫、
  单位转换、Daily API 交叉 QC 和结构化空间 QC；建筑高度门槛失败时状态必须是
  `QC_COMPLETE_SIMULATION_BLOCKED`，不能排队进入 worker。

下文标为 `/v1/...` 的接口均是目标设计，不是现有服务路由。

BuildingHeightCandidate 契约记录 3D-GloBFP grid 2264 source/metadata。AOI 选择与
full-geometry EPSG:32649 overlap 只产生匹配候选；即使 QC 完成也必须保持
MATCH_QC_COMPLETE_SIMULATION_BLOCKED，不得进入队列、worker 或当前 runner。候选输出路径
只能位于受控 data/candidates 根内，服务端仍需 resolve 后做 containment 检查。

## 1. 接口原则

- 所有写操作围绕不可变 `scenario_id` 与 `run_id`；
- 大文件使用对象存储链接，不嵌入 API JSON；
- API 只接受通过 schema 和跨字段校验的请求；
- 客户端不得传服务器任意文件路径；资产通过受控上传/登记后的 `asset_id` 引用；
- API Key 只来自服务端环境变量或密钥管理器，不写入配置快照；
- dry-run 只检查契约、资产和预计资源，不生成仿真结论；
- 运行取消为协作式停止，已产生的日志和诊断继续保留。

## 2. 当前最小服务

| Method | Endpoint | 当前用途 | 输入/返回 |
|---|---|---|---|
| GET | `/health` | 模型范围和服务状态 | JSON 状态 |
| POST | `/runs` | 同步执行合成运行 | 请求体为 active SimulationConfig 映射；返回 manifest |
| GET | `/runs/{run_id}` | 读取已有运行 | 当前 manifest |

该服务没有认证、队列、取消、对象存储或资源租户隔离。当前 manifest 不是目标 EvidenceBundle。

## 3. 目标 REST v1（未实现）

| Method | Endpoint | 用途 | 核心返回 |
|---|---|---|---|
| POST | `/v1/assets` | 登记/上传输入资产 | `asset_id, sha256, validation` |
| POST | `/v1/scenarios/validate` | 校验场景但不运行 | `errors, warnings, estimated_grid` |
| POST | `/v1/scenarios` | 冻结场景 | `scenario_id, scenario_hash` |
| POST | `/v1/runs` | 提交 RunRequest | `run_id, status, links` |
| GET | `/v1/runs/{run_id}` | 状态与进度 | `status, phase, progress, failure_reason` |
| POST | `/v1/runs/{run_id}/cancel` | 请求安全停止 | 更新后的状态 |
| GET | `/v1/runs/{run_id}/metrics` | 读取指标摘要 | 温度/蒸发聚合与质量标志 |
| GET | `/v1/runs/{run_id}/evidence` | 读取证据索引 | EvidenceBundle |
| GET | `/v1/runs/{run_id}/tiles/{layer}` | 前端图层 | 受控瓦片/切片链接 |
| GET | `/v1/health` | 依赖与资源健康 | 组件级检查，不泄露密钥 |

运行状态：`QUEUED → VALIDATING → PREPARING → RUNNING → AGGREGATING → SUCCEEDED`；失败进入 `FAILED_SAFE`，协作式取消进入 `CANCELLED`。不得将仅完成 `VALIDATING` 的任务标为模拟成功。

## 4. 当前 CLI 与目标形态

当前可执行命令可使用 JSON 或同结构 YAML：

```bash
PYTHONPATH=src python3 -m urban_microclimate doctor \
  --config examples/synthetic_minute.json
PYTHONPATH=src python3 -m urban_microclimate run \
  --config configs/runtime.synthetic.example.yaml \
  --output-dir runs
```

`configs/runtime.synthetic.example.yaml` 与 minute JSON 语义相当，当前 CLI 会按扩展名选择 JSON 或 YAML loader，再统一交给 `SimulationConfig.from_dict`。缺少 PyYAML 时会明确失败。

以下仍是目标命令形态，不可执行：

```bash
python -m urban_microclimate.cli doctor --config configs/mvp.example.yaml  # TARGET ONLY
python -m urban_microclimate.cli validate --scenario scenarios/block_demo/scenario.json
python -m urban_microclimate.cli run \
  --scenario scenarios/block_demo/scenario.json \
  --config configs/mvp.example.yaml \
  --dry-run
python -m urban_microclimate.cli status --run-id RUN_ID
python -m urban_microclimate.cli export --run-id RUN_ID --format evidence-bundle
```

上述 Scenario/RunRequest/EvidenceBundle 路径是接口设计，不表示命令当前已经实现。

## 5. 富契约最小接线（未实现）

当前 bounded-synthetic bridge 已完成受控子集：RunRequest 解析项目根 refs、核对显式资格与
资源门槛、只把 active SimulationConfig 交给现有 runner，并输出 EvidenceBundle。它不是通用
rich-contract runner。遇到 `preflight_only` 或真实 DEM/建筑/气象资产会显式拒绝，直到对应
adapter、质量控制和来源哈希链实现。完整边界见 `validation_protocol.md`。

真实数据路径再增加一层资产门槛：RunRequest/Scenario 的引用相对于项目根解析，Scenario
再引用 AssetManifest；manifest 中的 `local_path` 则相对于 manifest 目录解析。两类路径都
必须限制在批准根目录内。只有本地 bytes/SHA-256/media type、许可、CRS/时间/单位、质量、
资源与 adapter 能力全部通过，且产生新的不可变 `runtime_eligible` manifest 后，才可进入
受限真实数据运行。`preflight_only` 请求应在资源估算后停止并返回检查报告，不能返回温度或
蒸发仿真结论。

当前可执行的只读预检命令是：

```bash
PYTHONPATH=src python3 -m urban_microclimate asset-preflight \
  --manifest data/shipai_pilot/asset_manifest.json
```

其 `PASSED` 只说明当前 metadata-only 检查没有发现错误；本受控例预期状态仍是
`PREFLIGHT_ONLY_NOT_SIMULATION`、本地检查字节数为 71,494。`--fetch` 明确拒绝并返回失败，
不会暗中下载。

离线适配命令会读取已冻结文件、写出 normalized bundle/QC report，但不会启动模型：

```bash
mkdir -p /tmp/shipai-adapter-output
PYTHONPATH=src python3 -m urban_microclimate pilot-adapt \
  --manifest data/shipai_pilot/asset_manifest.json \
  --project-root . \
  --output-dir /tmp/shipai-adapter-output
```

当前受控数据即使 QC 完成也预期返回非零 `6`，状态为
`QC_COMPLETE_SIMULATION_BLOCKED / BLOCKED_MISSING_BUILDING_HEIGHTS`。两个固定输出名是
`pilot_normalized_bundle.json` 与 `pilot_qc_report.json`，路径相对于显式既有输出目录；命令
拒绝覆盖已有文件。非零退出是 fail-closed admission 结果，不能改写成仿真成功或失败。

建筑高度 adapter 的最小目标接口是离线 QC：核验固定 ZIP/metadata 指纹，安全解包，按 AOI
选择候选，使用双方完整 geometry 在 EPSG:32649 做一对一 IoU，保存裁剪 evidence 与 match
report。该命令不得写回 Overture，也不得生成 SimulationConfig 或真实 run。

## 6. 前端信息架构（目标）

- 场景页：数据源、原始分辨率、许可、缺失/冲突和网格预算；
- 运行页：阶段、时间步统计、CFL、守恒残差、日志与失败原因；
- 三维页：建筑/地形、温度、蒸发通量、表面水和风矢量；
- 时间页：分钟/小时/日切换，温度均值/极值与蒸发累计语义固定；
- 对比页：基线与候选差值、共同色标、同一空间/时间支持域；
- 证据页：指标到数组/文件/哈希的反向链接；
- 下载页：manifest、配置、诊断、聚合表与可复现命令。

所有图层显示单位、时间窗、空间范围、质量标志和“模拟/观测”标签。插值后的细网格强迫不能显示为高分辨率实测。

## 7. 服务器部署（目标）

```text
Reverse proxy / TLS
        ↓
Stateless API ─── PostgreSQL(metadata)
        ↓
Queue/Scheduler ─── CPU/GPU workers
        ↓
S3/MinIO(immutable run artifacts)
```

MVP 可用 Docker Compose；科研完整版再加入 Kubernetes/Slurm。服务器需设置：每任务 CPU/GPU/内存/磁盘/墙钟配额、并发上限、日志轮转但不删除运行证据、对象存储版本化、数据库备份、健康检查和审计日志。

## 8. 阶段路线

| 阶段 | 周期建议 | 交付 | 科学边界 |
|---|---:|---|---|
| P0 定义/调研 | 1 周 | 术语、论文图谱、schema、数据清单 | 只有设计证据 |
| P1 数据与体素 | 1–2 周 | 摄取、CRS/单位、建筑体素、理想场景 | 无微气候准确性声明 |
| P2 MVP 物理 | 2–4 周 | 辐射、热湿、降雨、蒸发、稳定性诊断 | 理想化机制验证 |
| P3 本地校准 | 2–4 周 | 传感器 QC、参数估计、独立切分 | 只对校准地点/时段 |
| P4 多尺度产品 | 1–2 周 | 分钟/小时/日输出与证据包 | 聚合语义验证 |
| P5 服务/前端 | 1–2 周 | API、队列、对象存储、三维浏览 | 工程可用性不等于科学有效性 |
| P6 科学完整版 | 持续迭代 | 高保真风、植被/土壤、集合与跨城验证 | 需重新冻结实验协议 |

“迭代到明天 12:00”可以作为首个工程冲刺：完成仓库骨架、契约解析、理想化场景和 dry-run；不能承诺在这一时间内完成经观测验证的城市微气候系统。

## 9. 目标最小安全门槛

- 无配置/资产哈希则不执行；
- 资源估算超过配额则不排队；
- 非有限值、稳定性门槛、守恒门槛或输入覆盖失败则 `FAILED_SAFE`；
- 只有 `SUCCEEDED` 且 evidence 完整的运行可出现在正式结果页；
- 外部公开访问默认只读，上传/运行/删除使用分权鉴权；
- 删除运行资产属于破坏性操作，MVP 不开放 API；归档采用保留期和管理员审批。
