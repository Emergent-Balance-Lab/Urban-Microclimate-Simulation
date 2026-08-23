# 城市微气候动态沙盘

一个面向城市微气候研究的浏览器端交互模拟器。页面提供温度、湿度、太阳辐射、降雨、云量、风、植被、建筑密度、地表水和反照率等控制项，并实时渲染规则体素城市、雨滴、云层、风向、蒸发羽流和响应曲线。

## 真实空间数据

点击页面右上角“导入真实数据”，可在浏览器本地完成：

- DEM：GeoTIFF（推荐，必须含可识别 EPSG）或 ESRI ASCII Grid；
- 建筑：GeoJSON `FeatureCollection`，识别 `height`、`building_height`、`render_height`、`building:levels`、`floors` 等高度字段；
- 植被：GeoJSON `FeatureCollection`；
- 自动计算文件字节数、SHA-256、CRS、bbox、栅格维度/分辨率、要素和高度字段数量；
- 在图层预览中拖拽框选 AOI，并把选区的高程、建筑和植被映射到实时三维沙盘；
- 导出 `microclimate-import-manifest.json`，供后续服务端适配器复核。

原始文件不会离开浏览器，也不会在刷新后保留。不同 CRS、未知 CRS、非有限坐标、空文件、超限文件或 AOI 不覆盖所有图层时会 fail closed。网页映射只是交互预览；正式运行仍需服务端重投影、精确裁剪、体素化和 evidence 验证。

## 本地运行

需要 Node.js 22.13 或更高版本。

```bash
npm ci
npm run dev
```

打开 `http://localhost:3000`。

## 验证

```bash
npm run build
npm test
npm run lint
```

## 科学边界

当前网页使用确定性的轻量代理模型，以保证滑块操作后的即时反馈；它用于概念探索和界面联调，不是城市预报，也不等同于仓库中的 Python 多场体素求解器。正式计算仍需通过 Python 运行链生成带哈希和证据清单的结果。
