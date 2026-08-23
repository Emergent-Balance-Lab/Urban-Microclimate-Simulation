---
title: "Geospatial input data for the PALM model system 6.0: model requirements, data sources and processing"
pdf: "PALM_Geospatial_Input_2020.pdf"
date_analyzed: "2026-08-11"
tags: ["PALM", "地理数据", "建筑", "体素化"]
stars: 5
---

# 中文阅读笔记

## 书目信息

- Heldens 等，*Geoscientific Model Development*，2020，DOI：[10.5194/gmd-13-5833-2020](https://doi.org/10.5194/gmd-13-5833-2020)。已同行评审、CC BY 4.0。

## 核心内容

论文专门说明如何把真实城市的建筑、植被、地表类型与土壤等数据转为 PALM 静态驱动 NetCDF。它以柏林、斯图加特和汉堡为例，讨论市政三维模型、遥感与 OpenStreetMap 的组合、层级细节（Level of Detail）及半自动处理链。静态驱动遵循 PALM 输入数据标准并接近 CF 元数据规范。

## 与本项目的关系

用户设想的“离散房屋并切成三维格点”首先是数据工程问题，而非求解器问题。本论文给出可复用的分层语义：建筑占据、建筑 ID/类型、墙/屋顶材料、植被、土壤、水体和地形应作为不同场保留，不宜压成单一二值占据栅格。

## 风险与边界

- 公开建筑数据常缺高度、材料和用途，需要记录推断值及不确定性；
- 土壤细尺度资料尤其欠缺，论文案例甚至需要同质土壤假设；
- 文中全城预处理数据量可达 0.5–1 TB，服务器化必须先限定试点范围、分辨率与层级；
- 自动生成驱动文件并不等价于物理正确，仍需几何、单位、守恒边界和观测验证。
