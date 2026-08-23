---
title: "Modeling Multivariable High-resolution 3D Urban Microclimate Using Localized Fourier Neural Operator"
pdf: "Local_FNO_Multivariable_3D_Urban_Microclimate_2024_arXiv.pdf"
date_analyzed: "2026-08-11"
tags: ["Local-FNO", "多变量", "温度", "城市微气候"]
stars: 4
---

# 中文阅读笔记

## 书目信息

- Qin 等，*Building and Environment* 273 (2025) 112668，DOI：[10.1016/j.buildenv.2025.112668](https://doi.org/10.1016/j.buildenv.2025.112668)。本地文件来自 [arXiv:2411.11348](https://arxiv.org/abs/2411.11348)，对应已发表论文。

## 核心内容

Local-FNO 通过局部训练、几何编码和重叠拼块缓解高分辨率三维 FNO 的显存、模糊和数据需求问题，同时预测风速与温度，并考察速度—温度相关。论文场景为约 2 km × 2 km、10 m 分辨率的短时动态，说明多变量代理已从单一风速扩展到热场。

## 与本项目的关系

“三维、动态、温度、多变量、近实时”四个关键词的组合已有直接近邻。因此创新不能停留在把温度加入三维体素。可能的差异在显式水循环、云雨强迫、蒸散守恒、跨分钟—日时间聚合、可迁移城市数据管线和不确定性。

## 局限

模型预测质量受 CFD 训练数据和城市几何分布限制；论文的速度和误差数字是作者实验结果，不是本项目复验。60 秒级短序列也不能自动外推为多日稳定模拟。
