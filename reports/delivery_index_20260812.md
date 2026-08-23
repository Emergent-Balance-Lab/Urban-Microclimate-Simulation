# UrbanMicroCA 交付索引（2026-08-12）

## 一句话状态

项目已经是一个可运行、可追溯、可独立复核的三维城市微气候 **synthetic MVP**；真实石牌
数据和建筑高度候选只完成离线 QC，未进入 solver。R7 时间步工程筛查通过、空间筛查失败；
R9 定位出单层边界/源项随 `dz` 改变有效受迫体积的工程线索；R10 只在隔离单柱原型中验证
了固定物理支持层的守恒/不变性契约，尚未迁移运行时。

当前状态：

- 工程：`PASS_OFFLINE_BUILDING_HEIGHT_CANDIDATE_QC_AND_BOUNDED_SYNTHETIC_MVP_WITH_SCOPED_LIMITATIONS`
- 科学：`NOT_VALIDATED`
- 收敛：`NOT_PROVEN`
- 生产：`NOT_READY`
- 源码 SHA-256：`4bf81bfec1c9967e4e860c0baf807270c63136b534edaead2e092dad84f2e1d7`
- 全回归：unittest 82/82；pytest 82 passed + 182 subtests；0 skip

## 先看这五份文件

1. [中文完整项目书](../docs/urban_microclimate_proposal.html)：研究问题、三维元胞/体素框架、
   数据、多场耦合、部署路线和风险；
2. [相关工作可视化报告](../research/related_works.html)：最邻近工作、方法谱系和创新边界；
3. [经理集成交接](manager_summary.md)：R1–R10 的完整工程事实、验证命令和开放风险；
4. [独立验证报告](validation_handoff.md)：82-test 回归、R7–R11 证据与故障注入；
5. [最终机器摘要](final_freeze_20260812.json)：当前 hash、状态、计数、实验与部署阻断。

## 运行与验证入口

在项目根目录执行：

```bash
PYTHONPATH=src python3 -m urban_microclimate doctor --config examples/synthetic_minute.json
PYTHONPATH=src python3 -m urban_microclimate run \
  --config examples/synthetic_minute.json --output-dir runs
PYTHONPATH=src python3 -m urban_microclimate verify --run-dir runs/<run_id>
```

minute/hour/day 是外部运行入口；真正的 60/3600/86400 秒产品位于每个 run 的
`aggregates_{minute,hour,day}.csv`。温度和蒸发是主输出；manifest、源码快照、配置/输入
哈希、水量账本、表面温度更新账本和 evidence index 一并保存。

只读 target sensitivity 预检：

```bash
PYTHONPATH=src python3 -m urban_microclimate sensitivity-doctor \
  --spec configs/bounded_sensitivity.pending.example.json --project-root .
```

正例返回 `PREFLIGHT_VALID / COMPILE_BLOCKED`；它不会写配置、调用模型或执行实验。

## 文献与数据

- [中文文献综述](../research/urban_microclimate_literature_review_20260811.md)
- [16 篇来源/状态/页数/字节/哈希清单](../reference/manifest.csv)
- `reference/`：16 份真实 PDF + 16 份同名中文 Markdown 笔记
- [真实数据源路线](../docs/data_sources.md)
- [石牌本地数据说明](../data/shipai_pilot/README.md)
- [离线数据适配契约](../docs/data_adapter_contract.md)
- [建筑高度候选契约](../docs/building_height_candidate.md)

真实数据当前只允许 `asset-preflight`、`pilot-adapt` 和
`height-candidate-adapt`。高度匹配只有 20/65 个 target 达到未经科学校准的工程 IoU 门槛；
2020→2026 时相差、垂直语义、许可组合和高度真值仍阻断真实 simulation admission。

## 数值证据链

### R7：敏感性筛查

- [报告](numerical_sensitivity_r7.md)
- [6-case 不可变实验包](../experiments/sensitivity_r7/)
- 结果：time family 工程阈值 PASS；spatial family FAIL；overall FAIL
- 边界：阈值受一次探索预跑影响，不是独立预注册；不能声称 GCI、形式阶或收敛

### R9：空间机制诊断

- [报告](spatial_diagnosis_r9.md)
- [12-case spec/runs/result/verifier/checksums](../experiments/spatial_diagnosis_r9/)
- Spec SHA：`522811d344ccdceca2178aaf9b10e59bcbb00cb5641c154c8cf0d0e153e49ef9`
- Result SHA：`3d67cf823d5c7494774cbaf150fbc5e37e1efc0b591c706d44e4b4d3061cebf0`
- 结果：baseline 精确复现、null control 通过、`DIAGNOSTIC_COMPLETE / VERIFIED`，无 PASS

### R10：源项修正契约原型

- [版本化迁移计划](source_term_correction_plan_r10.md)
- [隔离单柱原型](../experiments/source_term_correction_r10/)
- Spec SHA：`bc06a0d337738470df0a80012498e7edcea0d5f01c49b20dcaaeb48807017ee4`
- Result SHA：`3e80288b70793509b44ce55d2e3d685c4c40fe8532405d159f1a37d6f457ff68`
- 结果：49/49 ordinary checks；`dz=4 m` whole-cell 反构精确为 7200 J/0.004 kg；legacy
  跨 `dz` failure 如期出现；runtime 未接线。旧 v0.1 哈希已作废。

### R11：守恒水汽状态契约原型

- [隔离 q/mixing-ratio 原型](../experiments/moisture_state_contract_r11/)
- Spec SHA：`0ecd3f629b41e68789b2a9a6ee88646021683629f0362d6c6eacb97015b6d31d`
- Result SHA：`7356ae853b52b54821860b4cae06f88bb2e028cea7effe946c1e1dde729da276`
- 结果：固定干空气质量约定下，q、mixing ratio 和显式水汽质量三路反构闭合；83/83
  检查、9 类失败关闭；RH 不计算，runtime 未接线

## 下一次核心迭代的唯一安全起点

1. 先把 R10 计划中的热交换、蒸发质量、部分层、顶部海绵层和降雨质量测试写成普通的
   **失败先行 runtime tests**；
2. 升级配置/Schema/manifest 的 `model_equation_version`，按 R11 的固定干空气质量约定把
   空气水汽守恒状态从 RH 迁移为 `m_v`，并以 `q=m_v/(m_d+m_v)` / `r=m_v/m_d` 派生；
   runtime 仍须补密度、压力、温度、饱和与凝结契约；
3. 地表显热改为同一界面通量，在地表/空气账本中等量反号；蒸发与 top sponge 按固定物理
   深度和层交叠分配；
4. 保存新的空气能量和大气水汽账本后，再用预冻结阈值重跑 R9/R7 空间族；
5. 只有空间筛查改善且独立观测验证完成后，才讨论真实石牌 solver admission 和服务器生产化。

不得用临时 `dz` 系数覆盖旧方程，不得把 R10 单柱检查写成“核心已修复”，也不得因 R7
空间 FAIL 而放宽阈值。

## 部署边界

`docker compose config --quiet` 通过；基础镜像 digest 已固定。实际 `docker compose build api`
在 2026-08-12 10:58 CST 仍因本机 Aliyun registry mirror layer 403 而 exit 1。没有镜像构建
成功、服务启动、推送或服务器部署。FastAPI 只是同步内网原型，缺少认证、TLS、队列、取消、
数据库、对象存储和多租户隔离。
