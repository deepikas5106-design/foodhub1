from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from extensions import db
from models import Delivery, Donation, NGOProfile, User


@pytest.fixture
def app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "JWT_SECRET_KEY": "isolated-test-signing-key-with-more-than-32-bytes",
        "INITIALIZE_DATABASE": False,
    })
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def create_user(name, email, role, reward_points=0):
    user = User(
        name=name,
        email=email,
        role=role,
        reward_points=reward_points,
    )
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


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/admin/users"),
        ("GET", "/api/admin/ngos"),
        ("GET", "/api/admin/donations"),
        ("GET", "/api/admin/deliveries"),
        ("GET", "/api/admin/stats"),
        ("GET", "/api/analytics/admin"),
        ("PUT", "/api/admin/ngo/1/verify"),
    ],
)
def test_admin_endpoints_require_authentication(client, method, path):
    response = client.open(path, method=method, json={})
    assert response.status_code == 401


@pytest.mark.parametrize("role", ["donor", "ngo", "volunteer"])
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/admin/users"),
        ("GET", "/api/admin/ngos"),
        ("GET", "/api/admin/donations"),
        ("GET", "/api/admin/deliveries"),
        ("GET", "/api/admin/stats"),
        ("GET", "/api/analytics/admin"),
        ("PUT", "/api/admin/ngo/1/verify"),
    ],
)
def test_admin_endpoints_reject_non_admin_roles(client, app, role, method, path):
    with app.app_context():
        create_user(role.title(), f"{role}@admin-test.com", role)
        ngo_user = create_user(
            "NGO organization",
            "organization@admin-test.com",
            "ngo",
        )
        profile = NGOProfile(
            user_id=ngo_user.id,
            organization_name="Needs Verification",
            verified=False,
        )
        db.session.add(profile)
        db.session.commit()
        profile_id = profile.id

    response = client.open(
        path.replace("/ngo/1/verify", f"/ngo/{profile_id}/verify"),
        method=method,
        headers=login(client, f"{role}@admin-test.com"),
        json={},
    )
    assert response.status_code == 403

    with app.app_context():
        profile = NGOProfile.query.get(profile_id)
        assert profile.verified is False


def test_admin_lists_and_statistics_return_database_values(client, app):
    with app.app_context():
        donor = create_user("Test Donor", "donor@admin-data.test", "donor", 3)
        ngo = create_user("Test NGO", "ngo@admin-data.test", "ngo")
        volunteer = create_user(
            "Test Volunteer",
            "volunteer@admin-data.test",
            "volunteer",
        )
        admin = create_user("Test Admin", "admin@admin-data.test", "admin")
        profile = NGOProfile(
            user_id=ngo.id,
            organization_name="Community Kitchen",
            verified=False,
        )
        completed_donation = Donation(
            donor_id=donor.id,
            food_name="Prepared meals",
            quantity=6,
            pickup_location="Pickup A",
            expiry_time=datetime.now(timezone.utc) + timedelta(hours=5),
            created_at=datetime(2026, 1, 1),
            status="COMPLETED",
            priority="HIGH",
            claimed_by=ngo.id,
            reward_points=3,
        )
        available_donation = Donation(
            donor_id=donor.id,
            food_name="Fresh produce",
            quantity=4,
            pickup_location="Pickup B",
            expiry_time=datetime.now(timezone.utc) + timedelta(hours=8),
            created_at=datetime(2026, 1, 2),
            status="AVAILABLE",
            priority="LOW",
        )
        db.session.add_all([
            profile,
            completed_donation,
            available_donation,
        ])
        db.session.flush()
        delivery = Delivery(
            donation_id=completed_donation.id,
            ngo_id=ngo.id,
            volunteer_id=volunteer.id,
            pickup_method="VOLUNTEER",
            pickup_location="Pickup A",
            delivery_location="NGO address",
            status="DELIVERED",
        )
        db.session.add(delivery)
        db.session.commit()
        profile_id = profile.id
        donation_ids = {completed_donation.id, available_donation.id}
        donation_order = [available_donation.id, completed_donation.id]
        delivery_id = delivery.id

    headers = login(client, "admin@admin-data.test")

    users = client.get("/api/admin/users", headers=headers)
    assert users.status_code == 200
    assert {user["email"] for user in users.get_json()["data"]} == {
        "donor@admin-data.test",
        "ngo@admin-data.test",
        "volunteer@admin-data.test",
        "admin@admin-data.test",
    }

    ngos = client.get("/api/admin/ngos", headers=headers)
    assert ngos.status_code == 200
    assert ngos.get_json()["data"][0]["id"] == profile_id
    assert ngos.get_json()["data"][0]["verified"] is False

    donations = client.get("/api/admin/donations", headers=headers)
    assert donations.status_code == 200
    assert {item["id"] for item in donations.get_json()["data"]} == donation_ids
    assert [
        item["id"] for item in donations.get_json()["data"]
    ] == donation_order

    deliveries = client.get("/api/admin/deliveries", headers=headers)
    assert deliveries.status_code == 200
    assert [item["id"] for item in deliveries.get_json()["data"]] == [
        delivery_id
    ]

    stats = client.get("/api/admin/stats", headers=headers)
    assert stats.status_code == 200
    assert stats.get_json()["data"] == {
        "users": 4,
        "donations": 2,
        "completed_donations": 1,
        "pending_donations": 1,
        "high_priority_food": 1,
        "ngos": 1,
        "deliveries": 1,
        "total_reward_points": 3,
    }

    analytics = client.get("/api/analytics/admin", headers=headers)
    assert analytics.status_code == 200
    assert analytics.get_json()["data"] == {
        "total_users": 4,
        "total_donations": 2,
        "available": 1,
        "matched": 0,
        "accepted": 0,
        "pickup_scheduled": 0,
        "picked_up": 0,
        "in_transit": 0,
        "delivered": 1,
        "expired": 0,
        "total_deliveries": 1,
    }


def test_admin_can_verify_ngo_and_missing_profile_returns_404(client, app):
    with app.app_context():
        create_user("Test Admin", "admin@admin-verify.test", "admin")
        ngo = create_user("Verification NGO", "verify@admin-test.com", "ngo")
        profile = NGOProfile(
            user_id=ngo.id,
            organization_name="Verification Kitchen",
            verified=False,
        )
        db.session.add(profile)
        db.session.commit()
        profile_id = profile.id

    headers = login(client, "admin@admin-verify.test")
    verified = client.put(
        f"/api/admin/ngo/{profile_id}/verify",
        headers=headers,
        json={},
    )
    assert verified.status_code == 200
    assert verified.get_json()["success"] is True
    ngo_headers = login(client, "verify@admin-test.com")
    ngo_profile = client.get("/api/ngo/profile", headers=ngo_headers)
    assert ngo_profile.status_code == 200
    assert ngo_profile.get_json()["data"]["verified"] is True
    with app.app_context():
        assert NGOProfile.query.get(profile_id).verified is True

    missing = client.put(
        "/api/admin/ngo/99999/verify",
        headers=headers,
        json={},
    )
    assert missing.status_code == 404
