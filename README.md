# AIR-eda 3D Models

Redistributable, content-addressed 3D STEP model packs and catalog for [AIR-eda](https://github.com/bolitecenv/air-eda-source).

- **Latest Release / Packs**: [GitHub Releases](https://github.com/bolitecenv/air-eda-3d-models/releases)
- **Catalog**: [catalog.json](catalog.json)
- **License & Redistribution Policy**: [LICENSE.md](LICENSE.md) · [NOTICE.txt](NOTICE.txt)

## How AIR-eda Uses This Repository

1. **On-Demand Single Model Fetch**: AIR-eda reads `catalog.json`, fetches only the needed `model.step` for footprints on the active board, verifies its exact byte size and SHA-256 digest, and caches it locally.
2. **Offline Pack Install**: Users can also install whole packs (such as `air-vendor.zip`) from GitHub Releases in one click via AIR-eda's Library Manager.

## Directory Layout

```text
models/
  <pack>/
    <slug>/
      meta.json     # footprint refs, license, author, source, placement transforms
      model.step    # ISO 10303-21 STEP AP214 file (millimetres, Z=0 board face)
packs/
  <pack>.zip        # Deterministic pack archive built for releases
catalog.json        # Versioned index with SHA-256 digests and footprint mappings
```

## Rebuild & Validate

```sh
python3 scripts/generate_air_models.py
python3 scripts/build_catalog.py --version v1.0.0
python3 scripts/build_catalog.py --check
```
