from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from extensions import db
from models import Donation, NGOProfile, User
from routes.utils.coordinates import parse_coordinate_pair


@pytest.fixture
def app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "JWT_SECRET_KEY": "isolated-test-signing-key-with-more-than-32-bytes",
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


@pytest.fixture
def ngo_headers(app, client):
    with app.app_context():
        ngo = User(
            name="Test NGO",
            email="ngo-profile@test.com",
            role="ngo",
        )
        ngo.set_password("TestPass123")
        db.session.add(ngo)
        db.session.commit()

    response = client.post(
        "/api/auth/login",
        json={"email": "ngo-profile@test.com", "password": "TestPass123"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.get_json()['access_token']}"}


def test_coordinate_pair_requires_two_valid_values():
    assert parse_coordinate_pair(None, None) == (None, None, None)
    assert parse_coordinate_pair(12.5, None)[2] is not None
    assert parse_coordinate_pair("north", 77.0)[2] is not None
    assert parse_coordinate_pair(91, 77.0)[2] is not None
    assert parse_coordinate_pair(12.5, 77.0) == (12.5, 77.0, None)


def test_ngo_profile_can_save_and_update_real_coordinates(client, app, ngo_headers):
    missing_coordinates = client.post(
        "/api/ngo/profile",
        headers=ngo_headers,
        json={
            "organization_name": "Community Kitchen",
            "capacity": 45,
        },
    )
    assert missing_coordinates.status_code == 400
    assert "select the organization address" in (
        missing_coordinates.get_json()["error"].lower()
    )

    created = client.post(
        "/api/ngo/profile",
        headers=ngo_headers,
        json={
            "organization_name": "Community Kitchen",
            "capacity": 45,
            "latitude": 12.5,
            "longitude": 77.0,
        },
    )
    assert created.status_code == 201
    assert created.get_json()["data"]["latitude"] == 12.5

    stale_coordinates = client.put(
        "/api/ngo/profile",
        headers=ngo_headers,
        json={"address": "A new organization address"},
    )
    assert stale_coordinates.status_code == 400
    assert "updated organization address" in (
        stale_coordinates.get_json()["error"].lower()
    )

    updated = client.put(
        "/api/ngo/profile",
        headers=ngo_headers,
        json={"latitude": 13.0, "longitude": 78.0},
    )
    assert updated.status_code == 200
    assert updated.get_json()["data"]["latitude"] == 13.0
    assert updated.get_json()["data"]["longitude"] == 78.0

    with app.app_context():
        profile = NGOProfile.query.one()
        assert (profile.latitude, profile.longitude) == (13.0, 78.0)


def test_donation_api_validates_and_persists_pickup_coordinates(client, app):
    with app.app_context():
        donor = User(
            name="Test Donor",
            email="donor-coordinates@test.com",
            role="donor",
        )
        donor.set_password("TestPass123")
        db.session.add(donor)
        db.session.commit()

    login = client.post(
        "/api/auth/login",
        json={
            "email": "donor-coordinates@test.com",
            "password": "TestPass123",
        },
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.get_json()['access_token']}"}

    payload = {
        "food_name": "Prepared meals",
        "food_type": "cooked",
        "food_category": "vegetarian",
        "storage_condition": "refrigerated",
        "quantity": 8,
        "pickup_location": "Community center",
        "expiry_time": (
            datetime.now(timezone.utc) + timedelta(hours=4)
        ).isoformat(),
        "latitude": 12.5,
        "longitude": 77.0,
        "servings": 12,
    }
    missing_coordinates = client.post(
        "/api/donations",
        headers=headers,
        json={
            key: value
            for key, value in payload.items()
            if key not in {"latitude", "longitude"}
        },
    )
    assert missing_coordinates.status_code == 400
    assert "confirm a pickup location" in (
        missing_coordinates.get_json()["error"].lower()
    )

    invalid = client.post(
        "/api/donations",
        headers=headers,
        json={**payload, "longitude": None},
    )
    assert invalid.status_code == 400

    created = client.post(
        "/api/donations",
        headers=headers,
        json=payload,
    )
    assert created.status_code == 201
    assert created.get_json()["data"]["latitude"] == 12.5
    assert created.get_json()["data"]["longitude"] == 77.0
    assert created.get_json()["data"]["servings"] == 12

    donation_id = created.get_json()["data"]["id"]
    stale_location = client.put(
        f"/api/donations/{donation_id}",
        headers=headers,
        json={"pickup_location": "New community center"},
    )
    assert stale_location.status_code == 400
    assert "new pickup location" in stale_location.get_json()["error"].lower()

    updated = client.put(
        f"/api/donations/{donation_id}",
        headers=headers,
        json={
            "pickup_location": "New community center",
            "latitude": 13.0,
            "longitude": 78.0,
        },
    )
    assert updated.status_code == 200
    assert updated.get_json()["data"]["latitude"] == 13.0
    assert updated.get_json()["data"]["longitude"] == 78.0

    with app.app_context():
        donation = Donation.query.one()
        assert (donation.latitude, donation.longitude) == (13.0, 78.0)


def test_volunteer_profile_can_be_created_updated_and_validated(client, app):
    with app.app_context():
        volunteer = User(
            name="Test Volunteer",
            email="volunteer-profile@test.com",
            role="volunteer",
        )
        volunteer.set_password("TestPass123")
        db.session.add(volunteer)
        db.session.commit()

    login = client.post(
        "/api/auth/login",
        json={
            "email": "volunteer-profile@test.com",
            "password": "TestPass123",
        },
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.get_json()['access_token']}"}

    created = client.post(
        "/api/volunteer/profile",
        headers=headers,
        json={
            "vehicle_type": "Bicycle",
            "phone": "5551234567",
            "city": "Central",
            "latitude": 12.0,
            "longitude": 77.0,
        },
    )
    assert created.status_code == 201

    invalid_update = client.put(
        "/api/volunteer/profile",
        headers=headers,
        json={"latitude": 12.0},
    )
    assert invalid_update.status_code == 400

    updated = client.put(
        "/api/volunteer/profile",
        headers=headers,
        json={"city": "North", "latitude": 13.0, "longitude": 78.0},
    )
    assert updated.status_code == 200
    assert updated.get_json()["data"]["city"] == "North"
    assert updated.get_json()["data"]["latitude"] == 13.0


def test_donation_reads_are_scoped_by_owner_and_role(client, app):
    with app.app_context():
        owner = User(
            name="Donation Owner",
            email="owner-reads@test.com",
            role="donor",
        )
        owner.set_password("TestPass123")
        other_donor = User(
            name="Other Donor",
            email="other-reads@test.com",
            role="donor",
        )
        other_donor.set_password("TestPass123")
        ngo = User(
            name="Food NGO",
            email="ngo-reads@test.com",
            role="ngo",
        )
        ngo.set_password("TestPass123")
        db.session.add_all([owner, other_donor, ngo])
        db.session.flush()

        owner_donation = Donation(
            donor_id=owner.id,
            food_name="Owner food",
            quantity=4,
            pickup_location="Owner location",
            expiry_time=datetime.now(timezone.utc) + timedelta(hours=6),
            status="AVAILABLE",
        )
        other_donation = Donation(
            donor_id=other_donor.id,
            food_name="Other food",
            quantity=6,
            pickup_location="Other location",
            expiry_time=datetime.now(timezone.utc) + timedelta(hours=6),
            status="AVAILABLE",
        )
        claimed_donation = Donation(
            donor_id=owner.id,
            food_name="Claimed food",
            quantity=5,
            pickup_location="Claimed location",
            expiry_time=datetime.now(timezone.utc) + timedelta(hours=6),
            status="PICKUP_SCHEDULED",
            claimed_by=owner.id,
        )
        db.session.add_all([
            owner_donation,
            other_donation,
            claimed_donation,
        ])
        db.session.commit()
        owner_donation_id = owner_donation.id
        other_donation_id = other_donation.id
        claimed_donation_id = claimed_donation.id

    owner_login = client.post(
        "/api/auth/login",
        json={"email": "owner-reads@test.com", "password": "TestPass123"},
    )
    owner_headers = {
        "Authorization": f"Bearer {owner_login.get_json()['access_token']}"
    }

    owner_list = client.get("/api/donations", headers=owner_headers)
    assert owner_list.status_code == 200
    assert {item["id"] for item in owner_list.get_json()["data"]} == {
        owner_donation_id,
        claimed_donation_id,
    }
    assert client.get(
        f"/api/donations/{owner_donation_id}",
        headers=owner_headers,
    ).status_code == 200
    assert client.get(
        f"/api/donations/{other_donation_id}",
        headers=owner_headers,
    ).status_code == 403

    ngo_login = client.post(
        "/api/auth/login",
        json={"email": "ngo-reads@test.com", "password": "TestPass123"},
    )
    ngo_headers = {
        "Authorization": f"Bearer {ngo_login.get_json()['access_token']}"
    }
    ngo_list = client.get("/api/donations", headers=ngo_headers)
    assert ngo_list.status_code == 200
    assert {item["id"] for item in ngo_list.get_json()["data"]} == {
        owner_donation_id,
        other_donation_id,
    }
    assert client.get(
        f"/api/donations/{other_donation_id}",
        headers=ngo_headers,
    ).status_code == 200
    assert client.get(
        f"/api/donations/{claimed_donation_id}",
        headers=ngo_headers,
    ).status_code == 403
