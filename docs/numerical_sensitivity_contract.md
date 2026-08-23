# 数值敏感性契约：target contract 与 R7 recorded experiment

日期：2026-08-12
科学状态：NOT_VALIDATED
生产状态：NOT_READY

## 1. 为什么分成两层

仓库现有两份 Draft 2020-12 target Schema：

- schemas/sensitivity_experiment_spec.schema.json，SHA-256
  bb53329250d26e4206a9ea4345600d1b6e72d4035d0812ce5dc75c8a1dcb8d2b；
- schemas/sensitivity_experiment_result.schema.json，SHA-256
  becf1d0091e96a863a84af9748343d8634e1decd1ed1bfa84ad78d64805b3a4e。

它们描述未来统一编排器的 fail-closed 配对实验：两例时间步 refinement、两例空间
refinement、flat homogeneous no-building 场景、最多 4 runs、阈值必须在读结果前注册，
PASS 也只能叫 engineering sensitivity screen。当前 CLI 没有读取或执行这两份 Schema，
所以 contract_status=TARGET_DESIGN_NOT_RUNTIME_WIRED 是事实状态。

experiments/sensitivity_r7/ 则是已经执行的记录实验。它直接复用现有标准
run/verify，包含三层显式时间步和三层 flat-domain 空间分辨率，共 6 runs。R7 时间
family 使用 urban synthetic input 且 auto_substep=false，因此故意不伪装成上述
flat-only、pair-only、auto-substep target contract 的实例。两层不能混写：

- target Schema 通过 meta-validation，只证明契约结构合法；
- R7 recorded experiment 通过 evidence verifier，只证明 6 个已保存 run 和 FAIL 判定
  可复核；
- 没有 unified sensitivity runtime，因此不能声称 target Schema 已接线。

## 2. R7 可比性规则

时间 family：

- seed、物理网格、synthetic input、forcing、physics、总时长均固定；
- 显式外部/内部时间步为 6、3、1.5 s，auto_substep=false，每外部步恰好 1 个内部步；
- 比较最终域均空气温度、最终域均表面温度、累计平均蒸发及水/简化能量残差。

空间 family：

- 物理尺寸固定为 320×280×40 m，时间步固定为 1.5 s；
- 网格为 8×7×4、16×14×8、32×28×16，对应 cell size
  40/40/10、20/20/5、10/10/2.5 m；
- DEM、base elevation 与 building fraction 均为 0，避免 procedural building rectangle
  随网格改变造成非 nested urban geometry；
- 不比较逐 voxel 数值，只比较共同定义的域均/面积均量。

这种 flat-domain 设计仍不等于空间收敛证明。它没有证明渐近区间、形式阶或 GCI，也
不代表真实城市形态。

## 3. 阈值与决定

R7 阈值是在一次未落盘的探索性内存预跑后才锁定，因此不是独立预注册。它们只能用于
本轮记录 run 的工程筛查，不支持统计显著性或通用验收。结果必须原样保留：

- 时间 3→1.5 s：0.0001104 °C / 0.0003723 °C / 1.4359e-6 kg m-2，
  SENSITIVITY_SCREEN_PASS；
- 空间 20→10 m：0.3045 °C / 0.4281 °C / 0.003055 kg m-2，
  三项超过阈值，SENSITIVITY_SCREEN_FAIL；
- 总体：SENSITIVITY_SCREEN_FAIL。

不得在看到结果后放宽阈值。离线 verifier 在忠实记录 FAIL 时 exit 0；只有证据、指标、
预算或状态不一致才 exit 3。

## 4. 下一版 runtime compiler 的准入门槛

1. 先把 target spec/result 各提供 schema-valid 正例与 fail-closed 负例，再接 CLI。
2. spec 必须在运行前 exact bytes/hash 冻结；threshold registration 需要独立时间证据，
   不能沿用 R7 的探索后阈值冒充预注册。
3. compiler 必须静态检查相同 seed、总时长、物理域、输入、forcing、physics，以及
   refinement ratio、cells、internal updates、wall/memory/disk。
4. 每个 case 继续使用标准 run manifest/evidence，experiment manifest 只做上层索引，
   不复制或降低 run verifier。
5. urban spatial refinement 必须先有跨网格一致的几何/材料生成方法；在此之前只能用
   flat-domain 筛查或把 procedural family 标为 input-pipeline robustness。
6. 即使全部 screen PASS，科学状态仍为 NOT_VALIDATED；只有冻结参数后的独立本地观测
   比较才能推进现实有效性。
