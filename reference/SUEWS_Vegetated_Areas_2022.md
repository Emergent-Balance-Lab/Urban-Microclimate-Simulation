---
title: "Surface Urban Energy and Water Balance Scheme (v2020a) in vegetated areas: parameter derivation and performance evaluation using FLUXNET2015 dataset"
pdf: "SUEWS_Vegetated_Areas_2022.pdf"
date_analyzed: "2026-08-11"
tags: ["SUEWS", "蒸散", "能量平衡", "FLUXNET"]
stars: 4
---

# 中文阅读笔记

## 书目信息

- Omidvar 等，*Geoscientific Model Development*，2022，DOI：[10.5194/gmd-15-3041-2022](https://doi.org/10.5194/gmd-15-3041-2022)。已同行评审、开放获取。

## 核心内容

论文给出从 FLUXNET2015 推导 SUEWS 植被参数的一般流程，重点覆盖叶面积指数（Leaf Area Index, LAI）、热储存和表面导度，并对能量与水分通量进行跨站点评估。其价值不是提供一个全球万能参数表，而是展示如何由观测估参、如何分训练/评价及如何报告站点差异。

## 对两个目标指标的意义

- 温度不是孤立状态，应由净辐射、显热、潜热与储热共同约束；
- 蒸发/蒸散应与降雨、灌溉、截留、径流和土壤水储量闭合；
- 如果只拟合温度而没有水量守恒，蒸散结论很容易成为不可辨识的补偿项。

## 局限

论文重点是植被站点和参数推导，不是建筑解析城市三维验证。移植到中国城市时需要本地植被物候、灌溉、人为热和土壤资料；不能把 FLUXNET 站点评价直接外推为城市街区精度。
