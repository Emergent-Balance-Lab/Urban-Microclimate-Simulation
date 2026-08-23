# R7 bounded synthetic 数值敏感性筛查

日期：2026-08-12
源码树 SHA-256：4150729a1fb9d220893556046f3144f6b9ec51bbf1c94544bc9955419fbc90b8
总体状态：SENSITIVITY_SCREEN_FAIL
科学收敛：NOT_PROVEN
科学有效性：NOT_VALIDATED

## 结论

6 个 case 均使用标准 runner 完成并通过独立 verify，每例 14 项 evidence。显式时间步
family 在固定 1 小时、同一 urban synthetic 输入下，将稳定且不自动分步的时间步从
6 s 加密到 3 s、1.5 s；3 s→1.5 s 的最终平均空气温度、表面温度和累计蒸发差分别为
0.0001104 °C、0.0003723 °C、1.4359e-6 kg m-2，通过本轮工程阈值。

空间 family 在固定 320×280×40 m、固定 1.5 s 时间步的均匀平坦域上，将网格从
40/40/10 m 加密到 20/20/5 m、10/10/2.5 m。20 m→10 m 的三项差仍为
0.3045 °C、0.4281 °C、0.003055 kg m-2，全部超过预先锁定到已记录运行的工程
阈值 0.25 °C / 0.25 °C / 0.002 kg m-2，因此空间 family 和总体筛查必须记为 FAIL。

这表明当前原型对外部显式时间步不敏感到本轮阈值，但对空间分辨率仍有实质敏感性；
在网格策略和空间误差未解决前，不能把 synthetic 结果升级为科学预测。

## 诚实性边界

阈值是在一次未落盘的探索性内存预跑后才冻结，因此它不是独立预注册，也不能用于
推断统计显著性。相邻差随加密下降只是一条工程观察；当前没有证明渐近区间、形式阶、
Richardson extrapolation 或 Grid Convergence Index。

空间 family 关闭建筑与 DEM，是因为 domain.py 的 procedural building rectangle 会随
网格改变，不能保持 nested/equivalent urban geometry。该 family 只能筛查均匀 flat
synthetic 离散，不能证明城市形态解的空间收敛。没有使用真实 pilot、高度候选、本地
观测、服务器或生产服务。

## 方法学依据与当前差距

- Oberkampf 与 Trucano 的 CFD V&V 综述将数值实现正确性的 verification 与面向现实的
  validation 分开讨论（DOI：<https://doi.org/10.1016/S0376-0421(02)00005-2>）。本轮
  run/verify 和账本残差属于前者的有限工程证据，没有现场数据，不能替代后者。
- Roache 的 Grid Convergence Index 建立在网格加密与 generalized Richardson
  extrapolation 上（DOI：<https://doi.org/10.1115/1.2910291>）；Celik 等给出 CFD
  离散不确定性报告程序（DOI：<https://doi.org/10.1115/1.2960953>）。当前只有三个
  flat grids，尚未证明渐近区间或可靠观测阶，且 urban procedural geometry 非 nested，
  因而不计算形式阶/GCI 是有意的 fail-closed 决定。
- PALM-4U 的城市环境敏感性研究明确使用 LES 物理、嵌套域与真实城区实验设置，研究空气
  温度、表面温度等对城市表面参数的响应
  （<https://doi.org/10.5194/gmd-14-4443-2021>）；PALM 6.0 总览还包含辐射、地表、
  建筑和植被等完整组件（<https://doi.org/10.5194/gmd-13-1335-2020>）。它们是当前
  简化 voxel 原型需要对照的更高保真证据层，不是本轮结果的精度背书。

因此下一次可主张的进展不是“把阈值调到 PASS”，而是：先冻结跨网格一致的 urban
geometry/材料/边界输入，再做未看结果前锁定的 refinement protocol；若进入渐近区间，
才报告形式阶与离散不确定性；最后还需本地温度、表温、雨量和潜热/蒸散观测做独立验证。

## 运行证据

| family | case | run ID | final air °C | final surface °C | evaporation kg m-2 | verify |
|---|---|---|---:|---:|---:|---|
| time | 6 s | micro-20260812T005039266916Z-c1aefb | 28.623646 | 30.577804 | 0.0506524 | VERIFIED |
| time | 3 s | micro-20260812T005039501412Z-6603fa | 28.623425 | 30.577059 | 0.0506495 | VERIFIED |
| time | 1.5 s | micro-20260812T005039343303Z-55adf3 | 28.623315 | 30.576687 | 0.0506481 | VERIFIED |
| space | 40/40/10 m | micro-20260812T005039418214Z-e39d8a | 29.052609 | 31.191889 | 0.0462384 | VERIFIED |
| space | 20/20/5 m | micro-20260812T005039558097Z-9f567b | 28.535560 | 30.628843 | 0.0498628 | VERIFIED |
| space | 10/10/2.5 m | micro-20260812T005039292583Z-16befa | 28.231078 | 30.200742 | 0.0529176 | VERIFIED |

所有 case 的 augmented water residual 绝对值小于 1e-14 kg m-2，简化 surface-energy
residual 绝对值小于 7e-9 J m-2；这只证明既有离散账本的数值闭合，不是完整域水/能量
守恒。

机器结果：experiments/sensitivity_r7/result.json。原始配置、spec 和每个不可变 run
均保存在 experiments/sensitivity_r7/。

离线 `verify_experiment.py` 会重新运行 6 个 run 的 evidence verifier、复算源码/
配置/输入关联、最终指标、账本残差、cell×step 预算、pair delta 和 threshold status。
忠实记录空间筛查失败时它仍 exit 0；只有完整性或语义不一致才 exit 3。
管理侧还以内存 monkeypatch 注入“记录气温 +1 °C”和“cell×step 预算 +1”两类篡改，
verifier 分别以 metric mismatch 和 budget mismatch 拒绝；未修改已冻结文件。
