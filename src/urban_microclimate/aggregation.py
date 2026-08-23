"""Time-weighted minute/hour/day products from stable internal model steps."""

from __future__ import annotations

from typing import Any


WINDOWS_SECONDS = {"minute": 60.0, "hour": 3600.0, "day": 86400.0}

_MEAN_FIELDS = {
    "air_temperature_time_mean_c": "air_temperature_mean_c",
    "surface_temperature_time_mean_c": "surface_temperature_mean_c",
    "relative_humidity_time_mean": "relative_humidity_mean",
    "evaporation_flux_time_mean_kg_m2_s": "evaporation_rate_mean_kg_m2_s",
    "precipitation_flux_time_mean_kg_m2_s": "precipitation_rate_kg_m2_s",
    "runoff_flux_time_mean_kg_m2_s": "runoff_rate_mean_kg_m2_s",
    "solar_time_mean_w_m2": "solar_w_m2",
}

_MIN_FIELDS = {
    "air_temperature_min_c": "air_temperature_min_c",
    "surface_temperature_min_c": "surface_temperature_min_c",
    "relative_humidity_min": "relative_humidity_min",
}

_MAX_FIELDS = {
    "air_temperature_max_c": "air_temperature_max_c",
    "surface_temperature_max_c": "surface_temperature_max_c",
    "relative_humidity_max": "relative_humidity_max",
}

_EXTENSIVE_FIELDS = {
    "cumulative_evaporation_kg_m2": "total_evaporation_mean_kg_m2",
    "bare_evaporation_kg_m2": "bare_evaporation_mean_kg_m2",
    "vegetation_transpiration_external_supply_kg_m2": (
        "vegetation_transpiration_external_supply_mean_kg_m2"
    ),
    "precipitation_input_kg_m2": "precipitation_input_mean_kg_m2",
    "bucket_overflow_runoff_kg_m2": "bucket_overflow_runoff_mean_kg_m2",
}


def _new_accumulator(window_index: int, window_seconds: float) -> dict[str, Any]:
    return {
        "window_index": window_index,
        "window_start_seconds": window_index * window_seconds,
        "last_end_seconds": window_index * window_seconds,
        "duration_seconds": 0.0,
        "sample_contributions": 0,
        "weighted": {name: 0.0 for name in _MEAN_FIELDS},
        "minimum": {name: float("inf") for name in _MIN_FIELDS},
        "maximum": {name: float("-inf") for name in _MAX_FIELDS},
        "extensive": {name: 0.0 for name in _EXTENSIVE_FIELDS},
    }


def _finish(
    scale: str,
    window_seconds: float,
    accumulator: dict[str, Any],
) -> dict[str, float | int | str | bool]:
    duration = float(accumulator["duration_seconds"])
    if duration <= 0:
        raise ValueError("cannot finalize an empty aggregation window")
    start = float(accumulator["window_start_seconds"])
    complete = abs(duration - window_seconds) <= max(1.0e-9, window_seconds * 1.0e-12)
    reported_duration = window_seconds if complete else duration
    reported_end = start + window_seconds if complete else float(accumulator["last_end_seconds"])
    result: dict[str, float | int | str | bool] = {
        "scale": scale,
        "window_index": int(accumulator["window_index"]),
        "window_start_seconds": start,
        "window_end_seconds": reported_end,
        "duration_seconds": reported_duration,
        "nominal_window_seconds": window_seconds,
        "sample_contributions": int(accumulator["sample_contributions"]),
        "partial_window": not complete,
        "quality_flags": (
            "SYNTHETIC_INPUT|SIMPLIFIED_PHYSICS|POST_UPDATE_PIECEWISE_CONSTANT_MEAN|"
            "PRE_POST_ENDPOINT_EXTREMA|"
        )
        + ("COMPLETE_WINDOW" if complete else "PARTIAL_WINDOW"),
    }
    for output_name, value in accumulator["weighted"].items():
        result[output_name] = float(value / duration)
    for output_name, value in accumulator["minimum"].items():
        result[output_name] = float(value)
    for output_name, value in accumulator["maximum"].items():
        result[output_name] = float(value)
    for output_name, value in accumulator["extensive"].items():
        result[output_name] = float(value)
    return result


def aggregate_internal_steps(
    steps: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Split internal-step samples across fixed windows and time-weight them.

    State samples are the post-update values for an explicit internal step and
    are treated as piecewise constant over that step. Extensive water amounts
    are divided in proportion to temporal overlap if a step crosses a window.
    """
    products: dict[str, dict[str, Any]] = {}
    for scale, window_seconds in WINDOWS_SECONDS.items():
        records: list[dict[str, float | int | str | bool]] = []
        accumulator: dict[str, Any] | None = None
        for step in steps:
            start = float(step["start_seconds"])
            end = float(step["end_seconds"])
            # Explicit stepping can accumulate a few ulps at exact clock
            # boundaries. Snap only values already within a tight tolerance.
            for label, value in (("start", start), ("end", end)):
                nearest = round(value / window_seconds) * window_seconds
                if abs(value - nearest) <= max(1.0e-9, window_seconds * 1.0e-12):
                    if label == "start":
                        start = nearest
                    else:
                        end = nearest
            step_duration = end - start
            if step_duration <= 0:
                raise ValueError("internal diagnostic step has non-positive duration")
            cursor = start
            while cursor < end - 1.0e-9:
                window_index = int(cursor // window_seconds)
                if accumulator is None:
                    accumulator = _new_accumulator(window_index, window_seconds)
                elif int(accumulator["window_index"]) != window_index:
                    records.append(_finish(scale, window_seconds, accumulator))
                    accumulator = _new_accumulator(window_index, window_seconds)
                boundary = (window_index + 1) * window_seconds
                overlap = min(end, boundary) - cursor
                fraction = overlap / step_duration
                accumulator["duration_seconds"] += overlap
                accumulator["last_end_seconds"] = cursor + overlap
                accumulator["sample_contributions"] += 1
                for output_name, input_name in _MEAN_FIELDS.items():
                    accumulator["weighted"][output_name] += float(step[input_name]) * overlap
                for output_name, input_name in _MIN_FIELDS.items():
                    accumulator["minimum"][output_name] = min(
                        accumulator["minimum"][output_name], float(step[input_name])
                    )
                for output_name, input_name in _MAX_FIELDS.items():
                    accumulator["maximum"][output_name] = max(
                        accumulator["maximum"][output_name], float(step[input_name])
                    )
                for output_name, input_name in _EXTENSIVE_FIELDS.items():
                    accumulator["extensive"][output_name] += float(step[input_name]) * fraction
                cursor += overlap
                if abs(cursor - boundary) <= 1.0e-9:
                    records.append(_finish(scale, window_seconds, accumulator))
                    accumulator = None
        if accumulator is not None:
            records.append(_finish(scale, window_seconds, accumulator))
        products[scale] = {
            "window_seconds": window_seconds,
            "record_count": len(records),
            "method": (
                "Post-update internal-step states and fluxes are piecewise constant and "
                "time-weighted; extensive water amounts are overlap-weighted at boundaries. "
                "Min/max are extrema of both pre/post endpoints for every internal step "
                "overlapping the window, not continuous-time extrema."
            ),
            "units": {
                "temperature": "degree C",
                "relative_humidity": "fraction",
                "evaporation_precipitation_runoff_flux": "kg m-2 s-1",
                "cumulative_water": "kg m-2",
                "solar": "W m-2",
                "time": "s",
            },
            "records": records,
        }
    return products
