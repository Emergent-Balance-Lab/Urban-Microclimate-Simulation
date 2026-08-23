---
title: "Modeling Heat Transfer in an Urban Settlement with 3D Cellular Automata and Artificial Intelligence"
pdf: "Leskovar_3D_CA_AI_Urban_Heat_2026.pdf"
date_analyzed: "2026-08-11"
tags: ["元胞自动机", "城市传热", "人工智能", "Python"]
stars: 5
---

# 中文阅读笔记

## 书目信息

- Leskovar，收录于 *Artificial Intelligence and Environmental Challenges: Research Insights and Emerging Solutions*，151–162 页，2026，DOI：[10.18690/um.fov.5.2026.8](https://doi.org/10.18690/um.fov.5.2026.8)。大学出版社开放获取书章，CC BY 4.0；不是期刊研究论文。

## 核心内容

书章实现一个 50 × 50 × 20 m 人工街区的三维 CA 温度模型。元胞分为室外空气、沥青、草地/公园、结构混凝土和室内空气五类，依次应用导热扩散、太阳加热、夜间辐射冷却、自由大气松弛、沥青羽流对流、表面对流、室内通风和边界条件八层规则。Python 实现由人给出意图与约束、Claude 生成和迭代调试。

## 对创新边界的决定性意义

它与本项目拟议的“离散房屋—三维 CA—Python—AI 辅助—逐时推进温度”高度重叠，而且发表于当前年份。三维 CA 温度、AI 辅助写代码以及 30 天动态都不能作为新颖性核心。

## 科学边界

作者把结果标为 preliminary，并在人工场景中按预期气候范围和物理合理性调试；这不是独立真实城市观测验证。模型没有蒸发/蒸散、降雨截留、水量守恒或完整动量方程。最明确的剩余空间正是水—热守恒、多保真对照、真实数据与可审计验证。
