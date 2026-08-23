---
title: "Fourier neural operator for real-time simulation of 3D dynamic urban microclimate"
pdf: "FNO_Real_Time_3D_Urban_Microclimate_2023_arXiv.pdf"
date_analyzed: "2026-08-11"
tags: ["FNO", "代理模型", "实时模拟", "城市风场"]
stars: 4
---

# 中文阅读笔记

## 书目信息

- Peng 等，*Building and Environment* 248 (2024) 111063，DOI：[10.1016/j.buildenv.2023.111063](https://doi.org/10.1016/j.buildenv.2023.111063)。本地文件来自 [arXiv:2308.03985](https://arxiv.org/abs/2308.03985)，对应已发表工作。

## 核心内容

论文使用 CityFFD 生成三维瞬态城市风场，以傅里叶神经算子（Fourier Neural Operator, FNO）学习连续时间步间的算子映射，实现毫秒级预测。它展示数据驱动代理可显著加速固定城市域中的动态三维场重建，并测试未见风向。

## 与本项目的关系

“分钟级/实时三维动态”已有代理模型路线。但本论文的核心输出主要是速度场，训练真值来自数值模拟；它没有自然产生可靠蒸散、降雨和云微物理。代理模型只能在训练分布和受控外推范围内替代昂贵求解器。

## 建议用法

先建立守恒的低/高保真求解与观测基线，再训练代理；输出时同时给出温度/蒸散误差、守恒残差和分布外检测。不能把“推理很快”写成“物理过程已实时求解”。
