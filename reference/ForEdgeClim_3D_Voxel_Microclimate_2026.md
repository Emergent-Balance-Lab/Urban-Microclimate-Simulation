---
title: "ForEdgeClim v1.0: a 3D process-based microclimate model incorporating vertical and lateral radiative and thermal fluxes to simulate forest edge-to-core transitions"
pdf: "ForEdgeClim_3D_Voxel_Microclimate_2026.pdf"
date_analyzed: "2026-08-11"
tags: ["三维体素", "微气候", "辐射", "有限体积"]
stars: 4
---

# 中文阅读笔记

## 书目信息

- Van de Walle 等，*Geoscientific Model Development* 19, 4661–4702 (2026)，DOI：[10.5194/gmd-19-4661-2026](https://doi.org/10.5194/gmd-19-4661-2026)。已同行评审、CC BY 4.0。
- 代码：[qforestlab/ForEdgeClim](https://github.com/qforestlab/ForEdgeClim)。

## 核心内容

ForEdgeClim 是开源 R 包，以可配置三维体素网格表达森林结构，组合有限差分与有限体积更新竖向/横向辐射和热通量，并以实测微气候数据做敏感性、校准和验证。论文示例使用 1 m 体素模拟森林边缘到内部的温度梯度。

## 与本项目的关系

它证明“结构化三维体素 + 过程模型 + 温度”并不限于城市领域，也不是空白。其通量式更新、参数敏感性和验证组织值得复用，但城市需要额外的建筑材料、街谷流动、人为热、铺装水文和室内外交换。

## 关键边界

ForEdgeClim 面向森林边缘微气候，不含城市建筑解析风场，也不等于云雨—城市全耦合模型。它的逐时点或短域验证不能替代城市分钟到天的动态验证；若借鉴其元胞/体素更新，应明确哪些量满足守恒、哪些是经验参数。
