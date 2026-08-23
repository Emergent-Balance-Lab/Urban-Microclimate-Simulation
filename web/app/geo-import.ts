export type Bounds = [number, number, number, number];
export type LayerRole = "dem" | "buildings" | "vegetation";

export type PreviewFeature = {
  paths: Array<Array<[number, number]>>;
  bbox: Bounds;
  centroid: [number, number];
  heightMeters: number | null;
};

export type RasterPreview = {
  width: number;
  height: number;
  values: number[];
  min: number;
  max: number;
  nodata: number | null;
};

export type ImportedLayer = {
  role: LayerRole;
  fileName: string;
  bytes: number;
  sha256: string;
  format: string;
  crs: string;
  bbox: Bounds;
  resolution: [number, number] | null;
  dimensions: [number, number] | null;
  featureCount: number | null;
  heightCount: number | null;
  previewFeatures: PreviewFeature[];
  raster: RasterPreview | null;
  warnings: string[];
};

export type RealGridCell = {
  elevation: number;
  buildingLevels: number;
  vegetation: boolean;
};

export type RealSceneProfile = {
  id: string;
  aoi: Bounds;
  crs: string;
  loadedRoles: LayerRole[];
  cells10: RealGridCell[];
  cells13: RealGridCell[];
  buildingCount: number;
  vegetationCount: number;
  missingBuildingHeights: number;
  sourceFiles: Array<{ role: LayerRole; fileName: string; sha256: string }>;
};

const FILE_LIMITS: Record<LayerRole, number> = {
  dem: 256 * 1024 * 1024,
  buildings: 64 * 1024 * 1024,
  vegetation: 64 * 1024 * 1024,
};

function finiteNumber(value: unknown, label: string): number {
  const number = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(number)) throw new Error(`${label} 不是有限数值`);
  return number;
}

function safeBounds(values: ArrayLike<number>, label: string): Bounds {
  if (values.length !== 4) throw new Error(`${label} 必须包含四个坐标`);
  const bbox: Bounds = [
    finiteNumber(values[0], `${label}.minX`),
    finiteNumber(values[1], `${label}.minY`),
    finiteNumber(values[2], `${label}.maxX`),
    finiteNumber(values[3], `${label}.maxY`),
  ];
  if (!(bbox[0] < bbox[2] && bbox[1] < bbox[3])) throw new Error(`${label} 范围无效`);
  return bbox;
}

export async function sha256Hex(buffer: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
}

function canonicalCrs(value: string) {
  const match = value.toUpperCase().match(/EPSG(?::|::|\/0\/)(\d+)/);
  return match ? `EPSG:${match[1]}` : value.trim().toUpperCase();
}

export function crsCompatible(layers: ImportedLayer[]) {
  const codes = [...new Set(layers.map(layer => canonicalCrs(layer.crs)))];
  return { compatible: codes.length <= 1, codes };
}

function extractPaths(geometry: unknown): Array<Array<[number, number]>> {
  if (!geometry || typeof geometry !== "object") throw new Error("要素 geometry 缺失");
  const value = geometry as { type?: unknown; coordinates?: unknown; geometries?: unknown };
  const type = String(value.type ?? "");
  const point = (coordinate: unknown): [number, number] => {
    if (!Array.isArray(coordinate) || coordinate.length < 2) throw new Error("坐标结构无效");
    return [finiteNumber(coordinate[0], "x"), finiteNumber(coordinate[1], "y")];
  };
  if (type === "Point") return [[point(value.coordinates)]];
  if (type === "MultiPoint" || type === "LineString") {
    if (!Array.isArray(value.coordinates)) throw new Error("坐标结构无效");
    return type === "MultiPoint" ? value.coordinates.map(item => [point(item)]) : [value.coordinates.map(point)];
  }
  if (type === "MultiLineString" || type === "Polygon") {
    if (!Array.isArray(value.coordinates)) throw new Error("坐标结构无效");
    return value.coordinates.map(path => {
      if (!Array.isArray(path)) throw new Error("坐标结构无效");
      return path.map(point);
    });
  }
  if (type === "MultiPolygon") {
    if (!Array.isArray(value.coordinates)) throw new Error("坐标结构无效");
    return value.coordinates.flatMap(polygon => {
      if (!Array.isArray(polygon)) throw new Error("坐标结构无效");
      return polygon.map(path => {
        if (!Array.isArray(path)) throw new Error("坐标结构无效");
        return path.map(point);
      });
    });
  }
  if (type === "GeometryCollection") {
    if (!Array.isArray(value.geometries)) throw new Error("GeometryCollection 无 geometries");
    return value.geometries.flatMap(extractPaths);
  }
  throw new Error(`暂不支持 geometry.type=${type || "UNKNOWN"}`);
}

function boundsFromPaths(paths: Array<Array<[number, number]>>): Bounds {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  let coordinateCount = 0;
  for (const path of paths) {
    for (const [x, y] of path) {
      minX = Math.min(minX, x); minY = Math.min(minY, y);
      maxX = Math.max(maxX, x); maxY = Math.max(maxY, y);
      coordinateCount += 1;
      if (coordinateCount > 2_000_000) throw new Error("坐标数量超过浏览器预检上限 2,000,000");
    }
  }
  if (!coordinateCount) throw new Error("图层不包含有效坐标");
  if (minX === maxX) { minX -= 1e-9; maxX += 1e-9; }
  if (minY === maxY) { minY -= 1e-9; maxY += 1e-9; }
  return [minX, minY, maxX, maxY];
}

function readHeight(properties: Record<string, unknown>): number | null {
  const direct = ["height", "building_height", "render_height", "HEIGHT", "Height"];
  for (const key of direct) {
    if (properties[key] !== undefined && properties[key] !== null && properties[key] !== "") {
      const value = Number(properties[key]);
      if (Number.isFinite(value) && value > 0) return value;
    }
  }
  const levelKeys = ["building:levels", "levels", "floors", "floor_count"];
  for (const key of levelKeys) {
    const value = Number(properties[key]);
    if (Number.isFinite(value) && value > 0) return value * 3;
  }
  return null;
}

async function parseVector(file: File, role: LayerRole, buffer: ArrayBuffer, digest: string): Promise<ImportedLayer> {
  let root: unknown;
  try {
    root = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(buffer));
  } catch {
    throw new Error("GeoJSON 不是合法 UTF-8 JSON");
  }
  if (!root || typeof root !== "object") throw new Error("GeoJSON 根对象无效");
  const object = root as { type?: unknown; features?: unknown; crs?: { properties?: { name?: unknown } } };
  if (object.type !== "FeatureCollection" || !Array.isArray(object.features)) {
    throw new Error("当前仅接受 GeoJSON FeatureCollection");
  }
  if (object.features.length > 100_000) throw new Error("要素数超过浏览器预检上限 100,000");

  const previewFeatures: PreviewFeature[] = [];
  let totalCoordinates = 0;
  for (const rawFeature of object.features) {
    if (!rawFeature || typeof rawFeature !== "object") throw new Error("Feature 结构无效");
    const feature = rawFeature as { geometry?: unknown; properties?: unknown };
    const paths = extractPaths(feature.geometry);
    totalCoordinates += paths.reduce((sum, path) => sum + path.length, 0);
    if (totalCoordinates > 2_000_000) throw new Error("坐标数量超过浏览器预检上限 2,000,000");
    const bbox = boundsFromPaths(paths);
    const properties = feature.properties && typeof feature.properties === "object"
      ? feature.properties as Record<string, unknown>
      : {};
    previewFeatures.push({
      paths,
      bbox,
      centroid: [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2],
      heightMeters: role === "buildings" ? readHeight(properties) : null,
    });
  }
  if (!previewFeatures.length) throw new Error("GeoJSON FeatureCollection 为空");
  const bbox = boundsFromPaths(previewFeatures.flatMap(feature => feature.paths));
  const declared = object.crs?.properties?.name;
  const crs = typeof declared === "string" && declared.trim() ? canonicalCrs(declared) : "EPSG:4326";
  const heightCount = role === "buildings" ? previewFeatures.filter(feature => feature.heightMeters !== null).length : null;
  const warnings: string[] = [];
  if (!declared) warnings.push("GeoJSON 未声明 CRS，按 RFC 7946 使用 EPSG:4326");
  if (role === "buildings" && heightCount !== previewFeatures.length) {
    warnings.push(`${previewFeatures.length - (heightCount ?? 0)} 个建筑缺少高度，仅用于预览占位`);
  }
  return {
    role, fileName: file.name, bytes: file.size, sha256: digest, format: "GeoJSON",
    crs, bbox, resolution: null, dimensions: null,
    featureCount: previewFeatures.length, heightCount, previewFeatures, raster: null, warnings,
  };
}

async function parseGeoTiff(file: File, buffer: ArrayBuffer, digest: string): Promise<ImportedLayer> {
  const { fromArrayBuffer } = await import("geotiff");
  const tiff = await fromArrayBuffer(buffer);
  const image = await tiff.getImage();
  const width = image.getWidth();
  const height = image.getHeight();
  if (width <= 0 || height <= 0 || width * height > 2_000_000_000) throw new Error("GeoTIFF 栅格维度无效或过大");
  const bbox = safeBounds(image.getBoundingBox(), "GeoTIFF bbox");
  const resolutionRaw = image.getResolution();
  const resolution: [number, number] = [Math.abs(finiteNumber(resolutionRaw[0], "pixelSizeX")), Math.abs(finiteNumber(resolutionRaw[1], "pixelSizeY"))];
  const keys = image.getGeoKeys() as Record<string, unknown>;
  const epsg = Number(keys.ProjectedCSTypeGeoKey ?? keys.GeographicTypeGeoKey);
  if (!Number.isFinite(epsg) || epsg <= 0 || epsg === 32767) throw new Error("GeoTIFF 未提供可识别 EPSG，拒绝与矢量图层静默叠加");
  const sampleWidth = Math.min(128, width);
  const sampleHeight = Math.min(128, height);
  const sampled = await image.readRasters({ samples: [0], width: sampleWidth, height: sampleHeight, interleave: true });
  const nodataRaw = image.getGDALNoData();
  const nodata = nodataRaw === null ? null : Number(nodataRaw);
  const values = Array.from(sampled as ArrayLike<number>, Number);
  const valid = values.filter(value => Number.isFinite(value) && (nodata === null || value !== nodata));
  if (!valid.length) throw new Error("GeoTIFF 首波段抽样后没有有限有效像元");
  const min = Math.min(...valid);
  const max = Math.max(...valid);
  return {
    role: "dem", fileName: file.name, bytes: file.size, sha256: digest, format: "GeoTIFF",
    crs: `EPSG:${epsg}`, bbox, resolution, dimensions: [width, height],
    featureCount: null, heightCount: null, previewFeatures: [],
    raster: { width: sampleWidth, height: sampleHeight, values, min, max, nodata: Number.isFinite(nodata) ? nodata : null },
    warnings: ["网页只抽样首波段用于预览；正式重投影、裁剪和 nodata 审计仍由服务端适配器完成"],
  };
}

async function parseAsciiGrid(file: File, buffer: ArrayBuffer, digest: string): Promise<ImportedLayer> {
  const text = new TextDecoder("utf-8", { fatal: true }).decode(buffer);
  const lines = text.trim().split(/\r?\n/);
  if (lines.length < 7) throw new Error("ASCII Grid 内容不足");
  const header = new Map<string, number>();
  for (const line of lines.slice(0, 6)) {
    const [key, value] = line.trim().split(/\s+/, 2);
    header.set(key.toLowerCase(), finiteNumber(value, key));
  }
  const ncols = header.get("ncols") ?? 0;
  const nrows = header.get("nrows") ?? 0;
  const cell = header.get("cellsize") ?? 0;
  const x0 = header.get("xllcorner") ?? header.get("xllcenter");
  const y0 = header.get("yllcorner") ?? header.get("yllcenter");
  if (!Number.isInteger(ncols) || !Number.isInteger(nrows) || ncols <= 0 || nrows <= 0 || cell <= 0 || x0 === undefined || y0 === undefined) {
    throw new Error("ASCII Grid header 缺少合法 ncols/nrows/cellsize/xll/yll");
  }
  const rawRows = lines.slice(6);
  if (rawRows.length !== nrows) throw new Error(`ASCII Grid 行数 ${rawRows.length} 与 nrows=${nrows} 不符`);
  const sampleWidth = Math.min(128, ncols);
  const sampleHeight = Math.min(128, nrows);
  const nodata = header.get("nodata_value") ?? null;
  const values: number[] = [];
  for (let sy = 0; sy < sampleHeight; sy++) {
    const rowIndex = Math.min(nrows - 1, Math.floor(sy * nrows / sampleHeight));
    const row = rawRows[rowIndex].trim().split(/\s+/);
    if (row.length !== ncols) throw new Error(`ASCII Grid 第 ${rowIndex + 1} 行列数不符`);
    for (let sx = 0; sx < sampleWidth; sx++) {
      values.push(finiteNumber(row[Math.min(ncols - 1, Math.floor(sx * ncols / sampleWidth))], "DEM cell"));
    }
  }
  const valid = values.filter(value => nodata === null || value !== nodata);
  if (!valid.length) throw new Error("ASCII Grid 抽样后没有有效像元");
  return {
    role: "dem", fileName: file.name, bytes: file.size, sha256: digest, format: "ESRI ASCII Grid",
    crs: "UNKNOWN", bbox: [x0, y0, x0 + ncols * cell, y0 + nrows * cell],
    resolution: [cell, cell], dimensions: [ncols, nrows], featureCount: null, heightCount: null,
    previewFeatures: [], raster: { width: sampleWidth, height: sampleHeight, values, min: Math.min(...valid), max: Math.max(...valid), nodata },
    warnings: ["ASCII Grid 不携带 CRS；需转换为含 EPSG 的 GeoTIFF 后才能与矢量图层共同应用"],
  };
}

export async function importLayer(file: File, role: LayerRole): Promise<ImportedLayer> {
  if (!file || file.size <= 0) throw new Error("文件为空");
  if (file.size > FILE_LIMITS[role]) throw new Error(`文件超过本地预检上限 ${Math.round(FILE_LIMITS[role] / 1024 / 1024)} MB`);
  const extension = file.name.toLowerCase().split(".").pop() ?? "";
  const buffer = await file.arrayBuffer();
  const digest = await sha256Hex(buffer);
  if (role === "dem") {
    if (extension === "tif" || extension === "tiff") return parseGeoTiff(file, buffer, digest);
    if (extension === "asc") return parseAsciiGrid(file, buffer, digest);
    throw new Error("DEM 仅支持 .tif/.tiff GeoTIFF 或 .asc ASCII Grid");
  }
  if (extension !== "geojson" && extension !== "json") throw new Error("矢量图层仅支持 .geojson/.json FeatureCollection");
  return parseVector(file, role, buffer, digest);
}

export function unionBounds(layers: ImportedLayer[]): Bounds | null {
  if (!layers.length) return null;
  return layers.reduce<Bounds>((acc, layer) => [
    Math.min(acc[0], layer.bbox[0]), Math.min(acc[1], layer.bbox[1]),
    Math.max(acc[2], layer.bbox[2]), Math.max(acc[3], layer.bbox[3]),
  ], [...layers[0].bbox] as Bounds);
}

export function intersects(a: Bounds, b: Bounds) {
  return a[0] <= b[2] && a[2] >= b[0] && a[1] <= b[3] && a[3] >= b[1];
}

function cellProfile(size: number, aoi: Bounds, layers: ImportedLayer[]): { cells: RealGridCell[]; buildingCount: number; vegetationCount: number; missingHeights: number } {
  const cells = Array.from({ length: size * size }, () => ({ elevation: 0, buildingLevels: 0, vegetation: false }));
  const dem = layers.find(layer => layer.role === "dem" && layer.raster);
  if (dem?.raster) {
    const range = Math.max(1e-12, dem.raster.max - dem.raster.min);
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
      const worldX = aoi[0] + (x + 0.5) / size * (aoi[2] - aoi[0]);
      const worldY = aoi[3] - (y + 0.5) / size * (aoi[3] - aoi[1]);
      const u = (worldX - dem.bbox[0]) / (dem.bbox[2] - dem.bbox[0]);
      const v = (dem.bbox[3] - worldY) / (dem.bbox[3] - dem.bbox[1]);
      if (u >= 0 && u <= 1 && v >= 0 && v <= 1) {
        const sx = Math.min(dem.raster.width - 1, Math.floor(u * dem.raster.width));
        const sy = Math.min(dem.raster.height - 1, Math.floor(v * dem.raster.height));
        const value = dem.raster.values[sy * dem.raster.width + sx];
        if (Number.isFinite(value) && (dem.raster.nodata === null || value !== dem.raster.nodata)) {
          cells[y * size + x].elevation = (value - dem.raster.min) / range;
        }
      }
    }
  }

  let buildingCount = 0, vegetationCount = 0, missingHeights = 0;
  for (const layer of layers.filter(layer => layer.role !== "dem")) {
    for (const feature of layer.previewFeatures) {
      if (!intersects(feature.bbox, aoi)) continue;
      const [cx, cy] = feature.centroid;
      if (cx < aoi[0] || cx > aoi[2] || cy < aoi[1] || cy > aoi[3]) continue;
      const x = Math.min(size - 1, Math.max(0, Math.floor((cx - aoi[0]) / (aoi[2] - aoi[0]) * size)));
      const y = Math.min(size - 1, Math.max(0, Math.floor((aoi[3] - cy) / (aoi[3] - aoi[1]) * size)));
      const cell = cells[y * size + x];
      if (layer.role === "buildings") {
        buildingCount += 1;
        if (feature.heightMeters === null) missingHeights += 1;
        cell.buildingLevels = Math.max(cell.buildingLevels, Math.min(8, Math.max(1, Math.round((feature.heightMeters ?? 6) / 3))));
      } else {
        vegetationCount += 1;
        cell.vegetation = true;
      }
    }
  }
  return { cells, buildingCount, vegetationCount, missingHeights };
}

export function buildRealScene(aoi: Bounds, layers: ImportedLayer[]): RealSceneProfile {
  const compatibility = crsCompatible(layers);
  if (!layers.length || !compatibility.compatible) throw new Error("图层 CRS 不一致，不能绑定沙盘");
  if (layers.some(layer => canonicalCrs(layer.crs) === "UNKNOWN")) throw new Error("存在未声明 CRS 的图层，不能绑定沙盘");
  const ten = cellProfile(10, aoi, layers);
  const thirteen = cellProfile(13, aoi, layers);
  const signature = layers.map(layer => layer.sha256.slice(0, 8)).join("-");
  return {
    id: `local-${signature}`,
    aoi,
    crs: compatibility.codes[0],
    loadedRoles: layers.map(layer => layer.role),
    cells10: ten.cells,
    cells13: thirteen.cells,
    buildingCount: thirteen.buildingCount,
    vegetationCount: thirteen.vegetationCount,
    missingBuildingHeights: thirteen.missingHeights,
    sourceFiles: layers.map(layer => ({ role: layer.role, fileName: layer.fileName, sha256: layer.sha256 })),
  };
}
