# Public Release Manifest

This repository is a curated public release of the Urban Micro-climate Simulation research prototype.

## Included

- Python runtime package under `src/`;
- runtime configs, controlled examples, scenarios and JSON schemas;
- architecture, model, data-source and validation documentation;
- core deterministic Python tests;
- React/Canvas web simulator source and its five automated tests;
- literature review text, citation manifest and local analytical notes;
- compact reports and machine-readable status summaries;
- source metadata manifests that document excluded real-data dependencies.

## Intentionally excluded

- downloaded paper PDFs;
- third-party raw or extracted geospatial/weather data;
- the 279 MB 3D-GloBFP source archive and other provider-owned assets;
- frozen internal run directories and large diagnostic output ledgers;
- virtual environments, `node_modules`, build outputs, caches and logs;
- private deployment identifiers, credentials and local browser artifacts.

These exclusions keep the repository legally and operationally reusable. They
also mean that internal data-adapter and frozen-run validation suites are not
part of the public clone. The public core and web suites remain runnable using
the commands in `README.md`.

## Evidence status

- engineering prototype: available;
- deterministic synthetic execution: available;
- real-data preflight contracts: available;
- real GIS browser preview: available;
- scientific calibration: not completed;
- spatial convergence: not proven;
- operational forecasting/production readiness: not claimed.
