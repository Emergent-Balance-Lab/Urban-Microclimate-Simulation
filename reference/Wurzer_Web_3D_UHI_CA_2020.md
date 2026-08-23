---
title: "A Web-Based 3D Simulation Platform Aimed at Policy Makers for Estimating the Effects of Urban Heat Islands"
pdf: "Wurzer_Web_3D_UHI_CA_2020.pdf"
date_analyzed: "2026-08-11"
tags: ["元胞自动机", "三维城市", "Web", "决策支持"]
stars: 5
---

# 中文阅读笔记

## 书目信息

- Wurzer, Pont, Lorenz, Swoboda 与 Mahdavi，*Slovak Journal of Civil Engineering* 28(2), 18–22 (2020)，DOI：[10.2478/sjce-2020-0010](https://doi.org/10.2478/sjce-2020-0010)。开放获取，CC BY-NC-ND。

## 核心内容

论文将近似全功能微气候模拟结果的 CA 嵌入 Web 三维城市可视化，面向政策制定者提供类似 SimCity 的交互：用户改变元胞类型、增加绿化并比较干预情景。平台从 OpenStreetMap 获取三维城市数据，重点是降低准备门槛和支持快速情景比较，而非提供高保真天气求解器。

## 对创新边界的决定性意义

“Web 三维城市 + 体素/像元 CA + 城市热岛 + 绿化情景 + 决策支持”在 2020 年已有直接系统论文。因此，服务器部署、终端交互、可编辑房屋/绿地和三维 CA 温度可视化也不能单独作为创新。

## 局限

平台以近似结果服务快速决策，论文仅 5 页；其验证和物理覆盖不能与 PALM/ENVI-met 等同。它没有完整蒸散、云雨微物理和水量守恒。对本项目最有价值的是用户工作流先例，以及“交互速度与科学保真度必须分层标识”的警示。
