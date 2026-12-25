"""GCJ-02 and WGS-84 conversion for the Android mock provider."""

from __future__ import annotations

import math


PI = math.pi
AXIS = 6378245.0
EE = 0.00669342162296594323


def _out_of_china(longitude: float, latitude: float) -> bool:
    return (
        longitude < 72.004
        or longitude > 137.8347
        or latitude < 0.8293
        or latitude > 55.8271
    )


def _transform_latitude(x: float, y: float) -> float:
    result = (
        -100.0
        + 2.0 * x
        + 3.0 * y
        + 0.2 * y * y
        + 0.1 * x * y
        + 0.2 * math.sqrt(abs(x))
    )
    result += (
        20.0 * math.sin(6.0 * x * PI) + 20.0 * math.sin(2.0 * x * PI)
    ) * 2.0 / 3.0
    result += (
        20.0 * math.sin(y * PI) + 40.0 * math.sin(y / 3.0 * PI)
    ) * 2.0 / 3.0
    result += (
        160.0 * math.sin(y / 12.0 * PI) + 320.0 * math.sin(y * PI / 30.0)
    ) * 2.0 / 3.0
    return result


def _transform_longitude(x: float, y: float) -> float:
    result = (
        300.0
        + x
        + 2.0 * y
        + 0.1 * x * x
        + 0.1 * x * y
        + 0.1 * math.sqrt(abs(x))
    )
    result += (
        20.0 * math.sin(6.0 * x * PI) + 20.0 * math.sin(2.0 * x * PI)
    ) * 2.0 / 3.0
    result += (
        20.0 * math.sin(x * PI) + 40.0 * math.sin(x / 3.0 * PI)
    ) * 2.0 / 3.0
    result += (
        150.0 * math.sin(x / 12.0 * PI) + 300.0 * math.sin(x / 30.0 * PI)
    ) * 2.0 / 3.0
    return result


def wgs84_to_gcj02(longitude: float, latitude: float) -> tuple[float, float]:
    if _out_of_china(longitude, latitude):
        return longitude, latitude
    delta_latitude = _transform_latitude(longitude - 105.0, latitude - 35.0)
    delta_longitude = _transform_longitude(longitude - 105.0, latitude - 35.0)
    rad_latitude = latitude / 180.0 * PI
    magic = math.sin(rad_latitude)
    magic = 1.0 - EE * magic * magic
    sqrt_magic = math.sqrt(magic)
    delta_latitude = (
        delta_latitude
        * 180.0
        / ((AXIS * (1.0 - EE) / (magic * sqrt_magic)) * PI)
    )
    delta_longitude = (
        delta_longitude
        * 180.0
        / ((AXIS / sqrt_magic) * math.cos(rad_latitude) * PI)
    )
    return longitude + delta_longitude, latitude + delta_latitude


def gcj02_to_wgs84(longitude: float, latitude: float) -> tuple[float, float]:
    if _out_of_china(longitude, latitude):
        return longitude, latitude
    wgs_longitude = longitude
    wgs_latitude = latitude
    for _ in range(20):
        converted_longitude, converted_latitude = wgs84_to_gcj02(
            wgs_longitude, wgs_latitude
        )
        error_longitude = converted_longitude - longitude
        error_latitude = converted_latitude - latitude
        wgs_longitude -= error_longitude
        wgs_latitude -= error_latitude
        if abs(error_longitude) + abs(error_latitude) < 1e-13:
            break
    return wgs_longitude, wgs_latitude
