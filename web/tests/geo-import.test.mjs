import assert from "node:assert/strict";
import test from "node:test";
import { writeArrayBuffer } from "geotiff";
import { buildRealScene, crsCompatible, importLayer } from "../app/geo-import.ts";

function geoJsonFile(name, features, crs) {
  const payload = {
    type: "FeatureCollection",
    ...(crs ? { crs: { type: "name", properties: { name: crs } } } : {}),
    features,
  };
  return new File([JSON.stringify(payload)], name, { type: "application/geo+json" });
}

test("preflights GeoJSON buildings and maps the selected AOI to deterministic voxels", async () => {
  const buildings = await importLayer(geoJsonFile("buildings.geojson", [
    {
      type: "Feature",
      properties: { height: 12 },
      geometry: { type: "Polygon", coordinates: [[[113.34, 23.13], [113.341, 23.13], [113.341, 23.131], [113.34, 23.131], [113.34, 23.13]]] },
    },
    {
      type: "Feature",
      properties: { floors: 3 },
      geometry: { type: "Polygon", coordinates: [[[113.342, 23.132], [113.343, 23.132], [113.343, 23.133], [113.342, 23.133], [113.342, 23.132]]] },
    },
  ]), "buildings");
  const vegetation = await importLayer(geoJsonFile("vegetation.geojson", [
    {
      type: "Feature",
      properties: { class: "tree" },
      geometry: { type: "Polygon", coordinates: [[[113.339, 23.129], [113.3405, 23.129], [113.3405, 23.1305], [113.339, 23.1305], [113.339, 23.129]]] },
    },
  ], "EPSG:4326"), "vegetation");

  assert.equal(buildings.featureCount, 2);
  assert.equal(buildings.heightCount, 2);
  assert.equal(buildings.crs, "EPSG:4326");
  assert.match(buildings.sha256, /^[0-9a-f]{64}$/);
  assert.deepEqual(crsCompatible([buildings, vegetation]), { compatible: true, codes: ["EPSG:4326"] });

  const scene = buildRealScene([113.338, 23.128, 113.344, 23.134], [buildings, vegetation]);
  assert.equal(scene.cells10.length, 100);
  assert.equal(scene.cells13.length, 169);
  assert.equal(scene.buildingCount, 2);
  assert.equal(scene.vegetationCount, 1);
  assert.equal(scene.missingBuildingHeights, 0);
  assert.ok(scene.cells13.some(cell => cell.buildingLevels === 4));
  assert.ok(scene.cells13.some(cell => cell.vegetation));
});

test("reads a georeferenced GeoTIFF first band without uploading it", async () => {
  const raster = writeArrayBuffer(new Float32Array([10, 12, 14, 16]), {
    width: 2,
    height: 2,
    ModelPixelScale: [0.001, 0.001, 0],
    ModelTiepoint: [0, 0, 0, 113.34, 23.132, 0],
    GeographicTypeGeoKey: 4326,
    GTModelTypeGeoKey: 2,
    GTRasterTypeGeoKey: 1,
  });
  const dem = await importLayer(new File([raster], "dem.tif", { type: "image/tiff" }), "dem");
  assert.equal(dem.format, "GeoTIFF");
  assert.equal(dem.crs, "EPSG:4326");
  assert.deepEqual(dem.dimensions, [2, 2]);
  assert.ok(dem.bbox.every((value, index) => Math.abs(value - [113.34, 23.13, 113.342, 23.132][index]) < 1e-10));
  assert.equal(dem.raster?.min, 10);
  assert.equal(dem.raster?.max, 16);
});

test("fails closed for missing CRS and incompatible overlays", async () => {
  const asc = [
    "ncols 2", "nrows 2", "xllcorner 0", "yllcorner 0", "cellsize 10", "NODATA_value -9999", "1 2", "3 4",
  ].join("\n");
  const dem = await importLayer(new File([asc], "dem.asc", { type: "text/plain" }), "dem");
  const buildings = await importLayer(geoJsonFile("buildings.geojson", [{
    type: "Feature", properties: {}, geometry: { type: "Point", coordinates: [0.5, 0.5] },
  }]), "buildings");
  assert.equal(dem.crs, "UNKNOWN");
  assert.equal(crsCompatible([dem, buildings]).compatible, false);
  assert.throws(() => buildRealScene([0, 0, 1, 1], [dem]), /未声明 CRS/);
  await assert.rejects(importLayer(new File(["{}"], "bad.geojson"), "vegetation"), /FeatureCollection/);
});
