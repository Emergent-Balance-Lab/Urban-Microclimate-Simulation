# R7 集成完成审计

日期：2026-08-12（Asia/Shanghai）
审计角色：Manager 集成审计；独立测试结论以 `validation_handoff.md` 为准
源码树 SHA-256：`4150729a1fb9d220893556046f3144f6b9ec51bbf1c94544bc9955419fbc90b8`

## 总结

当前仓库已经形成一条可重复的**有界合成工程链**：三维规则 voxel、合成 DEM/建筑、
温度—湿度—云雨—地表水—蒸发/蒸散—简化风输运耦合、分钟/小时/天聚合、运行证据、
离线验证器、可选 FastAPI 服务骨架和容器部署骨架。另有一个严格阻断的真实数据预检/
标准化/建筑高度候选链；任何真实资产都没有进入温度/蒸发 solver。

工程主线可以运行并复核；科学有效性仍为 `NOT_VALIDATED`，生产状态仍为 `NOT_READY`。
R7 数值敏感性总体为 `SENSITIVITY_SCREEN_FAIL`，这是一个被正确保存的实验结果，不是软件
完整性失败。

## R7 已冻结证据

1. `experiments/sensitivity_r7/` 保存 6 个标准 run，每个 manifest 均为 `COMPLETE`，每个
   evidence index 为 14 项，离线 verifier 对六例均返回 `VERIFIED`。
2. 时间步 family 使用同一城市合成输入和显式 6/3/1.5 s 时间步；3→1.5 s 的 air、surface、
   evaporation 差为 0.0001104 °C、0.0003723 °C、1.4359e-6 kg m-2，达到本轮工程门槛。
3. 空间 family 使用相同 320×280×40 m 平坦无建筑域和 40/20/10 m 网格；20→10 m 的
   三项差为 0.3045 °C、0.4281 °C、0.003055 kg m-2，三项均超过冻结门槛，所以总体必须
   保持 FAIL。
4. 阈值是在未落盘的探索性预跑后冻结，不是独立预注册；没有证明渐近区间、形式阶、
   Richardson extrapolation 或 GCI。
5. `checksums.sha256`、experiment verifier、源码/config/input/evidence 关联、账本残差、
   cell×step 预算和两个内存 tamper 均已复核。

## Target-only 契约

下列对象只描述未来成对、四运行、平坦无建筑的敏感性协议：

- `schemas/sensitivity_experiment_spec.schema.json`：
  `d0e1816eb7f6fca226d6053bd5d95eb2f4114a78c372af45d622dcab2b65d6c5`；
- `schemas/sensitivity_experiment_result.schema.json`：
  `5de18bf18732155c50d5f32c9abc61e11185dcfdce79b4f7fcbecd2016d94a40`；
- `configs/bounded_sensitivity.pending.example.json`：
  `384dc77fc0c73ca1a1d80241231f542508fda054530d93d5120aec5a55665442`；
- `examples/sensitivity_result.not_run.example.json`：
  `4298f82028fce9af121de4179a4d98644cc81b7e8047820a4b91fd801100e81b`。

两个实例分别保持 `PENDING_PRE_REGISTRATION` 和 `NOT_RUN`。它们通过 Draft 2020-12
正例验证和 Design 的 18 个内存篡改负例，但仍明确为
`TARGET_DESIGN_NOT_RUNTIME_WIRED`。它们不能吸收、改名或覆盖已经执行的六案例 R7：两者在
run 数、场景、物理域、阈值和预注册语义上均不相容。

## 文献与可视化

本地代表性包为 16 PDF、16 同名中文笔记和 16 条 manifest，共 127,448,893 bytes、546 页。
包内 PDF magic/EOF、页数、文本、SHA-256 和配对已复核。`research/related_works.html` 最终有
9 个二级章节和 63 个链接，本地链接缺失为 0；最终桌面/移动截图分别为 1440×1200 与
390×844，已经在最后一次 HTML 文案更新后重新渲染并目视检查。

文献只支持方法定位和声明边界。Oberkampf–Trucano 用来区分 verification 与 validation；
Roache/Celik 用来约束何时才可谈 Richardson/GCI；PALM/Pope 用来说明高保真 LES 的证据层。
这些来源没有验证当前简化 CA/voxel 模型。

## 部署复核

`docker compose config --quiet` 返回 0；Compose 保持非 root、只读根文件系统、
`no-new-privileges`、drop all capabilities 和本地回环端口。Dockerfile 基础镜像固定为
`python:3.12-slim@sha256:229a2c5bfa27522db7815ea81f9bed70af17ccb9de9fc7ad142b1877b5830d36`。

实际镜像构建尚未成功：本机 Docker daemon 的阿里云代理对基础层返回 403，随后两个公开
镜像入口在 layer transport 返回 EOF。因此当前只能主张部署配置可解析、镜像输入可追溯，
不能主张容器构建通过、服务已启动或服务器已部署。

## 明确保留的阻断

- 没有石牌独立空气温度、表面温度、潜热/蒸散、雨量和建筑高度真值；
- 3D-GloBFP 是约 2020 年 ML-derived 候选，20/65 IoU 工程匹配不是本地高度精度；
- 建筑高度许可、时相、垂直语义和不确定性尚未批准，真实 Scenario 继续阻断；
- 空间敏感性未达到门槛，城市程序化几何也不跨网格 nested；
- 没有完整城市域水/能量守恒、独立校准/验证、签名 attestation、生产认证/TLS/队列；
- `sensitivity-doctor`、target spec compiler 和统一实验编排尚未实现。

任何后续工作都不得通过放宽阈值、静默补建筑高度或把 preflight/Schema pass 改名为模拟来
解除上述阻断。
