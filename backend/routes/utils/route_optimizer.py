import json
from math import atan2, cos, isfinite, radians, sin, sqrt
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from routes.utils.coordinates import parse_coordinate_pair


OSRM_TRIP_ENDPOINT = "https://router.project-osrm.org/trip/v1/driving"
OSRM_TIMEOUT_SECONDS = 8
MAX_TRIP_PICKUPS = 10


class RouteOptimizationError(Exception):
    pass


def calculate_distance(
    latitude1,
    longitude1,
    latitude2,
    longitude2
):
    """
    Calculate the distance between two geographical
    coordinates using the Haversine formula.

    Returns:
        Distance in kilometres.
    """

    if None in [
        latitude1,
        longitude1,
        latitude2,
        longitude2
    ]:
        return None

    earth_radius = 6371

    latitude1 = radians(latitude1)
    latitude2 = radians(latitude2)

    difference_latitude = radians(
        latitude2 - latitude1
    )

    difference_longitude = radians(
        longitude2 - longitude1
    )

    a = (
        sin(difference_latitude / 2) ** 2
        +
        cos(latitude1)
        * cos(latitude2)
        * sin(difference_longitude / 2) ** 2
    )

    c = 2 * atan2(
        sqrt(a),
        sqrt(1 - a)
    )

    return earth_radius * c


def estimate_travel_time(
    distance_km,
    average_speed_kmph=30
):
    """
    Estimate travel time based on distance
    and average vehicle speed.

    Returns:
        Estimated travel time in minutes.
    """

    if distance_km is None:
        return None

    if distance_km < 0:
        return None

    time_hours = (
        distance_km / average_speed_kmph
    )

    time_minutes = time_hours * 60

    return round(time_minutes)


def optimize_route(
    pickup_latitude,
    pickup_longitude,
    delivery_latitude,
    delivery_longitude
):
    """
    Generate a simple optimized route between
    pickup and delivery locations.
    """

    distance = calculate_distance(
        pickup_latitude,
        pickup_longitude,
        delivery_latitude,
        delivery_longitude
    )

    travel_time = estimate_travel_time(
        distance
    )

    return {
        "distance_km":
            round(distance, 2)
            if distance is not None
            else None,

        "estimated_travel_time_minutes":
            travel_time,

        "route_status":
            "Route calculated"
            if distance is not None
            else "Coordinates unavailable"
    }


def optimize_multi_stop_route(
    pickup_stops,
    destination,
    start_and_end_at_destination=False,
):
    if not pickup_stops or len(pickup_stops) > MAX_TRIP_PICKUPS:
        raise RouteOptimizationError(
            f"Select between 1 and {MAX_TRIP_PICKUPS} pickup deliveries."
        )

    destination_latitude, destination_longitude, error = parse_coordinate_pair(
        destination.get("latitude"),
        destination.get("longitude"),
    )
    if error or destination_latitude is None or destination_longitude is None:
        raise RouteOptimizationError(
            "The NGO must have valid destination coordinates before route planning."
        )

    route_points = []
    if start_and_end_at_destination:
        route_points.append((destination_longitude, destination_latitude))
    for stop in pickup_stops:
        latitude, longitude, error = parse_coordinate_pair(
            stop.get("latitude"),
            stop.get("longitude"),
        )
        if error or latitude is None or longitude is None:
            raise RouteOptimizationError(
                f"Delivery {stop.get('delivery_id')} has no valid pickup coordinates."
            )
        route_points.append((longitude, latitude))
    if not start_and_end_at_destination:
        route_points.append((destination_longitude, destination_latitude))

    coordinates = ";".join(
        f"{longitude:.6f},{latitude:.6f}"
        for longitude, latitude in route_points
    )
    route_options = (
        "source=first&roundtrip=true"
        if start_and_end_at_destination
        else "source=any&destination=last&roundtrip=false"
    )
    url = (
        f"{OSRM_TRIP_ENDPOINT}/{coordinates}"
        f"?{route_options}&overview=full&geometries=geojson"
    )
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "FoodRedistribute/1.0 route planner",
        },
    )

    try:
        with urlopen(request, timeout=OSRM_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RouteOptimizationError(
            "The routing service could not be reached. Try again later."
        ) from error

    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        service_error = (
            payload.get("message")
            if isinstance(payload, dict)
            else None
        )
        raise RouteOptimizationError(
            service_error or "The routing service could not find a valid route."
        )

    trips = payload.get("trips")
    waypoints = payload.get("waypoints")
    if not isinstance(trips, list) or len(trips) != 1:
        raise RouteOptimizationError(
            "The routing service did not return one complete trip."
        )
    if (
        not isinstance(waypoints, list)
        or len(waypoints) != len(route_points)
        or any(not isinstance(waypoint, dict) for waypoint in waypoints)
    ):
        raise RouteOptimizationError(
            "The routing service did not return every selected stop."
        )

    if any(
        type(waypoint.get("waypoint_index")) is not int
        for waypoint in waypoints
    ):
        raise RouteOptimizationError(
            "The routing service returned an invalid stop order."
        )
    waypoint_order = [
        waypoint["waypoint_index"]
        for waypoint in waypoints
    ]

    expected_order = list(range(len(route_points)))
    if (
        sorted(waypoint_order) != expected_order
        or (
            start_and_end_at_destination
            and waypoint_order[0] != 0
        )
        or (
            not start_and_end_at_destination
            and waypoint_order[-1] != len(route_points) - 1
        )
    ):
        raise RouteOptimizationError(
            "The routing service returned an incomplete route or did not use the NGO as the route endpoint."
        )

    trip = trips[0]
    if not isinstance(trip, dict):
        raise RouteOptimizationError(
            "The routing service returned an invalid trip."
        )
    geometry = trip.get("geometry")
    route_coordinates = (
        geometry.get("coordinates")
        if isinstance(geometry, dict)
        and geometry.get("type") == "LineString"
        else None
    )
    if not isinstance(route_coordinates, list) or len(route_coordinates) < 2:
        raise RouteOptimizationError(
            "The routing service returned no usable route geometry."
        )
    for coordinate in route_coordinates:
        if (
            not isinstance(coordinate, list)
            or len(coordinate) < 2
            or not all(
                isinstance(value, (int, float)) and isfinite(value)
                for value in coordinate[:2]
            )
            or not -180 <= coordinate[0] <= 180
            or not -90 <= coordinate[1] <= 90
        ):
            raise RouteOptimizationError(
                "The routing service returned invalid route coordinates."
            )

    distance_meters = trip.get("distance")
    duration_seconds = trip.get("duration")
    if (
        not isinstance(distance_meters, (int, float))
        or not isfinite(distance_meters)
        or distance_meters < 0
        or not isinstance(duration_seconds, (int, float))
        or not isfinite(duration_seconds)
        or duration_seconds < 0
    ):
        raise RouteOptimizationError(
            "The routing service returned invalid distance or travel-time data."
        )

    ordered_stops = []
    pickup_input_indices = (
        range(1, len(route_points))
        if start_and_end_at_destination
        else range(len(pickup_stops))
    )
    stop_order = sorted(
        pickup_input_indices,
        key=lambda input_index: waypoint_order[input_index],
    )
    for route_index, input_index in enumerate(stop_order, start=1):
        pickup_index = (
            input_index - 1
            if start_and_end_at_destination
            else input_index
        )
        ordered_stop = dict(pickup_stops[pickup_index])
        ordered_stop["route_order"] = route_index
        ordered_stops.append(ordered_stop)

    return {
        "ordered_stops": ordered_stops,
        "destination": destination,
        "starts_at_destination": start_and_end_at_destination,
        "geometry": geometry,
        "distance_meters": distance_meters,
        "duration_seconds": duration_seconds,
    }