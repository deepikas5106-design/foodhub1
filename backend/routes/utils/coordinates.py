from math import isfinite


def parse_coordinate_pair(latitude, longitude):
    if latitude in (None, "") and longitude in (None, ""):
        return None, None, None

    if latitude in (None, "") or longitude in (None, ""):
        return None, None, "Latitude and longitude must be provided together."

    try:
        latitude_value = float(latitude)
        longitude_value = float(longitude)
    except (TypeError, ValueError):
        return None, None, "Latitude and longitude must be numeric."

    if (
        not isfinite(latitude_value)
        or not isfinite(longitude_value)
        or not -90 <= latitude_value <= 90
        or not -180 <= longitude_value <= 180
    ):
        return None, None, "Latitude or longitude is outside the valid range."

    return latitude_value, longitude_value, None
