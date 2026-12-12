#!/usr/bin/env python3
"""Build and verify catalog.json and deterministic release ZIP packs for air-eda-3d-models."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"
PACKS_DIR = ROOT / "packs"
CATALOG_PATH = ROOT / "catalog.json"

ALLOWED_LICENSES = {"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "MIT"}
PACK_TITLES = {
    "air-vendor": "AIR-eda Custom & Vendor Packages (Renesas / TI / Bourns / Vishay)",
    "air-connectors": "AIR-eda Standard Connectors (USB-C / PMOD Right-Angle Pin Sockets)",
}
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
MAX_STEP_BYTES = 16 * 1024 * 1024


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_finite_vec3(vec: object) -> bool:
    return isinstance(vec, list) and len(vec) == 3 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in vec)


def validate_step_bytes(data: bytes, path: Path) -> None:
    if len(data) < 100 or len(data) > MAX_STEP_BYTES:
        raise ValueError(f"{path}: invalid STEP byte length {len(data)}")
    text = data.decode("utf-8", errors="strict")
    for marker in ("ISO-10303-21;", "MANIFOLD_SOLID_BREP", "COLOUR_RGB", "END-ISO-10303-21;"):
        if marker not in text:
            raise ValueError(f"{path}: missing required STEP marker {marker!r}")


def write_zip_entry(zf: zipfile.ZipFile, arcname: str, payload: bytes) -> None:
    info = zipfile.ZipInfo(arcname, date_time=FIXED_ZIP_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    zf.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def build_catalog(version: str) -> dict:
    if not version.startswith("v") or len(version.lstrip("v").split(".")) != 3:
        raise ValueError(f"Expected semver version like v1.0.0, got {version!r}")

    packs_meta: dict[str, dict] = {}
    models_meta: dict[str, dict] = {}
    footprints_meta: dict[str, dict] = {}
    seen_footprints: set[str] = set()

    PACKS_DIR.mkdir(parents=True, exist_ok=True)
    license_bytes = (ROOT / "LICENSE.md").read_bytes()
    notice_bytes = (ROOT / "NOTICE.txt").read_bytes()

    for pack_dir in sorted(p for p in MODELS_DIR.iterdir() if p.is_dir()):
        pack_name = pack_dir.name
        pack_models: dict[str, bytes] = {}
        pack_footprints: dict[str, dict] = {}

        for slug_dir in sorted(p for p in pack_dir.iterdir() if p.is_dir()):
            meta_path = slug_dir / "meta.json"
            step_path = slug_dir / "model.step"
            if not meta_path.is_file() or not step_path.is_file():
                raise ValueError(f"{slug_dir}: must contain meta.json and model.step")

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            lic = meta.get("license")
            if lic not in ALLOWED_LICENSES:
                raise ValueError(f"{meta_path}: unsupported license {lic!r}")
            fps = meta.get("footprints")
            if not isinstance(fps, list) or not fps or not all(isinstance(f, str) and f.strip() for f in fps):
                raise ValueError(f"{meta_path}: footprints must be a non-empty list of strings")
            for key in ("offset", "scale", "rotate"):
                if not is_finite_vec3(meta.get(key)):
                    raise ValueError(f"{meta_path}: {key} must be [x, y, z] finite numbers")

            step_bytes = step_path.read_bytes()
            validate_step_bytes(step_bytes, step_path)
            digest = sha256_bytes(step_bytes)
            rel_path = step_path.relative_to(ROOT).as_posix()

            models_meta[digest] = {
                "path": rel_path,
                "pack": pack_name,
                "bytes": len(step_bytes),
                "license": lic,
                "author": str(meta.get("author") or "AIR-eda"),
                "source": str(meta.get("source") or ""),
            }
            pack_models[digest] = step_bytes

            for fp in fps:
                if fp in seen_footprints:
                    raise ValueError(f"Duplicate footprint mapping across models: {fp}")
                seen_footprints.add(fp)
                mapping = {
                    "sha256": digest,
                    "offset": [float(v) for v in meta["offset"]],
                    "scale": [float(v) for v in meta["scale"]],
                    "rotate": [float(v) for v in meta["rotate"]],
                }
                footprints_meta[fp] = mapping
                pack_footprints[fp] = mapping

        zip_path = PACKS_DIR / f"{pack_name}.zip"
        manifest_payload = (
            json.dumps(
                {
                    "schema": 1,
                    "version": version,
                    "pack": pack_name,
                    "title": PACK_TITLES.get(pack_name, pack_name),
                    "footprints": dict(sorted(pack_footprints.items())),
                    "models": {
                        sha: models_meta[sha] for sha in sorted(pack_models.keys())
                    },
                },
                indent=2,
            )
            + "\n"
        ).encode("utf-8")

        with zipfile.ZipFile(zip_path, "w") as zf:
            write_zip_entry(zf, "pack.json", manifest_payload)
            write_zip_entry(zf, "LICENSE.md", license_bytes)
            write_zip_entry(zf, "NOTICE.txt", notice_bytes)
            for sha in sorted(pack_models.keys()):
                write_zip_entry(zf, f"models/{sha}.step", pack_models[sha])

        zip_bytes = zip_path.read_bytes()
        packs_meta[pack_name] = {
            "title": PACK_TITLES.get(pack_name, pack_name),
            "sha256": sha256_bytes(zip_bytes),
            "bytes": len(zip_bytes),
            "model_count": len(pack_models),
            "footprint_count": len(pack_footprints),
        }

    return {
        "schema": 1,
        "version": version,
        "repository": "bolitecenv/air-eda-3d-models",
        "packs": dict(sorted(packs_meta.items())),
        "models": dict(sorted(models_meta.items())),
        "footprints": dict(sorted(footprints_meta.items())),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default="")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    version = args.version
    if not version:
        if CATALOG_PATH.is_file():
            version = json.loads(CATALOG_PATH.read_text(encoding="utf-8")).get("version", "v1.0.0")
        else:
            version = "v1.0.0"

    if args.check:
        if not CATALOG_PATH.is_file():
            raise SystemExit("catalog.json is missing")
        expected = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        generated = build_catalog(expected["version"])
        if expected != generated:
            raise SystemExit("catalog.json or packs/*.zip are out of date; run python3 scripts/build_catalog.py")
        print(
            f"OK: {len(generated['models'])} models, {len(generated['footprints'])} footprints, "
            f"{len(generated['packs'])} packs ({generated['version']})"
        )
        return

    catalog = build_catalog(version)
    CATALOG_PATH.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(
        f"Wrote {CATALOG_PATH.name} ({catalog['version']}): "
        f"{len(catalog['models'])} models, {len(catalog['footprints'])} footprints, {len(catalog['packs'])} packs"
    )


if __name__ == "__main__":
    main()
