"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  buildRealScene,
  crsCompatible,
  importLayer,
  intersects,
  unionBounds,
  type Bounds,
  type ImportedLayer,
  type LayerRole,
  type RealSceneProfile,
} from "./geo-import";

const ROLE_META: Record<LayerRole, { title: string; hint: string; accept: string; mark: string }> = {
  dem: { title: "DEM 高程", hint: "GeoTIFF / ASCII Grid", accept: ".tif,.tiff,.asc", mark: "DEM" },
  buildings: { title: "建筑图层", hint: "GeoJSON · Polygon", accept: ".geojson,.json", mark: "BLD" },
  vegetation: { title: "植被图层", hint: "GeoJSON · Polygon", accept: ".geojson,.json", mark: "VEG" },
};

type Selection = [number, number, number, number];

function bytesLabel(bytes: number) {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function coordinate(value: number) {
  const abs = Math.abs(value);
  return value.toFixed(abs >= 1000 ? 1 : abs >= 10 ? 5 : 6);
}

function selectionToBounds(selection: Selection, extent: Bounds): Bounds {
  const [u0, v0, u1, v1] = selection;
  const width = extent[2] - extent[0];
  const height = extent[3] - extent[1];
  return [
    extent[0] + Math.min(u0, u1) * width,
    extent[3] - Math.max(v0, v1) * height,
    extent[0] + Math.max(u0, u1) * width,
    extent[3] - Math.min(v0, v1) * height,
  ];
}

function drawPreview(canvas: HTMLCanvasElement, layers: ImportedLayer[], extent: Bounds, selection: Selection) {
  const rect = canvas.getBoundingClientRect();
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const width = Math.max(420, rect.width);
  const height = Math.max(310, rect.height);
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#071922";
  ctx.fillRect(0, 0, width, height);

  const pad = 24;
  const plot = { x: pad, y: pad, w: width - pad * 2, h: height - pad * 2 };
  ctx.strokeStyle = "rgba(130,181,176,.08)";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 8; i++) {
    const x = plot.x + plot.w * i / 8;
    const y = plot.y + plot.h * i / 8;
    ctx.beginPath(); ctx.moveTo(x, plot.y); ctx.lineTo(x, plot.y + plot.h); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(plot.x, y); ctx.lineTo(plot.x + plot.w, y); ctx.stroke();
  }
  const project = ([x, y]: [number, number]): [number, number] => [
    plot.x + (x - extent[0]) / (extent[2] - extent[0]) * plot.w,
    plot.y + (extent[3] - y) / (extent[3] - extent[1]) * plot.h,
  ];

  const dem = layers.find(layer => layer.role === "dem" && layer.raster);
  if (dem?.raster) {
    const offscreen = document.createElement("canvas");
    offscreen.width = dem.raster.width;
    offscreen.height = dem.raster.height;
    const octx = offscreen.getContext("2d");
    if (octx) {
      const image = octx.createImageData(dem.raster.width, dem.raster.height);
      const range = Math.max(1e-12, dem.raster.max - dem.raster.min);
      dem.raster.values.forEach((value, index) => {
        const invalid = !Number.isFinite(value) || (dem.raster?.nodata !== null && value === dem.raster?.nodata);
        const n = invalid ? 0 : Math.max(0, Math.min(1, (value - dem.raster!.min) / range));
        image.data[index * 4] = 24 + n * 76;
        image.data[index * 4 + 1] = 55 + n * 105;
        image.data[index * 4 + 2] = 66 + n * 97;
        image.data[index * 4 + 3] = invalid ? 0 : 215;
      });
      octx.putImageData(image, 0, 0);
      const [x0, y1] = project([dem.bbox[0], dem.bbox[1]]);
      const [x1, y0] = project([dem.bbox[2], dem.bbox[3]]);
      ctx.imageSmoothingEnabled = true;
      ctx.drawImage(offscreen, x0, y0, x1 - x0, y1 - y0);
    }
  }

  for (const layer of layers.filter(layer => layer.role !== "dem")) {
    ctx.strokeStyle = layer.role === "buildings" ? "rgba(238,171,113,.88)" : "rgba(75,208,147,.8)";
    ctx.fillStyle = layer.role === "buildings" ? "rgba(238,171,113,.16)" : "rgba(75,208,147,.12)";
    ctx.lineWidth = layer.role === "buildings" ? 1.1 : 1.25;
    for (const feature of layer.previewFeatures.slice(0, 2000)) {
      for (const path of feature.paths) {
        if (!path.length) continue;
        ctx.beginPath();
        path.forEach((point, index) => {
          const [x, y] = project(point);
          if (index) ctx.lineTo(x, y); else ctx.moveTo(x, y);
        });
        if (path.length > 2) ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
    }
  }

  const x0 = plot.x + Math.min(selection[0], selection[2]) * plot.w;
  const y0 = plot.y + Math.min(selection[1], selection[3]) * plot.h;
  const x1 = plot.x + Math.max(selection[0], selection[2]) * plot.w;
  const y1 = plot.y + Math.max(selection[1], selection[3]) * plot.h;
  ctx.fillStyle = "rgba(87,218,200,.1)";
  ctx.strokeStyle = "#69dacb";
  ctx.lineWidth = 1.5;
  ctx.setLineDash([6, 4]);
  ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
  ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
  ctx.setLineDash([]);
  for (const [x, y] of [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]) {
    ctx.fillStyle = "#b6fff1";
    ctx.fillRect(x - 3, y - 3, 6, 6);
  }
  ctx.fillStyle = "rgba(6,20,27,.82)";
  ctx.fillRect(x0 + 6, y0 + 7, 88, 22);
  ctx.fillStyle = "#9ee7dc";
  ctx.font = "600 9px ui-monospace, monospace";
  ctx.fillText("AOI · DRAG TO SELECT", x0 + 13, y0 + 21);
}

export default function DataWorkbench({
  open,
  onClose,
  onApply,
}: {
  open: boolean;
  onClose: () => void;
  onApply: (profile: RealSceneProfile, density: { building: number; vegetation: number }) => void;
}) {
  const [layers, setLayers] = useState<Partial<Record<LayerRole, ImportedLayer>>>({});
  const [loading, setLoading] = useState<LayerRole | null>(null);
  const [errors, setErrors] = useState<Partial<Record<LayerRole, string>>>({});
  const [selection, setSelection] = useState<Selection>([0.08, 0.08, 0.92, 0.92]);
  const [dragStart, setDragStart] = useState<[number, number] | null>(null);
  const [applied, setApplied] = useState(false);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const readyLayers = useMemo(() => Object.values(layers).filter(Boolean) as ImportedLayer[], [layers]);
  const compatibility = useMemo(() => crsCompatible(readyLayers), [readyLayers]);
  const referenceCrs = readyLayers[0]?.crs ?? null;
  const previewLayers = useMemo(() => readyLayers.filter(layer => layer.crs === referenceCrs), [readyLayers, referenceCrs]);
  const extent = useMemo(() => unionBounds(previewLayers), [previewLayers]);
  const aoi = useMemo(() => extent ? selectionToBounds(selection, extent) : null, [selection, extent]);
  const aoiCoversLayers = Boolean(aoi && readyLayers.every(layer => intersects(aoi, layer.bbox)));

  const loadFile = useCallback(async (role: LayerRole, file: File | undefined) => {
    if (!file) return;
    setLoading(role);
    setApplied(false);
    setErrors(current => ({ ...current, [role]: undefined }));
    try {
      const parsed = await importLayer(file, role);
      setLayers(current => ({ ...current, [role]: parsed }));
      setSelection([0.08, 0.08, 0.92, 0.92]);
    } catch (error) {
      setLayers(current => ({ ...current, [role]: undefined }));
      setErrors(current => ({ ...current, [role]: error instanceof Error ? error.message : "文件解析失败" }));
    } finally {
      setLoading(null);
    }
  }, []);

  useEffect(() => {
    if (!open || !canvasRef.current || !extent) return;
    const draw = () => canvasRef.current && drawPreview(canvasRef.current, previewLayers, extent, selection);
    draw();
    window.addEventListener("resize", draw);
    return () => window.removeEventListener("resize", draw);
  }, [open, previewLayers, extent, selection]);

  useEffect(() => {
    if (!open) return;
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [open, onClose]);

  const pointerPosition = (event: React.PointerEvent<HTMLCanvasElement>): [number, number] => {
    const rect = event.currentTarget.getBoundingClientRect();
    const pad = 24;
    return [
      Math.max(0, Math.min(1, (event.clientX - rect.left - pad) / Math.max(1, rect.width - pad * 2))),
      Math.max(0, Math.min(1, (event.clientY - rect.top - pad) / Math.max(1, rect.height - pad * 2))),
    ];
  };

  const beginSelection = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (!extent) return;
    const point = pointerPosition(event);
    event.currentTarget.setPointerCapture(event.pointerId);
    setDragStart(point);
    setSelection([point[0], point[1], point[0], point[1]]);
    setApplied(false);
  };

  const moveSelection = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (!dragStart) return;
    const point = pointerPosition(event);
    setSelection([dragStart[0], dragStart[1], point[0], point[1]]);
  };

  const endSelection = () => {
    setSelection(current => {
      if (Math.abs(current[2] - current[0]) < 0.025 || Math.abs(current[3] - current[1]) < 0.025) return [0.08, 0.08, 0.92, 0.92];
      return current;
    });
    setDragStart(null);
  };

  const canApply = Boolean(aoi && readyLayers.length && compatibility.compatible && aoiCoversLayers && !readyLayers.some(layer => layer.crs === "UNKNOWN"));
  const apply = () => {
    if (!aoi || !canApply) return;
    try {
      const profile = buildRealScene(aoi, readyLayers);
      const occupiedBuildings = profile.cells13.filter(cell => cell.buildingLevels > 0).length / profile.cells13.length * 100;
      const occupiedVegetation = profile.cells13.filter(cell => cell.vegetation).length / profile.cells13.length * 100;
      onApply(profile, { building: occupiedBuildings, vegetation: occupiedVegetation });
      setApplied(true);
    } catch (error) {
      setErrors(current => ({ ...current, dem: error instanceof Error ? error.message : "选区应用失败" }));
    }
  };

  const exportManifest = () => {
    if (!aoi) return;
    const manifest = {
      schema_version: "urban-microclimate-browser-import/1.0",
      created_at: new Date().toISOString(),
      processing_scope: "LOCAL_BROWSER_PREFLIGHT_ONLY",
      aoi: { crs: compatibility.codes[0] ?? null, bbox: aoi },
      assets: readyLayers.map(layer => ({
        role: layer.role,
        file_name: layer.fileName,
        bytes: layer.bytes,
        sha256: layer.sha256,
        format: layer.format,
        crs: layer.crs,
        bbox: layer.bbox,
        resolution: layer.resolution,
        dimensions: layer.dimensions,
        feature_count: layer.featureCount,
        building_height_count: layer.heightCount,
        warnings: layer.warnings,
      })),
      limitations: [
        "Browser preview is not server-side reprojection or scientific rasterization.",
        "Bounding-box centroids are used for the interactive voxel preview.",
        "Raw files remain on this device and are not uploaded by this workflow.",
      ],
    };
    const blob = new Blob([JSON.stringify(manifest, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "microclimate-import-manifest.json";
    anchor.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className={`data-overlay ${open ? "open" : ""}`} aria-hidden={!open}>
      <button className="overlay-scrim" onClick={onClose} tabIndex={open ? 0 : -1} aria-label="关闭真实数据工作台" />
      <section className="data-drawer" role="dialog" aria-modal="true" aria-labelledby="data-workbench-title">
        <header className="drawer-header">
          <div>
            <p className="eyebrow">LOCAL GIS ADAPTER · NO UPLOAD</p>
            <h2 id="data-workbench-title">真实数据工作台</h2>
            <p>导入 → 预检 → 框选 AOI → 绑定沙盘</p>
          </div>
          <button className="drawer-close" onClick={onClose} aria-label="关闭">×</button>
        </header>

        <div className="data-content">
          <aside className="layer-stack">
            {(Object.keys(ROLE_META) as LayerRole[]).map(role => {
              const meta = ROLE_META[role];
              const layer = layers[role];
              return (
                <article className={`layer-card ${layer ? "ready" : ""}`} key={role}>
                  <div className="layer-title"><span>{meta.mark}</span><div><b>{meta.title}</b><small>{meta.hint}</small></div></div>
                  {layer ? (
                    <div className="layer-detail">
                      <p title={layer.fileName}>{layer.fileName}</p>
                      <dl>
                        <div><dt>状态</dt><dd>PRECHECKED</dd></div>
                        <div><dt>大小</dt><dd>{bytesLabel(layer.bytes)}</dd></div>
                        <div><dt>CRS</dt><dd>{layer.crs}</dd></div>
                        <div><dt>{role === "dem" ? "网格" : "要素"}</dt><dd>{role === "dem" ? layer.dimensions?.join(" × ") : layer.featureCount?.toLocaleString()}</dd></div>
                      </dl>
                      <code>SHA {layer.sha256.slice(0, 12)}…</code>
                      {layer.warnings.map(warning => <small className="layer-warning" key={warning}>{warning}</small>)}
                    </div>
                  ) : (
                    <p className="layer-empty">文件仅在当前浏览器内读取，不上传原始数据。</p>
                  )}
                  {errors[role] && <p className="layer-error">{errors[role]}</p>}
                  <label className="file-button">
                    {loading === role ? "正在预检…" : layer ? "替换图层" : "选择文件"}
                    <input type="file" accept={meta.accept} disabled={loading !== null} onChange={event => loadFile(role, event.target.files?.[0])} />
                  </label>
                </article>
              );
            })}
            <div className="privacy-note"><b>本地数据边界</b><p>当前版本不使用 R2 或第三方地图服务。关闭/刷新页面后原始文件不会保留。</p></div>
          </aside>

          <section className="aoi-panel">
            <div className="aoi-toolbar">
              <div><span className="section-index">AOI</span><h3>框选模拟区域</h3></div>
              <div className="layer-legend"><span className="dem">高程</span><span className="bld">建筑</span><span className="veg">植被</span></div>
            </div>
            {extent ? (
              <>
                <canvas
                  ref={canvasRef}
                  className="aoi-canvas"
                  aria-label="真实图层预览和模拟区域框选"
                  onPointerDown={beginSelection}
                  onPointerMove={moveSelection}
                  onPointerUp={endSelection}
                  onPointerCancel={endSelection}
                />
                <div className="coordinate-grid">
                  <div><span>WEST</span><b>{aoi ? coordinate(aoi[0]) : "—"}</b></div>
                  <div><span>SOUTH</span><b>{aoi ? coordinate(aoi[1]) : "—"}</b></div>
                  <div><span>EAST</span><b>{aoi ? coordinate(aoi[2]) : "—"}</b></div>
                  <div><span>NORTH</span><b>{aoi ? coordinate(aoi[3]) : "—"}</b></div>
                  <button onClick={() => setSelection([0, 0, 1, 1])}>使用完整范围</button>
                </div>
              </>
            ) : (
              <div className="empty-map"><span>＋</span><b>等待第一个空间图层</b><p>导入后可在此拖拽框选模拟区域</p></div>
            )}

            <div className={`compatibility ${canApply ? "pass" : "blocked"}`}>
              <span>{canApply ? "✓" : "!"}</span>
              <div>
                <b>{canApply ? "坐标契约通过" : readyLayers.length ? "暂不能共同应用" : "尚未导入图层"}</b>
                <p>{!readyLayers.length ? "至少导入一个带空间范围的图层。" : !compatibility.compatible ? `检测到多个 CRS：${compatibility.codes.join(" / ")}。请先在 GIS 中重投影。` : readyLayers.some(layer => layer.crs === "UNKNOWN") ? "存在 UNKNOWN CRS；请转换为含 EPSG 的 GeoTIFF。" : !aoiCoversLayers ? "当前 AOI 没有同时覆盖所有已载入图层，请重新框选共同覆盖区域。" : "所载图层 CRS 一致且与 AOI 相交，可生成本地预览体素。"}</p>
              </div>
            </div>

            <div className="drawer-actions">
              <button className="ghost-btn" onClick={exportManifest} disabled={!aoi || !readyLayers.length}>导出适配清单</button>
              <button className="primary-btn" onClick={apply} disabled={!canApply}>{applied ? "已绑定当前选区" : "应用到动态沙盘"}</button>
            </div>
            <p className="adapter-boundary">真实几何只进入可视化预览；建筑以包围盒中心映射到交互体素，缺失高度使用 6 m 显示占位。正式仿真仍需服务端重投影、精确裁剪、体素化和证据验证。</p>
          </section>
        </div>
      </section>
    </div>
  );
}
