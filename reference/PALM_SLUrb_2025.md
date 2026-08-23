---
title: "PALM-SLUrb v24.04: a single-layer urban canopy model for the PALM model system – model description and first evaluation"
pdf: "PALM_SLUrb_2025.pdf"
date_analyzed: "2026-08-11"
tags: ["PALM", "城市冠层", "多尺度", "蒸发"]
stars: 5
---

# 中文阅读笔记

## 书目信息

- Karttunen 等，*Geoscientific Model Development*，2025，DOI：[10.5194/gmd-18-5725-2025](https://doi.org/10.5194/gmd-18-5725-2025)。已同行评审、CC BY 4.0。

## 核心内容

PALM-SLUrb 用单层城市冠层参数化替代逐栋显式解析，在约 10 m 的较粗网格上计算屋顶、墙/窗、道路和街谷的辐射、感热、潜热与导热，并与大气 LES/RANS 双向在线耦合。它还包含蒸发、结露、降水截留和径流，可与自然地表瓦片按比例合成通量。

## 与本项目的关系

这篇论文直接说明“分钟—小时—天动态”不应绑定一个固定空间分辨率。较粗域可用 SLUrb，重点区域再嵌套建筑解析网格；同一物理量在层级间通过通量和状态边界传递。该设计比全城统一 1 m 体素更可部署。

## 局限

SLUrb 以无限街谷和单层冠层假设换取效率，不能替代每栋建筑周围的真实三维风场。论文是首轮评价，结论必须限定于所测试的敏感性与比较方案；蒸发和降雨模块存在不代表在目标城市已校准。
