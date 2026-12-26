import json
from datetime import datetime, timedelta, timezone
from urllib.error import URLError
from urllib.parse import urlsplit

import pytest

from app import create_app
from extensions import db
from models import Delivery, Donation, NGOProfile, User
from routes.utils import route_optimizer


@pytest.fixture
def app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "JWT_SECRET_KEY": "isolated-route-test-signing-key-with-more-than-32-bytes",
        "INITIALIZE_DATABASE": False,
    })
    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite://"

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def create_user(name, email, role):
    user = User(name=name, email=email, role=role)
    user.set_password("TestPass123")
    db.session.add(user)
    db.session.flush()
    return user


def login(client, email):
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": "TestPass123"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.get_json()['access_token']}"}


def create_route_data(app):
    with app.app_context():
        donor_a = create_user("Donor A", "route-a@test.com", "donor")
        donor_b = create_user("Donor B", "route-b@test.com", "donor")
        ngo = create_user("Route NGO", "route-ngo@test.com", "ngo")
        volunteer = create_user(
            "Route Volunteer",
            "route-volunteer@test.com",
            "volunteer",
        )
        other_volunteer = create_user(
            "Other Volunteer",
            "other-route-volunteer@test.com",
            "volunteer",
        )
        db.session.add(NGOProfile(
            user_id=ngo.id,
            organization_name="Route Test Kitchen",
            address="100 Community Road",
            latitude=12.9716,
            longitude=77.5946,
        ))

        expiry_time = datetime.now(timezone.utc) + timedelta(hours=8)
        donation_a = Donation(
            donor_id=donor_a.id,
            food_name="Prepared meals A",
            quantity=4,
            pickup_location="Pickup A",
            latitude=12.9754,
            longitude=77.5841,
            expiry_time=expiry_time,
            status="PICKUP_SCHEDULED",
        )
        donation_b = Donation(
            donor_id=donor_b.id,
            food_name="Prepared meals B",
            quantity=6,
            pickup_location="Pickup B",
            latitude=12.962,
            longitude=77.607,
            expiry_time=expiry_time,
            status="PICKUP_SCHEDULED",
        )
        db.session.add_all([donation_a, donation_b])
        db.session.flush()

        delivery_a = Delivery(
            donation_id=donation_a.id,
            ngo_id=ngo.id,
            volunteer_id=volunteer.id,
            pickup_method="VOLUNTEER",
            pickup_location=donation_a.pickup_location,
            delivery_location="100 Community Road",
            status="ASSIGNED",
        )
        delivery_b = Delivery(
            donation_id=donation_b.id,
            ngo_id=ngo.id,
            volunteer_id=volunteer.id,
            pickup_method="VOLUNTEER",
            pickup_location=donation_b.pickup_location,
            delivery_location="100 Community Road",
            status="ASSIGNED",
        )
        db.session.add_all([delivery_a, delivery_b])
        db.session.commit()
        ids = (delivery_a.id, delivery_b.id)

    return ids


def create_self_pickup_route_data(app):
    delivery_ids = create_route_data(app)
    with app.app_context():
        deliveries = Delivery.query.filter(
            Delivery.id.in_(delivery_ids)
        ).all()
        for delivery in deliveries:
            delivery.pickup_method = "SELF_PICKUP"
            delivery.volunteer_id = None
            delivery.status = "PENDING"
        db.session.commit()
    return delivery_ids


class MockOSRMResponse:
    def __init__(self, body):
        self.body = json.dumps(body).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return self.body


def test_single_pickup_route_ends_at_ngo(
    app,
    client,
    monkeypatch,
):
    delivery_id, _ = create_route_data(app)
    headers = login(client, "route-volunteer@test.com")

    def fake_urlopen(request, timeout):
        coordinates = urlsplit(request.full_url).path.rsplit("/", 1)[-1].split(";")
        assert len(coordinates) == 2
        assert timeout == route_optimizer.OSRM_TIMEOUT_SECONDS
        return MockOSRMResponse({
            "code": "Ok",
            "trips": [{
                "distance": 3450,
                "duration": 427,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [77.5841, 12.9754],
                        [77.5946, 12.9716],
                    ],
                },
            }],
            "waypoints": [
                {"waypoint_index": 0},
                {"waypoint_index": 1},
            ],
        })

    monkeypatch.setattr(route_optimizer, "urlopen", fake_urlopen)
    response = client.post(
        "/api/delivery/optimize-route",
        headers=headers,
        json={"delivery_ids": [delivery_id]},
    )

    assert response.status_code == 200
    result = response.get_json()["data"]
    assert [stop["delivery_id"] for stop in result["ordered_stops"]] == [delivery_id]
    assert result["destination"]["organization_name"] == "Route Test Kitchen"
    assert result["distance_meters"] == 3450
    assert result["duration_seconds"] == 427


def test_multi_stop_route_uses_osrm_order_and_ends_at_ngo(
    app,
    client,
    monkeypatch,
):
    delivery_a_id, delivery_b_id = create_route_data(app)
    headers = login(client, "route-volunteer@test.com")
    requested_urls = []

    def fake_urlopen(request, timeout):
        requested_urls.append(request.full_url)
        assert timeout == route_optimizer.OSRM_TIMEOUT_SECONDS
        return MockOSRMResponse({
            "code": "Ok",
            "trips": [{
                "distance": 8420,
                "duration": 913,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [77.5841, 12.9754],
                        [77.5946, 12.9716],
                    ],
                },
            }],
            "waypoints": [
                {"waypoint_index": 1},
                {"waypoint_index": 0},
                {"waypoint_index": 2},
            ],
        })

    monkeypatch.setattr(route_optimizer, "urlopen", fake_urlopen)
    response = client.post(
        "/api/delivery/optimize-route",
        headers=headers,
        json={"delivery_ids": [delivery_a_id, delivery_b_id]},
    )

    assert response.status_code == 200
    result = response.get_json()["data"]
    assert [
        stop["delivery_id"]
        for stop in result["ordered_stops"]
    ] == [delivery_b_id, delivery_a_id]
    assert [
        stop["route_order"]
        for stop in result["ordered_stops"]
    ] == [1, 2]
    assert len(result["ordered_stops"]) == 2
    assert result["destination"]["organization_name"] == "Route Test Kitchen"
    assert result["destination"]["latitude"] == 12.9716
    assert result["distance_meters"] == 8420
    assert result["duration_seconds"] == 913
    assert result["geometry"]["type"] == "LineString"

    request_url = urlsplit(requested_urls[0])
    assert request_url.path.startswith("/trip/v1/driving/")
    assert "source=any" in request_url.query
    assert "destination=last" in request_url.query
    assert "roundtrip=false" in request_url.query
    coordinates = request_url.path.rsplit("/", 1)[-1].split(";")
    assert coordinates == [
        "77.584100,12.975400",
        "77.607000,12.962000",
        "77.594600,12.971600",
    ]


def test_ngo_self_pickup_route_starts_and_ends_at_ngo(
    app,
    client,
    monkeypatch,
):
    delivery_a_id, delivery_b_id = create_self_pickup_route_data(app)
    headers = login(client, "route-ngo@test.com")
    requested_urls = []

    def fake_urlopen(request, timeout):
        requested_urls.append(request.full_url)
        assert timeout == route_optimizer.OSRM_TIMEOUT_SECONDS
        return MockOSRMResponse({
            "code": "Ok",
            "trips": [{
                "distance": 10400,
                "duration": 1200,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [77.5946, 12.9716],
                        [77.607, 12.962],
                        [77.5841, 12.9754],
                        [77.5946, 12.9716],
                    ],
                },
            }],
            "waypoints": [
                {"waypoint_index": 0},
                {"waypoint_index": 2},
                {"waypoint_index": 1},
            ],
        })

    monkeypatch.setattr(route_optimizer, "urlopen", fake_urlopen)
    response = client.post(
        "/api/delivery/optimize-route",
        headers=headers,
        json={
            "delivery_ids": [delivery_a_id, delivery_b_id],
            "pickup_method": "SELF_PICKUP",
        },
    )

    assert response.status_code == 200
    result = response.get_json()["data"]
    assert result["starts_at_destination"] is True
    assert [
        stop["delivery_id"]
        for stop in result["ordered_stops"]
    ] == [delivery_b_id, delivery_a_id]
    assert result["destination"]["organization_name"] == "Route Test Kitchen"
    assert result["distance_meters"] == 10400
    assert result["duration_seconds"] == 1200

    request_url = urlsplit(requested_urls[0])
    assert "source=first" in request_url.query
    assert "roundtrip=true" in request_url.query
    assert request_url.path.rsplit("/", 1)[-1].split(";") == [
        "77.594600,12.971600",
        "77.584100,12.975400",
        "77.607000,12.962000",
    ]


def test_volunteer_cannot_plan_ngo_self_pickup_route(client, app):
    delivery_id, _ = create_self_pickup_route_data(app)
    headers = login(client, "route-volunteer@test.com")

    response = client.post(
        "/api/delivery/optimize-route",
        headers=headers,
        json={
            "delivery_ids": [delivery_id],
            "pickup_method": "SELF_PICKUP",
        },
    )

    assert response.status_code == 403


def test_multi_stop_route_rejects_unassigned_and_foreign_deliveries(
    app,
    client,
    monkeypatch,
):
    delivery_a_id, delivery_b_id = create_route_data(app)
    volunteer_headers = login(client, "other-route-volunteer@test.com")
    ngo_headers = login(client, "route-ngo@test.com")

    def unexpected_route_call(*args, **kwargs):
        pytest.fail("Unauthorized route request reached the routing service.")

    monkeypatch.setattr(
        route_optimizer,
        "optimize_multi_stop_route",
        unexpected_route_call,
    )

    unauthorized = client.post(
        "/api/delivery/optimize-route",
        headers=volunteer_headers,
        json={"delivery_ids": [delivery_a_id]},
    )
    assert unauthorized.status_code == 403

    with app.app_context():
        delivery_b = Delivery.query.get(delivery_b_id)
        delivery_b.volunteer_id = None
        db.session.commit()

    unassigned = client.post(
        "/api/delivery/optimize-route",
        headers=ngo_headers,
        json={"delivery_ids": [delivery_a_id, delivery_b_id]},
    )
    assert unassigned.status_code == 400
    assert "same volunteer" in unassigned.get_json()["error"]


def test_multi_stop_route_requires_stored_coordinates(
    app,
    client,
    monkeypatch,
):
    delivery_a_id, _ = create_route_data(app)
    headers = login(client, "route-volunteer@test.com")

    with app.app_context():
        delivery = Delivery.query.get(delivery_a_id)
        donation = Donation.query.get(delivery.donation_id)
        donation.latitude = None
        donation.longitude = None
        db.session.commit()

    def unexpected_route_call(*args, **kwargs):
        pytest.fail("Missing coordinates reached the routing service.")

    monkeypatch.setattr(
        route_optimizer,
        "optimize_multi_stop_route",
        unexpected_route_call,
    )
    response = client.post(
        "/api/delivery/optimize-route",
        headers=headers,
        json={"delivery_ids": [delivery_a_id]},
    )
    assert response.status_code == 400
    assert "pickup coordinates" in response.get_json()["error"]


@pytest.mark.parametrize(
    ("pickup_stops", "destination", "error"),
    [
        (
            [{"delivery_id": 1, "latitude": None, "longitude": None}],
            {"latitude": 12.9, "longitude": 77.6},
            "Delivery 1 has no valid pickup coordinates.",
        ),
        (
            [{"delivery_id": 1, "latitude": 12.9, "longitude": 77.6}],
            {"latitude": None, "longitude": None},
            "The NGO must have valid destination coordinates before route planning.",
        ),
    ],
)
def test_route_optimizer_rejects_empty_coordinate_pairs(
    pickup_stops,
    destination,
    error,
):
    with pytest.raises(route_optimizer.RouteOptimizationError, match=error):
        route_optimizer.optimize_multi_stop_route(pickup_stops, destination)


def test_multi_stop_route_rejects_deliveries_for_different_ngos(
    app,
    client,
    monkeypatch,
):
    delivery_a_id, delivery_b_id = create_route_data(app)
    headers = login(client, "route-volunteer@test.com")
    with app.app_context():
        other_ngo = create_user("Other NGO", "other-route-ngo@test.com", "ngo")
        db.session.add(NGOProfile(
            user_id=other_ngo.id,
            organization_name="Other Route Kitchen",
            latitude=12.98,
            longitude=77.60,
        ))
        db.session.flush()
        db.session.get(Delivery, delivery_b_id).ngo_id = other_ngo.id
        db.session.commit()

    def unexpected_route_call(*args, **kwargs):
        pytest.fail("Different NGO destinations reached the routing service.")

    monkeypatch.setattr(
        route_optimizer,
        "optimize_multi_stop_route",
        unexpected_route_call,
    )
    response = client.post(
        "/api/delivery/optimize-route",
        headers=headers,
        json={"delivery_ids": [delivery_a_id, delivery_b_id]},
    )

    assert response.status_code == 400
    assert "same ngo destination" in response.get_json()["error"].lower()


def test_multi_stop_route_requires_ngo_coordinates(
    app,
    client,
    monkeypatch,
):
    delivery_id, _ = create_route_data(app)
    headers = login(client, "route-volunteer@test.com")
    with app.app_context():
        delivery = db.session.get(Delivery, delivery_id)
        profile = NGOProfile.query.filter_by(user_id=delivery.ngo_id).one()
        profile.latitude = None
        profile.longitude = None
        db.session.commit()

    def unexpected_route_call(*args, **kwargs):
        pytest.fail("Missing destination coordinates reached the routing service.")

    monkeypatch.setattr(
        route_optimizer,
        "optimize_multi_stop_route",
        unexpected_route_call,
    )
    response = client.post(
        "/api/delivery/optimize-route",
        headers=headers,
        json={"delivery_ids": [delivery_id]},
    )

    assert response.status_code == 400
    assert "destination coordinates" in response.get_json()["error"].lower()


def test_multi_stop_route_reports_routing_service_failure(
    app,
    client,
    monkeypatch,
):
    delivery_a_id, _ = create_route_data(app)
    headers = login(client, "route-volunteer@test.com")

    def failed_route(*args, **kwargs):
        raise URLError("test network failure")

    monkeypatch.setattr(
        route_optimizer,
        "urlopen",
        failed_route,
    )
    response = client.post(
        "/api/delivery/optimize-route",
        headers=headers,
        json={"delivery_ids": [delivery_a_id]},
    )
    assert response.status_code == 502
    assert response.get_json()["success"] is False
    assert "could not be reached" in response.get_json()["error"]


def test_multi_stop_route_rejects_unreachable_stops(
    app,
    client,
    monkeypatch,
):
    delivery_a_id, _ = create_route_data(app)
    headers = login(client, "route-volunteer@test.com")
    monkeypatch.setattr(
        route_optimizer,
        "urlopen",
        lambda *args, **kwargs: MockOSRMResponse({
            "code": "NoTrips",
            "message": "No route found between points",
        }),
    )

    response = client.post(
        "/api/delivery/optimize-route",
        headers=headers,
        json={"delivery_ids": [delivery_a_id]},
    )
    assert response.status_code == 502
    assert response.get_json()["success"] is False
    assert response.get_json()["error"] == "No route found between points"


def test_multi_stop_route_rejects_invalid_route_geometry(
    app,
    client,
    monkeypatch,
):
    delivery_a_id, _ = create_route_data(app)
    headers = login(client, "route-volunteer@test.com")
    monkeypatch.setattr(
        route_optimizer,
        "urlopen",
        lambda *args, **kwargs: MockOSRMResponse({
            "code": "Ok",
            "trips": [{
                "distance": 1200,
                "duration": 180,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [77.5841, 12.9754],
                        [77.5946, 91],
                    ],
                },
            }],
            "waypoints": [
                {"waypoint_index": 0},
                {"waypoint_index": 1},
            ],
        }),
    )

    response = client.post(
        "/api/delivery/optimize-route",
        headers=headers,
        json={"delivery_ids": [delivery_a_id]},
    )

    assert response.status_code == 502
    assert response.get_json()["success"] is False
    assert response.get_json()["error"] == (
        "The routing service returned invalid route coordinates."
    )
