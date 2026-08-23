---
title: "A Python-enhanced urban land surface model SuPy (SUEWS in Python, v2019.2): development, deployment and demonstration"
pdf: "SuPy_SUEWS_Python_2019.pdf"
date_analyzed: "2026-08-11"
tags: ["SUEWS", "SuPy", "Python", "蒸散"]
stars: 5
---

# 中文阅读笔记

## 书目信息

- Sun 与 Grimmond，*Geoscientific Model Development*，2019，DOI：[10.5194/gmd-12-2781-2019](https://doi.org/10.5194/gmd-12-2781-2019)。已同行评审、开放获取。
- 当前官方文档：[SUEWS / SuPy](https://docs.suews.io/latest/)。

## 核心内容

SuPy 用 Python 数据栈封装 SUEWS 的 Fortran 计算核心，覆盖输入预处理、运行与后处理。SUEWS 同时求城市表面能量平衡和水量平衡，其中潜热通量连接到蒸发/蒸散：$P+I=E+R+\Delta S$。模型面向邻里/局地尺度，表面按建筑、铺装、常绿/落叶植被、草地、裸土和水面等类型聚合。

## 与本项目的关系

它是最快可落地的 Python 基线：不必先实现三维 CFD，就能以气象强迫和地表比例得到温度相关能量通量与蒸散。建议把它作为 0D/街区尺度守恒基准，再与三维求解器对比，而不是把 Python 原型直接描述成完整城市微气候模型。

## 局限

SUEWS 不是建筑解析三维流体模型，也不显式生成云。其蒸散是参数化城市表面通量，空间细节和遮阴/街谷环流表达不同于 ENVI-met 或 PALM。旧论文中的安装接口不应替代当前版本文档；部署前要锁定软件版本和示例数据。
