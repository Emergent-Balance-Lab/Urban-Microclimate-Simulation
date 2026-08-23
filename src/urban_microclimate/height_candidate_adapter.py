"""Offline, fail-closed QC for the controlled 3D-GloBFP height candidate.

The adapter streams the large ZIP members without extracting the source archive,
selects source footprints intersecting the controlled Shipai screening bbox, and
performs metric overlap analysis against the controlled Overture footprints.  It
only emits candidates: it never edits the target footprints or calls the model.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import statistics
import struct
from typing import Any, BinaryIO, Iterable
import zipfile

from .artifacts import sha256_bytes


STATUS = "MATCH_QC_COMPLETE_SIMULATION_BLOCKED"
ELIGIBILITY = "BLOCKED_CANDIDATE_ONLY"
PRIMARY_IOU_THRESHOLD = 0.5
WORKING_CRS = "EPSG:32649"
CLIP_LOGICAL_PATH = "data/candidates/shipai_3d_globfp_aoi_source_footprints.geojson"
EXPECTED_ARCHIVE_SHA256 = "8f5f15004af1c1e281435f128cca02b5f14782449f9e0982966464c03185e976"
EXPECTED_ARCHIVE_MD5 = "00f97cf17bb6f4276a9ade92d9df0e6c"
EXPECTED_ARCHIVE_BYTES = 279_684_592
EXPECTED_FEATURES = 3_671_859
EXPECTED_CANDIDATE_SHA256 = "78fe89bf96a4d532ae024f2ff68906237260f5a78b351f202eafb88800c598c5"
EXPECTED_MEMBER_SIZES = {
    ".cpg": 10,
    ".dbf": 179_921_189,
    ".prj": 145,
    ".shp": 567_362_848,
    ".shx": 29_374_972,
}
EXPECTED_PRJ = (
    'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",'
    'SPHEROID["WGS_1984",6378137.0,298.257223563]],'
    'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)


class HeightCandidateError(ValueError):
    """Controlled input, dependency, geometry, or QC failure."""


def _json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode("utf-8")


def _finite_json(value: Any, label: str) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            _finite_json(child, f"{label}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _finite_json(child, f"{label}[{index}]")
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(float(value)):
            raise HeightCandidateError(f"non-finite number at {label}")


def _load_object(path: Path, label: str) -> dict[str, Any]:
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HeightCandidateError(
            f"{label} cannot be parsed: {type(exc).__name__}: {exc}"
        ) from exc
    if not isinstance(result, dict):
        raise HeightCandidateError(f"{label} root must be an object")
    _finite_json(result, label)
    return result


def _contained_regular_file(path: Path, root: Path, label: str) -> Path:
    root_resolved = root.resolve(strict=True)
    if ".." in path.parts:
        raise HeightCandidateError(f"{label} contains parent traversal")
    lexical = Path(os.path.abspath(path))
    try:
        relative = lexical.relative_to(root_resolved)
    except ValueError as exc:
        raise HeightCandidateError(f"{label} escapes project root") from exc
    cursor = root_resolved
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise HeightCandidateError(f"{label} path contains a symbolic link")
    try:
        resolved = lexical.resolve(strict=True)
    except FileNotFoundError as exc:
        raise HeightCandidateError(f"{label} does not exist") from exc
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise HeightCandidateError(f"{label} escapes project root")
    if not resolved.is_file():
        raise HeightCandidateError(f"{label} is not a regular file")
    return resolved


def _controlled_path(project_root: Path, value: Any, label: str) -> Path:
    if not isinstance(value, str):
        raise HeightCandidateError(f"{label} must be a project-root relative path")
    relative = Path(value)
    if (
        not value
        or "\\" in value
        or relative.is_absolute()
        or ".." in relative.parts
        or relative.as_posix() != value
    ):
        raise HeightCandidateError(f"{label} is not a safe POSIX relative path")
    return _contained_regular_file(project_root / relative, project_root, label)


def _hash_archive(path: Path) -> tuple[str, str, int]:
    sha256 = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    total = 0
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            sha256.update(block)
            md5.update(block)
            total += len(block)
    return sha256.hexdigest(), md5.hexdigest(), total


def _read_exact(handle: BinaryIO, size: int, label: str) -> bytes:
    result = handle.read(size)
    if len(result) != size:
        raise HeightCandidateError(f"truncated {label}: expected {size}, got {len(result)}")
    return result


def _validate_candidate(candidate: dict[str, Any]) -> tuple[tuple[float, float, float, float], str]:
    if candidate.get("status") != "SOURCE_ARCHIVE_VERIFIED_MATCH_NOT_RUN":
        raise HeightCandidateError("input candidate must be source-verified with matching NOT_RUN")
    if candidate.get("execution_eligibility") != ELIGIBILITY:
        raise HeightCandidateError("candidate execution eligibility must remain blocked")
    archive = candidate.get("archive")
    tile = candidate.get("source_tile")
    target = candidate.get("target_footprints")
    matching = candidate.get("matching")
    if not all(isinstance(item, dict) for item in (archive, tile, target, matching)):
        raise HeightCandidateError("candidate archive/tile/target/matching metadata is incomplete")
    expected_archive = {
        "bytes": EXPECTED_ARCHIVE_BYTES,
        "sha256": EXPECTED_ARCHIVE_SHA256,
        "official_md5": EXPECTED_ARCHIVE_MD5,
        "member_count": 5,
        "media_type": "application/zip",
    }
    for key, expected in expected_archive.items():
        if archive.get(key) != expected:
            raise HeightCandidateError(f"candidate archive {key} does not match frozen source")
    if (
        tile.get("grid_id") != 2264
        or tile.get("crs") != "EPSG:4326"
        or tile.get("feature_count") != EXPECTED_FEATURES
        or tile.get("height_field") != "Height"
        or tile.get("id_field") is not None
        or tile.get("source_identity_scheme")
        != "SOURCE_RECORD_INDEX_STABLE_WITHIN_FROZEN_ARCHIVE"
    ):
        raise HeightCandidateError("candidate source-tile contract mismatch")
    if candidate.get("vertical_semantics", {}).get("is_measured") is not False:
        raise HeightCandidateError("3D-GloBFP must remain model-derived, not measured")
    if candidate.get("source_release", {}).get("observation_year") != 2020:
        raise HeightCandidateError("controlled candidate observation_year must be 2020")
    aoi = candidate.get("area_of_interest", {}).get("bbox")
    tile_bbox = tile.get("bbox")
    if not isinstance(aoi, dict) or not isinstance(tile_bbox, dict):
        raise HeightCandidateError("candidate AOI/tile bbox is missing")
    bbox = tuple(float(aoi[name]) for name in ("west", "south", "east", "north"))
    source_bbox = tuple(
        float(tile_bbox[name]) for name in ("west", "south", "east", "north")
    )
    if not (bbox[0] < bbox[2] and bbox[1] < bbox[3]):
        raise HeightCandidateError("candidate AOI bbox is invalid")
    if not (
        source_bbox[0] <= bbox[0] < bbox[2] <= source_bbox[2]
        and source_bbox[1] <= bbox[1] < bbox[3] <= source_bbox[3]
    ):
        raise HeightCandidateError("source tile does not contain the AOI")
    if target.get("feature_count") != 65 or target.get("height_non_null_count") != 0:
        raise HeightCandidateError("controlled target completeness metadata mismatch")
    if matching.get("primary_iou_threshold") != PRIMARY_IOU_THRESHOLD:
        raise HeightCandidateError("primary IoU threshold must be exactly 0.5")
    if (
        matching.get("operation")
        != "AOI_SELECT_THEN_FULL_GEOMETRY_METRIC_OVERLAP_ANALYSIS"
    ):
        raise HeightCandidateError("candidate matching operation differs from frozen contract")
    output_path = matching.get("candidate_output_path")
    if output_path != "data/candidates/shipai_3d_globfp_overture_height_matches.json":
        raise HeightCandidateError("candidate output path differs from the frozen contract")
    return bbox, str(output_path)


def _audit_official_metadata(candidate: dict[str, Any], project_root: Path) -> list[dict[str, Any]]:
    records = candidate.get("source_release", {}).get("official_metadata")
    if not isinstance(records, list) or len(records) < 2:
        raise HeightCandidateError("official release metadata fingerprints are missing")
    audited: list[dict[str, Any]] = []
    roles: set[str] = set()
    parsed_json: dict[str, dict[str, Any]] = {}
    world_grid_path: Path | None = None
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise HeightCandidateError(f"official metadata record {index} is not an object")
        role = record.get("role")
        if not isinstance(role, str) or role in roles:
            raise HeightCandidateError("official metadata roles must be unique strings")
        roles.add(role)
        path = _controlled_path(
            project_root, record.get("local_path"), f"official metadata {role}"
        )
        raw = path.read_bytes()
        if len(raw) != record.get("bytes") or sha256_bytes(raw) != record.get("sha256"):
            raise HeightCandidateError(f"official metadata fingerprint mismatch: {role}")
        media_type = record.get("media_type")
        if media_type == "application/json":
            parsed_json[role] = _load_object(path, f"official metadata {role}")
        elif media_type in {"application/zip", "application/x-zip-compressed"}:
            try:
                with zipfile.ZipFile(path) as metadata_zip:
                    for info in metadata_zip.infolist():
                        pure = PurePosixPath(info.filename)
                        if (
                            pure.is_absolute()
                            or ".." in pure.parts
                            or "\\" in info.filename
                            or info.is_dir()
                            or info.flag_bits & 0x1
                        ):
                            raise HeightCandidateError(
                                f"unsafe official metadata ZIP member: {info.filename!r}"
                            )
                    bad = metadata_zip.testzip()
                    if bad is not None:
                        raise HeightCandidateError(
                            f"official metadata ZIP CRC failure at {bad!r}"
                        )
            except zipfile.BadZipFile as exc:
                raise HeightCandidateError(f"invalid official metadata ZIP: {role}") from exc
        else:
            raise HeightCandidateError(f"unsupported official metadata media type: {media_type!r}")
        if role == "WORLD_GRID_INDEX":
            world_grid_path = path
        audited.append(
            {
                "role": role,
                "path": record["local_path"],
                "bytes": len(raw),
                "sha256": sha256_bytes(raw),
                "media_type": media_type,
            }
        )
    expected_roles = {
        "FIGSHARE_ARTICLE_V4_JSON",
        "ZENODO_RECORD_JSON",
        "WORLD_GRID_INDEX",
    }
    if roles != expected_roles:
        raise HeightCandidateError(
            f"official metadata roles mismatch: expected {sorted(expected_roles)}, got {sorted(roles)}"
        )
    figshare = parsed_json.get("FIGSHARE_ARTICLE_V4_JSON")
    if not isinstance(figshare, dict):
        raise HeightCandidateError("Figshare article metadata is missing")
    license_record = figshare.get("license")
    files = figshare.get("files")
    if (
        figshare.get("id") != 28_904_453
        or figshare.get("version") != 4
        or not isinstance(license_record, dict)
        or license_record.get("name") != "CC BY 4.0"
        or not isinstance(files, list)
    ):
        raise HeightCandidateError("Figshare article id/version/license/files mismatch")
    source_files = [item for item in files if isinstance(item, dict) and item.get("id") == 54_101_540]
    if len(source_files) != 1:
        raise HeightCandidateError("Figshare frozen source file id is missing/duplicated")
    source_file = source_files[0]
    if (
        source_file.get("name")
        != "2264_112.5_22.5_113.75_23.75_guangdongCN.zip"
        or source_file.get("size") != EXPECTED_ARCHIVE_BYTES
        or source_file.get("supplied_md5") != EXPECTED_ARCHIVE_MD5
        or source_file.get("computed_md5") != EXPECTED_ARCHIVE_MD5
        or source_file.get("mimetype") != "application/zip"
        or source_file.get("download_url")
        != "https://ndownloader.figshare.com/files/54101540"
    ):
        raise HeightCandidateError("Figshare frozen source-file metadata mismatch")
    zenodo = parsed_json.get("ZENODO_RECORD_JSON")
    if not isinstance(zenodo, dict):
        raise HeightCandidateError("Zenodo release metadata is missing")
    zenodo_files = zenodo.get("files")
    if (
        zenodo.get("id") != 15_487_037
        or zenodo.get("metadata", {}).get("license", {}).get("id") != "cc-by-4.0"
        or not isinstance(zenodo_files, list)
    ):
        raise HeightCandidateError("Zenodo record id/license/files mismatch")
    grid_files = [
        item for item in zenodo_files if isinstance(item, dict) and item.get("key") == "world_grid.zip"
    ]
    if (
        len(grid_files) != 1
        or grid_files[0].get("size") != 78_687
        or grid_files[0].get("checksum") != "md5:3ed15573612b1aa423c131637768db52"
    ):
        raise HeightCandidateError("Zenodo world_grid metadata mismatch")
    if world_grid_path is None:
        raise HeightCandidateError("world_grid fingerprint path is missing")
    _validate_world_grid(world_grid_path, candidate)
    return audited


def _validate_world_grid(path: Path, candidate: dict[str, Any]) -> None:
    """Bind grid ID 2264 to its exact official WGS84 tile and the AOI."""
    with zipfile.ZipFile(path) as archive:
        names = {PurePosixPath(info.filename).name: info for info in archive.infolist()}
        required = {"world_grid.dbf", "world_grid.shp", "world_grid.prj"}
        if not required.issubset(names):
            raise HeightCandidateError("world_grid lacks DBF/SHP/PRJ members")
        if archive.read(names["world_grid.prj"]).decode("ascii") != EXPECTED_PRJ:
            raise HeightCandidateError("world_grid PRJ is not the frozen WGS84 definition")
        with archive.open(names["world_grid.dbf"]) as dbf, archive.open(
            names["world_grid.shp"]
        ) as shp:
            raw = _read_exact(dbf, 32, "world_grid DBF header")
            version, _y, _m, _d, record_count, header_len, record_len = struct.unpack(
                "<BBBBIHH20x", raw
            )
            if (version, record_count, header_len, record_len) != (3, 2555, 65, 11):
                raise HeightCandidateError("world_grid DBF header mismatch")
            descriptor = _read_exact(dbf, 32, "world_grid DBF field")
            if (
                descriptor[:11].split(b"\0", 1)[0] != b"grid_ID"
                or chr(descriptor[11]) != "N"
                or descriptor[16] != 10
                or _read_exact(dbf, 1, "world_grid DBF marker") != b"\r"
            ):
                raise HeightCandidateError("world_grid grid_ID field mismatch")
            shp_header = _read_exact(shp, 100, "world_grid SHP header")
            if (
                struct.unpack_from(">i", shp_header, 0)[0] != 9994
                or struct.unpack_from("<i", shp_header, 28)[0] != 1000
                or struct.unpack_from("<i", shp_header, 32)[0] != 5
            ):
                raise HeightCandidateError("world_grid SHP header mismatch")
            found: list[tuple[float, float, float, float]] = []
            for index in range(record_count):
                record = _read_exact(dbf, record_len, "world_grid DBF record")
                rec_header = _read_exact(shp, 8, "world_grid SHP record header")
                record_number, length_words = struct.unpack(">ii", rec_header)
                if record_number != index + 1 or length_words < 18:
                    raise HeightCandidateError("world_grid SHP record sequence mismatch")
                content = _read_exact(shp, length_words * 2, "world_grid SHP record")
                try:
                    grid_id = int(record[1:11].decode("ascii").strip())
                except ValueError as exc:
                    raise HeightCandidateError("world_grid grid_ID is not an integer") from exc
                if grid_id == 2264:
                    if struct.unpack_from("<i", content, 0)[0] != 5:
                        raise HeightCandidateError("world_grid 2264 is not a Polygon")
                    found.append(struct.unpack_from("<4d", content, 4))
            if len(found) != 1:
                raise HeightCandidateError("world_grid must contain grid_ID 2264 exactly once")
    expected_bbox = (112.5, 22.5, 113.75, 23.75)
    if found[0] != expected_bbox:
        raise HeightCandidateError(f"world_grid 2264 bbox mismatch: {found[0]!r}")
    aoi = candidate["area_of_interest"]["bbox"]
    if not (
        expected_bbox[0] <= float(aoi["west"]) < float(aoi["east"]) <= expected_bbox[2]
        and expected_bbox[1] <= float(aoi["south"]) < float(aoi["north"]) <= expected_bbox[3]
    ):
        raise HeightCandidateError("world_grid tile 2264 does not contain candidate AOI")


def _zip_members(archive_path: Path, member_count: int) -> tuple[zipfile.ZipFile, dict[str, zipfile.ZipInfo]]:
    try:
        archive = zipfile.ZipFile(archive_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise HeightCandidateError(f"invalid source ZIP: {exc}") from exc
    infos = archive.infolist()
    if len(infos) != member_count:
        archive.close()
        raise HeightCandidateError("source ZIP member count mismatch")
    by_suffix: dict[str, zipfile.ZipInfo] = {}
    stems: set[str] = set()
    for info in infos:
        pure = PurePosixPath(info.filename)
        if (
            not info.filename
            or "\\" in info.filename
            or pure.is_absolute()
            or ".." in pure.parts
            or len(pure.parts) != 1
            or info.is_dir()
            or info.flag_bits & 0x1
            or ((info.external_attr >> 16) & 0o170000) == 0o120000
        ):
            archive.close()
            raise HeightCandidateError(f"unsafe ZIP member: {info.filename!r}")
        suffix = pure.suffix.lower()
        if suffix not in EXPECTED_MEMBER_SIZES or suffix in by_suffix:
            archive.close()
            raise HeightCandidateError(f"unexpected/duplicate ZIP member: {info.filename!r}")
        if info.file_size != EXPECTED_MEMBER_SIZES[suffix]:
            archive.close()
            raise HeightCandidateError(f"ZIP member size mismatch for {suffix}")
        if info.compress_size < 1 or info.file_size > 600_000_000:
            archive.close()
            raise HeightCandidateError(f"ZIP member size is outside bounded policy: {suffix}")
        stems.add(pure.stem)
        by_suffix[suffix] = info
    if set(by_suffix) != set(EXPECTED_MEMBER_SIZES) or len(stems) != 1:
        archive.close()
        raise HeightCandidateError("ZIP is not one complete flat shapefile component set")
    if sum(info.file_size for info in infos) > 800_000_000:
        archive.close()
        raise HeightCandidateError("ZIP uncompressed bytes exceed bounded policy")
    return archive, by_suffix


def _parse_dbf_header(handle: BinaryIO) -> tuple[int, int, list[tuple[str, str, int, int]]]:
    raw = _read_exact(handle, 32, "DBF header")
    version, _year, _month, _day, records, header_len, record_len = struct.unpack(
        "<BBBBIHH20x", raw
    )
    if version != 3 or records != EXPECTED_FEATURES or header_len != 97 or record_len != 49:
        raise HeightCandidateError("DBF header/version/count/record-size mismatch")
    fields: list[tuple[str, str, int, int]] = []
    consumed = 32
    while consumed < header_len:
        first = _read_exact(handle, 1, "DBF field marker")
        consumed += 1
        if first == b"\r":
            break
        descriptor = first + _read_exact(handle, 31, "DBF field descriptor")
        consumed += 31
        name = descriptor[:11].split(b"\0", 1)[0].decode("ascii")
        fields.append((name, chr(descriptor[11]), descriptor[16], descriptor[17]))
    if consumed != header_len or fields != [("Height", "N", 24, 15), ("id", "N", 24, 15)]:
        raise HeightCandidateError(f"DBF field contract mismatch: {fields!r}")
    return records, record_len, fields


def _dbf_number(raw: bytes, label: str, *, nullable: bool) -> float | None:
    text = raw.decode("ascii").strip()
    # dBASE numeric nulls may be blank or an all-asterisk sentinel. The frozen
    # source uses the latter for its non-authoritative ``id`` field.
    if not text or (nullable and set(text) == {"*"}):
        if nullable:
            return None
        raise HeightCandidateError(f"missing {label}")
    try:
        value = float(text)
    except ValueError as exc:
        raise HeightCandidateError(f"invalid numeric {label}") from exc
    if not math.isfinite(value):
        raise HeightCandidateError(f"non-finite {label}")
    return value


def _overlaps_bbox(bounds: Iterable[float], aoi: tuple[float, float, float, float]) -> bool:
    xmin, ymin, xmax, ymax = bounds
    return xmax >= aoi[0] and xmin <= aoi[2] and ymax >= aoi[1] and ymin <= aoi[3]


def _parse_polygon(content: bytes, record_index: int) -> list[list[tuple[float, float]]]:
    if len(content) < 44 or struct.unpack_from("<i", content, 0)[0] != 5:
        raise HeightCandidateError(f"source record {record_index} is not a Polygon")
    num_parts, num_points = struct.unpack_from("<ii", content, 36)
    if num_parts < 1 or num_points < 4 or num_parts > num_points:
        raise HeightCandidateError(f"invalid polygon counts at source record {record_index}")
    required = 44 + 4 * num_parts + 16 * num_points
    if len(content) < required:
        raise HeightCandidateError(f"truncated polygon at source record {record_index}")
    parts = list(struct.unpack_from(f"<{num_parts}i", content, 44)) + [num_points]
    if parts[0] != 0 or any(a >= b for a, b in zip(parts, parts[1:])):
        raise HeightCandidateError(f"invalid part offsets at source record {record_index}")
    point_offset = 44 + 4 * num_parts
    points = [
        struct.unpack_from("<dd", content, point_offset + 16 * index)
        for index in range(num_points)
    ]
    if any(not math.isfinite(v) for point in points for v in point):
        raise HeightCandidateError(f"non-finite coordinate at source record {record_index}")
    rings: list[list[tuple[float, float]]] = []
    for start, end in zip(parts, parts[1:]):
        ring = points[start:end]
        if len(ring) < 4 or ring[0] != ring[-1]:
            raise HeightCandidateError(f"unclosed/short ring at source record {record_index}")
        rings.append(ring)
    return rings


def _rings_to_geometry(rings: list[list[tuple[float, float]]], geometry_api: dict[str, Any]) -> Any:
    Polygon = geometry_api["Polygon"]
    MultiPolygon = geometry_api["MultiPolygon"]
    # ESRI shapefile outer rings are clockwise. Assign each counter-clockwise
    # hole to the smallest containing outer ring; reject orphan holes.
    def signed_area(ring: list[tuple[float, float]]) -> float:
        return 0.5 * sum(
            x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:])
        )

    outers = [ring for ring in rings if signed_area(ring) < 0]
    holes = [ring for ring in rings if signed_area(ring) >= 0]
    if not outers:
        raise HeightCandidateError("source polygon has no clockwise outer ring")
    assignments: list[list[list[tuple[float, float]]]] = [[] for _ in outers]
    outer_polygons = [Polygon(ring) for ring in outers]
    for hole in holes:
        point = Polygon(hole).representative_point()
        containers = [
            (poly.area, index) for index, poly in enumerate(outer_polygons) if poly.contains(point)
        ]
        if not containers:
            raise HeightCandidateError("source polygon contains an orphan hole ring")
        assignments[min(containers)[1]].append(hole)
    polygons = [Polygon(shell, assignments[index]) for index, shell in enumerate(outers)]
    geometry = polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)
    if geometry.is_empty or not geometry.is_valid or geometry.area <= 0:
        raise HeightCandidateError("source polygon fails topology/positive-area QC")
    return geometry


def _geometry_dependencies() -> dict[str, Any]:
    try:
        from pyproj import Transformer
        from shapely.geometry import MultiPolygon, Polygon, box, mapping, shape
        from shapely.ops import transform
    except ImportError as exc:
        raise HeightCandidateError(
            "height candidate overlap requires the optional geospatial dependencies; "
            "install with `pip install -e '.[height-adapter]'`"
        ) from exc
    return {
        "Transformer": Transformer,
        "MultiPolygon": MultiPolygon,
        "Polygon": Polygon,
        "box": box,
        "mapping": mapping,
        "shape": shape,
        "transform": transform,
    }


def _scan_archive(
    archive: zipfile.ZipFile,
    members: dict[str, zipfile.ZipInfo],
    aoi: tuple[float, float, float, float],
    geometry_api: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if archive.read(members[".cpg"]) != b"ISO-8859-1":
        raise HeightCandidateError("CPG encoding must be exactly ISO-8859-1")
    try:
        prj = archive.read(members[".prj"]).decode("ascii")
    except UnicodeDecodeError as exc:
        raise HeightCandidateError("PRJ is not ASCII") from exc
    if prj != EXPECTED_PRJ:
        raise HeightCandidateError("PRJ does not match the frozen WGS84 definition")
    # Reading SHX to EOF validates its CRC without extracting it.
    with archive.open(members[".shx"]) as shx:
        shx_header = _read_exact(shx, 100, "SHX header")
        if struct.unpack_from(">i", shx_header, 0)[0] != 9994:
            raise HeightCandidateError("invalid SHX file code")
        for _ in iter(lambda: shx.read(4 * 1024 * 1024), b""):
            pass

    selected: list[dict[str, Any]] = []
    tile_height_null = 0
    tile_height_nonpositive = 0
    record_count = 0
    with archive.open(members[".dbf"]) as dbf, archive.open(members[".shp"]) as shp:
        dbf_records, dbf_record_len, _fields = _parse_dbf_header(dbf)
        shp_header = _read_exact(shp, 100, "SHP header")
        if (
            struct.unpack_from(">i", shp_header, 0)[0] != 9994
            or struct.unpack_from("<i", shp_header, 28)[0] != 1000
            or struct.unpack_from("<i", shp_header, 32)[0] != 5
            or struct.unpack_from(">i", shp_header, 24)[0] * 2 != members[".shp"].file_size
        ):
            raise HeightCandidateError("SHP header/code/type/length mismatch")
        shp_bounds = struct.unpack_from("<4d", shp_header, 36)
        if not _overlaps_bbox(shp_bounds, aoi):
            raise HeightCandidateError("SHP header bbox does not overlap the AOI")
        while True:
            rec_header = shp.read(8)
            if not rec_header:
                break
            if len(rec_header) != 8:
                raise HeightCandidateError("truncated SHP record header")
            record_number, length_words = struct.unpack(">ii", rec_header)
            if record_number != record_count + 1 or length_words < 2:
                raise HeightCandidateError("SHP record numbering/length mismatch")
            content = _read_exact(shp, length_words * 2, "SHP record")
            dbf_record = _read_exact(dbf, dbf_record_len, "DBF record")
            if dbf_record[:1] not in {b" ", b"*"}:
                raise HeightCandidateError("invalid DBF deletion flag")
            if dbf_record[:1] == b"*":
                raise HeightCandidateError("deleted DBF records are not allowed in frozen tile")
            height = _dbf_number(dbf_record[1:25], "Height", nullable=True)
            source_dbf_id = _dbf_number(dbf_record[25:49], "id", nullable=True)
            if height is None:
                tile_height_null += 1
            elif height <= 0:
                tile_height_nonpositive += 1
            shape_type = struct.unpack_from("<i", content, 0)[0]
            if shape_type == 5 and len(content) >= 36:
                bounds = struct.unpack_from("<4d", content, 4)
                if _overlaps_bbox(bounds, aoi):
                    rings = _parse_polygon(content, record_count)
                    geometry = _rings_to_geometry(rings, geometry_api)
                    aoi_geometry = geometry_api["box"](*aoi)
                    if geometry.intersects(aoi_geometry):
                        if height is None or height <= 0:
                            raise HeightCandidateError(
                                f"AOI source record {record_count} has missing/nonpositive Height"
                            )
                        clipped = geometry.intersection(aoi_geometry)
                        if clipped.is_empty or clipped.area <= 0 or not clipped.is_valid:
                            raise HeightCandidateError(
                                f"AOI clip geometry failed at source record {record_count}"
                            )
                        selected.append(
                            {
                                "record_index_zero_based": record_count,
                                "source_id": f"record_index:{record_count}",
                                "source_identity_scheme": (
                                    "SOURCE_RECORD_INDEX_STABLE_WITHIN_FROZEN_ARCHIVE"
                                ),
                                "dbf_id": source_dbf_id,
                                "height_m": float(height),
                                "geometry": geometry,
                                "clipped_geometry": clipped,
                            }
                        )
            elif shape_type != 0:
                raise HeightCandidateError(f"unexpected shape type {shape_type} at {record_count}")
            record_count += 1
        if record_count != dbf_records or record_count != EXPECTED_FEATURES:
            raise HeightCandidateError(
                f"SHP/DBF record count mismatch: shp={record_count}, dbf={dbf_records}"
            )
        trailer = dbf.read()
        if trailer not in {b"", b"\x1a"}:
            raise HeightCandidateError("unexpected DBF trailing bytes")
    if not selected:
        raise HeightCandidateError("AOI scan selected no source footprints")
    ids = [item["source_id"] for item in selected]
    if len(ids) != len(set(ids)):
        raise HeightCandidateError("duplicate stable source identities in AOI")
    heights = [item["height_m"] for item in selected]
    scan_qc = {
        "tile_record_count": record_count,
        "tile_height_null_count": tile_height_null,
        "tile_height_nonpositive_count": tile_height_nonpositive,
        "aoi_feature_count": len(selected),
        "aoi_finite_positive_height_count": len(heights),
        "height_min_m": min(heights),
        "height_median_m": statistics.median(heights),
        "height_mean_m": statistics.fmean(heights),
        "height_max_m": max(heights),
    }
    return selected, scan_qc


def _load_targets(
    path: Path, expected_sha256: str, expected_count: int, geometry_api: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual_hash != expected_sha256:
        raise HeightCandidateError("Overture target SHA-256 mismatch")
    data = _load_object(path, "Overture targets")
    if data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
        raise HeightCandidateError("Overture target must be a FeatureCollection")
    if len(data["features"]) != expected_count:
        raise HeightCandidateError("Overture target feature count mismatch")
    targets: list[dict[str, Any]] = []
    heights = 0
    floors = 0
    for index, feature in enumerate(data["features"]):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise HeightCandidateError(f"invalid Overture feature {index}")
        target_id = feature.get("id")
        properties = feature.get("properties")
        if not isinstance(target_id, str) or not target_id or not isinstance(properties, dict):
            raise HeightCandidateError(f"Overture feature {index} lacks stable id/properties")
        if properties.get("height_m") is not None:
            heights += 1
        if properties.get("num_floors") is not None:
            floors += 1
        try:
            geometry = geometry_api["shape"](feature.get("geometry"))
        except Exception as exc:
            raise HeightCandidateError(f"invalid Overture geometry {target_id}: {exc}") from exc
        if (
            geometry.geom_type not in {"Polygon", "MultiPolygon"}
            or geometry.is_empty
            or not geometry.is_valid
            or geometry.area <= 0
        ):
            raise HeightCandidateError(f"Overture geometry fails topology QC: {target_id}")
        targets.append({"target_id": target_id, "geometry": geometry})
    if len({item["target_id"] for item in targets}) != len(targets):
        raise HeightCandidateError("Overture target ids are not unique")
    return targets, {"height_non_null_count": heights, "floor_non_null_count": floors}


def _match(
    sources: list[dict[str, Any]],
    targets: list[dict[str, Any]],
    geometry_api: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    transformer = geometry_api["Transformer"].from_crs(
        "EPSG:4326", WORKING_CRS, always_xy=True
    )
    project = lambda geometry: geometry_api["transform"](transformer.transform, geometry)
    # AOI intersection selects the source records. Matching then compares both
    # preserved full geometries so boundary features use equal spatial support.
    projected_sources = [(source, project(source["geometry"])) for source in sources]
    projected_targets = [(target, project(target["geometry"])) for target in targets]
    all_pairs: list[dict[str, Any]] = []
    pairs_by_target: dict[str, list[dict[str, Any]]] = {
        target["target_id"]: [] for target in targets
    }
    for target, target_geometry in projected_targets:
        target_area = target_geometry.area
        if not math.isfinite(target_area) or target_area <= 0:
            raise HeightCandidateError(f"nonpositive projected target area: {target['target_id']}")
        for source, source_geometry in projected_sources:
            if not target_geometry.intersects(source_geometry):
                continue
            intersection_area = target_geometry.intersection(source_geometry).area
            if intersection_area <= 0:
                continue
            union_area = target_area + source_geometry.area - intersection_area
            iou = intersection_area / union_area
            coverage = intersection_area / target_area
            if not all(math.isfinite(value) for value in (iou, coverage)):
                raise HeightCandidateError("non-finite overlap metric")
            pair = {
                "target_id": target["target_id"],
                "source_id": source["source_id"],
                "height_m": source["height_m"],
                "iou": iou,
                "target_area_coverage": coverage,
            }
            pairs_by_target[target["target_id"]].append(pair)
            all_pairs.append(pair)
    for pairs in pairs_by_target.values():
        pairs.sort(key=lambda row: (-row["iou"], -row["target_area_coverage"], row["source_id"]))

    eligible = [pair for pair in all_pairs if pair["iou"] >= PRIMARY_IOU_THRESHOLD]
    eligible.sort(
        key=lambda row: (
            -row["iou"],
            -row["target_area_coverage"],
            row["target_id"],
            row["source_id"],
        )
    )
    assigned_targets: dict[str, dict[str, Any]] = {}
    assigned_sources: set[str] = set()
    for pair in eligible:
        if pair["target_id"] not in assigned_targets and pair["source_id"] not in assigned_sources:
            assigned_targets[pair["target_id"]] = pair
            assigned_sources.add(pair["source_id"])

    records: list[dict[str, Any]] = []
    ambiguous = 0
    for target in sorted(targets, key=lambda row: row["target_id"]):
        target_id = target["target_id"]
        pairs = pairs_by_target[target_id]
        if not pairs:
            record = {
                "target_id": target_id,
                "decision": "UNMATCHED",
                "source_id": None,
                "height_m": None,
                "best_iou": None,
                "target_area_coverage": None,
            }
        else:
            best = pairs[0]
            assigned = assigned_targets.get(target_id)
            if assigned is not None:
                best = assigned
                decision = "HIGH_CONFIDENCE_CANDIDATE"
            elif best["iou"] >= PRIMARY_IOU_THRESHOLD:
                decision = "AMBIGUOUS"
                ambiguous += 1
            else:
                decision = "BELOW_PRIMARY_IOU"
            record = {
                "target_id": target_id,
                "decision": decision,
                "source_id": best["source_id"],
                "height_m": best["height_m"],
                "best_iou": best["iou"],
                "target_area_coverage": best["target_area_coverage"],
            }
        records.append(record)

    best_pairs = [pairs[0] for pairs in pairs_by_target.values() if pairs]
    sensitivity = []
    for metric, key, thresholds in (
        ("BEST_IOU", "iou", (0.25, 0.5, 0.75)),
        ("TARGET_AREA_COVERAGE", "target_area_coverage", (0.5, 0.9)),
    ):
        for threshold in thresholds:
            sensitivity.append(
                {
                    "metric": metric,
                    "threshold": threshold,
                    "target_count": sum(pair[key] >= threshold for pair in best_pairs),
                }
            )
    stats = {
        "target_any_intersection_count": len(best_pairs),
        "matched_target_count": len(assigned_targets),
        "unmatched_target_count": len(targets) - len(best_pairs),
        "ambiguous_target_count": ambiguous,
        "intersection_pair_count": len(all_pairs),
        "threshold_sensitivity": sensitivity,
    }
    return records, stats


def _source_geojson(sources: list[dict[str, Any]], geometry_api: dict[str, Any]) -> dict[str, Any]:
    features = []
    for source in sorted(sources, key=lambda row: row["record_index_zero_based"]):
        features.append(
            {
                "type": "Feature",
                "id": source["source_id"],
                "geometry": geometry_api["mapping"](source["clipped_geometry"]),
                "properties": {
                    "source_record_index_zero_based": source["record_index_zero_based"],
                    "source_identity_scheme": source["source_identity_scheme"],
                    "source_dbf_id": source["dbf_id"],
                    "model_derived_height_m": source["height_m"],
                    "measurement_class": "MODEL_DERIVED_NOT_MEASURED",
                    "observation_year": 2020,
                    "selected_by": "INTERSECTS_EXACT_SCREENING_BBOX",
                    "geometry_is": "AOI_CLIPPED_SOURCE_FOOTPRINT",
                    # Preserve the exact source footprint alongside the clipped
                    # GeoJSON geometry. It is evidence, never target writeback.
                    "source_footprint_wgs84": geometry_api["mapping"](
                        source["geometry"]
                    ),
                    "source_footprint_preserved": True,
                },
            }
        )
    result = {
        "type": "FeatureCollection",
        "name": "shipai_3d_globfp_aoi_source_footprints",
        "crs": {"type": "name", "properties": {"name": "EPSG:4326"}},
        "features": features,
    }
    _finite_json(result, "source footprint subset")
    return result


def adapt_height_candidate(
    candidate_path: Path,
    project_root: Path,
) -> dict[str, Any]:
    """Return deterministic candidate/QC objects without writing or running a model."""
    project_root = project_root.resolve(strict=True)
    candidate_path = _contained_regular_file(candidate_path, project_root, "candidate fixture")
    if hashlib.sha256(candidate_path.read_bytes()).hexdigest() != EXPECTED_CANDIDATE_SHA256:
        raise HeightCandidateError("candidate fixture SHA-256 does not match the frozen contract")
    candidate = _load_object(candidate_path, "height candidate")
    aoi, logical_output_path = _validate_candidate(candidate)
    metadata_qc = _audit_official_metadata(candidate, project_root)
    archive_path = _controlled_path(project_root, candidate["archive"]["local_path"], "archive")
    target_path = _controlled_path(
        project_root, candidate["target_footprints"]["local_path"], "target footprints"
    )
    archive_sha256, archive_md5, archive_bytes = _hash_archive(archive_path)
    if (archive_sha256, archive_md5, archive_bytes) != (
        EXPECTED_ARCHIVE_SHA256,
        EXPECTED_ARCHIVE_MD5,
        EXPECTED_ARCHIVE_BYTES,
    ):
        raise HeightCandidateError("archive bytes/MD5/SHA-256 do not match frozen source")

    geometry_api = _geometry_dependencies()
    archive, members = _zip_members(archive_path, candidate["archive"]["member_count"])
    try:
        sources, scan_qc = _scan_archive(archive, members, aoi, geometry_api)
    finally:
        archive.close()
    targets, target_qc = _load_targets(
        target_path,
        candidate["target_footprints"]["sha256"],
        candidate["target_footprints"]["feature_count"],
        geometry_api,
    )
    if target_qc != {
        "height_non_null_count": candidate["target_footprints"]["height_non_null_count"],
        "floor_non_null_count": candidate["target_footprints"]["floor_non_null_count"],
    }:
        raise HeightCandidateError("target height/floor completeness metadata mismatch")
    records, match_qc = _match(sources, targets, geometry_api)
    footprint_subset = _source_geojson(sources, geometry_api)
    footprint_bytes = _json_bytes(footprint_subset)
    footprint_sha256 = sha256_bytes(footprint_bytes)

    result = copy.deepcopy(candidate)
    result["candidate_id"] = "shipai-3d-globfp-2264-match-qc-20260812"
    result["title"] = "石牌 3D-GloBFP 建筑高度候选：离线匹配 QC 完成、仿真仍阻断"
    result["status"] = STATUS
    result["coverage"] = {
        "tile_contains_aoi": True,
        "planned_clip_path": CLIP_LOGICAL_PATH,
        "aoi_clip_status": "QC_COMPLETE",
        "aoi_clip_path": CLIP_LOGICAL_PATH,
        "aoi_clip_sha256": footprint_sha256,
        "aoi_feature_count": scan_qc["aoi_feature_count"],
        "aoi_height_completeness": 1.0,
    }
    heights = [source["height_m"] for source in sources]
    result["matching"] = {
        "status": "QC_COMPLETE",
        "operation": "AOI_SELECT_THEN_FULL_GEOMETRY_METRIC_OVERLAP_ANALYSIS",
        "working_crs": WORKING_CRS,
        "candidate_output_path": logical_output_path,
        "assignment_rule": "MAX_IOU_WITH_GLOBAL_ONE_TO_ONE_CONFLICT_CHECK",
        "primary_iou_threshold": PRIMARY_IOU_THRESHOLD,
        "threshold_status": "SCREENING_ONLY_NOT_SCIENTIFICALLY_VALIDATED",
        "aoi_source_feature_count": len(sources),
        "target_any_intersection_count": match_qc["target_any_intersection_count"],
        "matched_target_count": match_qc["matched_target_count"],
        "unmatched_target_count": match_qc["unmatched_target_count"],
        "ambiguous_target_count": match_qc["ambiguous_target_count"],
        "threshold_sensitivity": match_qc["threshold_sensitivity"],
        "aoi_height_summary_m": {
            "minimum": min(heights),
            "median": statistics.median(heights),
            "mean": statistics.fmean(heights),
            "maximum": max(heights),
            "finite_positive_count": len(heights),
        },
        "candidate_records": records,
        "silent_imputation": False,
        "writeback_to_target": False,
        "admission_policy": "REPORT_CANDIDATES_ONLY_NO_HEIGHT_PROMOTION",
    }
    result["quality_gates"]["fail_closed_reasons"] = [
        "MATCH_THRESHOLD_IS_SCREENING_ONLY_NOT_SCIENTIFICALLY_VALIDATED",
        "SHIPAI_HEIGHT_VALIDATION_NOT_PERFORMED",
        "LICENSE_COMBINATION_REVIEW_NOT_COMPLETE",
        "ROOF_STATISTIC_AND_LOCAL_ERROR_UNKNOWN",
        "CANDIDATE_NOT_PROMOTED_TO_CONTROLLED_SIMULATION_ASSET",
    ]
    result["limitations"] = list(result["limitations"]) + [
        "匹配在 EPSG:32649 中计算；0.5 IoU 仅生成高置信筛选候选，不是科学验证或高度赋值。",
        "源身份使用稳定的 zero-based SHP/DBF record index，因为冻结源 DBF id 可为空。",
        "AOI GeoJSON 的主 geometry 是 bbox 裁剪结果，完整源 footprint 仅作为嵌套证据保留；匹配使用双方完整 geometry。",
        "完整瓦片扫描发现 9 条 AOI 外非正 Height；1.0 完整率只适用于本 AOI 的 115 条有限正值记录，不代表 3,671,859 条瓦片记录全部完整。",
    ]
    _finite_json(result, "height candidate result")
    return {
        "adapter_status": STATUS,
        "simulation_eligibility": ELIGIBILITY,
        "network_access_performed": False,
        "model_invoked": False,
        "run_created": False,
        "target_writeback_performed": False,
        "candidate": result,
        "source_footprint_subset": footprint_subset,
        "qc": {
            "archive": {
                "bytes": archive_bytes,
                "sha256": archive_sha256,
                "md5": archive_md5,
                "member_count": len(members),
                "uncompressed_bytes": sum(info.file_size for info in members.values()),
                "safe_flat_members": True,
                "crc_stream_read_complete": True,
                "prj": "EPSG:4326_WGS84_VERIFIED",
                "cpg": "ISO-8859-1",
                "dbf_fields": ["Height:N(24,15)", "id:N(24,15)"],
            },
            "scan": scan_qc,
            "target": target_qc,
            "matching": match_qc,
            "source_identity_scheme": "SOURCE_RECORD_INDEX_STABLE_WITHIN_FROZEN_ARCHIVE",
            "official_metadata": metadata_qc,
            "working_crs": WORKING_CRS,
            "primary_iou_threshold": PRIMARY_IOU_THRESHOLD,
            "threshold_is_scientifically_validated": False,
        },
        "artifacts": {
            "candidate_logical_path": logical_output_path,
            "source_footprint_subset_logical_path": CLIP_LOGICAL_PATH,
            "source_footprint_subset_sha256": footprint_sha256,
            "source_footprint_subset_bytes": len(footprint_bytes),
        },
    }


def _safe_output_dir(output_dir: Path) -> Path:
    lexical = Path(os.path.abspath(output_dir))
    cursor = Path(lexical.anchor)
    for part in lexical.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise HeightCandidateError("output path contains a symbolic link")
    try:
        resolved = lexical.resolve(strict=True)
    except FileNotFoundError as exc:
        raise HeightCandidateError("output directory must already exist") from exc
    if not resolved.is_dir():
        raise HeightCandidateError("output path is not a directory")
    return resolved


def write_height_candidate_artifacts(report: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    """Write two fixed deterministic files, refusing symlinks and overwrite."""
    directory = _safe_output_dir(output_dir)
    candidate_path = directory / "shipai_3d_globfp_overture_height_matches.json"
    footprints_path = directory / "shipai_3d_globfp_aoi_source_footprints.geojson"
    for path in (candidate_path, footprints_path):
        if path.exists() or path.is_symlink():
            raise HeightCandidateError(f"refusing to overwrite output artifact: {path.name}")
    footprint_bytes = _json_bytes(report["source_footprint_subset"])
    if sha256_bytes(footprint_bytes) != report["candidate"]["coverage"]["aoi_clip_sha256"]:
        raise HeightCandidateError("internal source-footprint artifact hash mismatch")
    candidate_bytes = _json_bytes(report["candidate"])
    # Exclusive create prevents a race from silently replacing an artifact.
    try:
        with footprints_path.open("xb") as handle:
            handle.write(footprint_bytes)
        with candidate_path.open("xb") as handle:
            handle.write(candidate_bytes)
    except Exception:
        # Do not delete evidence after a partial failure. The caller receives a
        # nonzero status and can inspect whichever exclusive-create succeeded.
        raise
    return {
        "candidate": {
            "path": str(candidate_path),
            "bytes": len(candidate_bytes),
            "sha256": sha256_bytes(candidate_bytes),
        },
        "source_footprint_subset": {
            "path": str(footprints_path),
            "bytes": len(footprint_bytes),
            "sha256": sha256_bytes(footprint_bytes),
        },
    }
