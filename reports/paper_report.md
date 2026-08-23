# Paper Agent Report — R7 数值验证方法学增量

日期：2026-08-12
任务：在保留 R6 3D-GloBFP 证据的基础上，补入数值敏感性、verification/validation、
GCI 与 LES 方法学边界，并和 R7 记录实验对齐。

## 结果

- ESSD 官方 PDF 已保存为 `reference/Che_3D_GloBFP_2024.pdf`：13,894,345 bytes、18 页、SHA-256 `c7f7a8b4c70d17eb218a0d20fd31bf454ae1662246d4f685c9d1f847242e2f6b`。
- 同名 `Che_3D_GloBFP_2024.md` 已含 YAML front matter、方法、作者报告的验证结果、局限和石牌准入边界。
- `manifest.csv` 当前 16 行；16 个 PDF 与 16 个同名 Markdown 一一配对。
- R6 历史冻结点为 14/14；R7 仅新增上述两份方法学来源，旧 14 份未覆盖。
- 新增 Oberkampf–Trucano CFD V&V 公开报告与 Pope LES 方法论文及同名中文笔记；两者
  用于限定“完整性/数值敏感性不等于现实验证”和“当前 CA 不能套用 LES-IQ”。
- 中文综述与 HTML 均链接 ESSD 论文、亚洲 Zenodo 和 grid 2264 所在 Figshare PART IX。
- 文本明确区分：论文的 33 区 RMSE 1.9–14.6 m、中国 `R=0.67`/RMSE 13.17 m，与项目的 `20/65` best IoU ≥ 0.50 是不同证据层。

## 验证

完整可复制命令、退出状态、来源连通性和截图 SHA 见 `reports/literature_handoff.md` 的
“R7 final：数值敏感性与验证边界增量”。本代理最终审计结果：

- PDF/配对/YAML/manifest/哈希综合验证：退出 0，
  `pdfs=16 notes=16 manifest_rows=16 bytes=127448893 pages=546`。
- Related Works 更新为 9 个 h2、63 个链接，本地链接无缺失；最终 HTMLParser 退出 0。
- `manifest.csv` 的 16/16 `source_url` 在本次 HEAD/redirect 审计均得到最终 HTTP 200。
- 最终桌面截图为 1440×1200、SHA-256
  `fb8664f53f7167b6127c0de8854aff2054208c4d1afc4ee106c02668127e9830`；最终移动截图为
  390×844、SHA-256
  `91f7c73c5e74b8f5cb54bb5ca3bbd201e47dde4238129a996ffc9112263d507a`。两者是在最后一次
  纯文案补充后由 Manager 用 Playwright Chromium 重生成并目视复核；最终文字完整性另由
  63 链接静态审计约束。
- Che PDF：退出 0，18 页、76,477 个提取文本字符，五个目标关键词均存在。
- `python3 -m html.parser urban_microclimate/research/related_works.html`：退出 0。
- 一手入口：ESSD 200、Zenodo 200、Figshare 202。

## 科学边界与阻塞

本轮是文献与静态数据源证据，不是建筑高度验证或微气候仿真。3D-GloBFP 是约 2020 年 XGBoost 派生高度；高层不确定性更大。石牌 `20/65` 是本项目轮廓匹配 QC，不可称为论文结果、精度、观测覆盖或校准率。正式使用仍需现场/规划/LiDAR 高度做独立本地验证。

R7 六个 synthetic case 的时间 family 通过、空间 family 失败只是项目运行证据；没有
进入 Richardson 渐近区、没有 GCI，也没有独立观测验证。当前 CA 的建筑掩膜、阈值、湿干
切换和有限水库截断还会破坏经典外推前提；守恒闭合只证明账本一致。论文/报告只提供方法学
依据，不是本项目精度背书，科学状态保持 `NOT_VALIDATED`。

## 改动文件

- `reference/Che_3D_GloBFP_2024.pdf`
- `reference/Che_3D_GloBFP_2024.md`
- `reference/Oberkampf_Trucano_VV_CFD_2002.{pdf,md}`
- `reference/Pope_LES_Ten_Questions_2004.{pdf,md}`
- `reference/manifest.csv`
- `research/urban_microclimate_literature_review_20260811.md`
- `research/related_works.html`
- `reports/literature_handoff.md`
- `reports/paper_report.md`
