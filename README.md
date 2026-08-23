# Urban Micro-climate Simulation

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Web](https://img.shields.io/badge/Web-React%20%2B%20Canvas-55cfc2)](web/)
[![CI](https://github.com/Emergent-Balance-Lab/Urban-Microclimate-Simulation/actions/workflows/ci.yml/badge.svg)](https://github.com/Emergent-Balance-Lab/Urban-Microclimate-Simulation/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-orange)](LICENSE)

A deterministic 3D voxel research prototype for interactive urban micro-climate exploration. The project couples simplified air/surface temperature, humidity, wind transport, cloud/rain forcing, surface water and evaporation, with minute/hour/day aggregation and evidence manifests.

这是一个三维规则体素城市微气候研究原型，重点输出温度和蒸发，并提供可调参数、实时网页渲染、真实 DEM/建筑/植被本地导入、AOI 框选和可复核的 Python 运行证据。

> **Evidence boundary / 证据边界**
> This is not validated CFD, an operational weather forecast, or an engineering/policy decision model. Passing software tests demonstrates deterministic implementation behavior only; it does not establish real-city predictive accuracy.
> 当前模型不是经过科学验证的 CFD、天气预报或工程决策工具。测试通过只说明软件按已声明的简化方程运行，不能证明真实城市预测精度。

## Links / 链接

- **Canonical repository / 主仓库:** [Emergent-Balance-Lab/Urban-Microclimate-Simulation](https://github.com/Emergent-Balance-Lab/Urban-Microclimate-Simulation)
- **Personal project index / 个人导航:** [Shyr0796/Urban-Microclimate-Simulation](https://github.com/Shyr0796/Urban-Microclimate-Simulation)
- **Interactive web simulator / 在线交互沙盘:** [urban-microclimate-lab.songchun2307.chatgpt.site](https://urban-microclimate-lab.songchun2307.chatgpt.site) — private workspace preview; sign-in may be required
- **Chinese project proposal / 中文项目书:** [docs/urban_microclimate_proposal.html](docs/urban_microclimate_proposal.html)
- **Architecture / 架构:** [docs/architecture.md](docs/architecture.md)
- **Numerical model / 数值模型:** [docs/numerical_model.md](docs/numerical_model.md)
- **Validation protocol / 验证协议:** [docs/validation_protocol.md](docs/validation_protocol.md)
- **Related work / 相关工作:** [research/urban_microclimate_literature_review_20260811.md](research/urban_microclimate_literature_review_20260811.md)
- **Project homepage / 个人主页:** [https://chun-song.com](https://chun-song.com)
- **Collaboration / 合作联系:** [songchun2307@gmail.com](mailto:songchun2307@gmail.com)

## What is included

- 3D voxel domain constructed from synthetic DEM and building height;
- simplified advection, diffusion, surface heat exchange, cloud/rain forcing and evaporation;
- temperature and evaporation outputs plus water/energy diagnostic ledgers;
- automatic stability substeps and minute/hour/day products;
- deterministic run IDs, configuration/source hashes, manifests and evidence verification;
- JSON/YAML runtime configurations and Draft 2020-12 schemas;
- optional FastAPI service and bounded synthetic contract bridge;
- browser-based live simulator with temperature, humidity, radiation, rain, cloud, wind, vegetation, buildings, surface water and albedo controls;
- local-browser GIS workbench for GeoTIFF/ASCII DEM and GeoJSON building/vegetation layers, including CRS/hash preflight and drag-to-select AOI.

## Quick start — Python model

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e '.[test]'

urban-microclimate doctor --config examples/synthetic_minute.json
urban-microclimate run --config examples/synthetic_minute.json --output-dir runs
urban-microclimate verify --run-dir runs/<run_id>
```

The three external time-scale examples are:

```bash
urban-microclimate run --config examples/synthetic_minute.json --output-dir runs
urban-microclimate run --config examples/synthetic_hour.json --output-dir runs
urban-microclimate run --config examples/synthetic_day.json --output-dir runs
```

## Quick start — interactive web simulator

```bash
cd web
npm ci
npm run dev
```

Open `http://localhost:3000`.

The web simulator provides immediate feedback through a deterministic reduced-order surrogate. When local GIS layers are loaded, their geometry changes the visual voxel scene, while temperature and evaporation remain surrogate outputs rather than formal Python-solver results.

### Supported local GIS inputs

| Layer | Current formats | Required spatial information |
|---|---|---|
| DEM | `.tif`, `.tiff` GeoTIFF; `.asc` preview | GeoTIFF should contain a recognized EPSG code |
| Buildings | `.geojson`, `.json` FeatureCollection | CRS compatible with the other layers; building height or floor fields are recommended |
| Vegetation | `.geojson`, `.json` FeatureCollection | CRS compatible with the other layers |

Shapefile is not directly accepted in this release because it is a multi-file format (`.shp`, `.shx`, `.dbf`, `.prj`). Convert it to GeoJSON first, for example:

```bash
ogr2ogr -t_srs EPSG:4326 -f GeoJSON buildings.geojson buildings.shp
```

The browser computes bytes, SHA-256, CRS, bounding box and layer statistics locally. Raw GIS files are not uploaded or persisted. CRS mismatches, unknown CRS, invalid coordinates, empty/oversized files and AOIs that do not overlap all loaded layers fail closed.

## Service interface

```bash
python3 -m pip install -e '.[service]'
urban-microclimate serve --host 127.0.0.1 --port 8000 --output-dir runs
```

- `GET /health`
- `POST /runs`
- `GET /runs/{run_id}`

The service is a local/trusted-network demonstration wrapper. It does not yet provide production authentication, tenant isolation, a durable job queue, hard resource quotas or object storage.

## Validation

Public-release core checks:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests

cd web
npm ci
npm test
npm run lint
```

The internal research workspace also contains larger frozen diagnostic runs and third-party source assets. They are intentionally not redistributed here. See [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md) for the exact publication scope.

## Scientific roadmap

1. Implement grid-consistent finite-volume source terms in the runtime solver.
2. Complete time/space convergence and conservation studies.
3. Add licensed, versioned DEM/DSM, building, land-cover and meteorological adapters.
4. Calibrate against independent observations or trusted numerical baselines.
5. Add an authenticated asynchronous server bridge that returns only verified solver evidence to the web UI.

## License and collaboration

The software is released under the [PolyForm Noncommercial License 1.0.0](LICENSE) for non-commercial research, education, evaluation and public-interest collaboration. Third-party datasets, papers and referenced materials retain their own licenses and are not covered by this repository license.

Commercial use requires separate written authorization. For research collaboration or commercial licensing, open an Issue or contact [songchun2307@gmail.com](mailto:songchun2307@gmail.com).

Copyright © 2026 Chun Song and contributors.
