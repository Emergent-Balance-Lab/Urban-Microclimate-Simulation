---
title: "Cellular Automata-based Anthropogenic Heat Simulation"
pdf: "Wagner_CA_Anthropogenic_Heat_2015.pdf"
date_analyzed: "2026-08-11"
tags: ["元胞自动机", "人为热", "三维", "交通"]
stars: 5
---

# 中文阅读笔记

## 书目信息

- Wagner, Viswanathan, Pelzer, Berger 与 Aydt，*Procedia Computer Science* 51 (2015), 2107–2116，DOI：[10.1016/j.procs.2015.05.480](https://doi.org/10.1016/j.procs.2015.05.480)。ICCS 2015 会议论文，开放获取。

## 核心内容

论文明确提出用三维立方元胞自动机（Cellular Automata, CA）模拟微尺度人为热扩散。示例固定元胞边长为 0.15 m，不求解完整 Navier–Stokes 方程，而只推进温度/热差，把辐射、对流和湍流按尺度参数化；框架可连接基于 Agent 的交通模拟，研究车辆行为产生的热排放。

## 对创新边界的决定性意义

“三维 CA + 城市温度/热扩散 + Agent 耦合”至少在 2015 年已有直接先例。因此，本项目不能把三维 CA 温度模拟、规则立方元胞或 Agent—热场耦合单独声明为首创。

## 可借鉴与局限

优势是局部更新和计算效率；代价是没有显式求解动量守恒，辐射、对流和湍流依赖经验参数。它主要处理人为热扩散，不含降雨—截留—土壤—蒸散闭环。新工作必须用 CFD/观测基线评估参数化误差，不能仅凭速度快替代物理可信性。
