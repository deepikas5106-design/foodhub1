from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from extensions import db
from models import Delivery, Donation, NGOProfile, Notification, User, VolunteerProfile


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


@pytest.mark.parametrize("role", ["donor", "ngo", "volunteer", "admin"])
def test_each_role_can_list_and_mark_its_own_notifications(client, app, role):
    with app.app_context():
        user = create_user("Notification User", f"{role}@test.com", role)
        db.session.add(Notification(
            user_id=user.id,
            message="Test update",
            type="TEST",
        ))
        db.session.commit()

    headers = login(client, f"{role}@test.com")
    listed = client.get("/api/notifications", headers=headers)
    assert listed.status_code == 200
    notifications = listed.get_json()["data"]
    assert len(notifications) == 1
    assert notifications[0]["message"] == "Test update"
    assert notifications[0]["is_read"] is False

    marked = client.put(
        f"/api/notifications/{notifications[0]['id']}/read",
        headers=headers,
        json={},
    )
    assert marked.status_code == 200
    assert marked.get_json()["success"] is True
    assert client.get(
        "/api/notifications",
        headers=headers,
    ).get_json()["data"][0]["is_read"] is True


@pytest.mark.parametrize("role", ["donor", "ngo", "volunteer", "admin"])
def test_each_role_gets_an_empty_list_without_notifications(client, app, role):
    with app.app_context():
        create_user("Empty User", f"empty-{role}@test.com", role)
        db.session.commit()

    response = client.get(
        "/api/notifications",
        headers=login(client, f"empty-{role}@test.com"),
    )
    assert response.status_code == 200
    assert response.get_json()["data"] == []


@pytest.mark.parametrize("role", ["donor", "ngo", "volunteer", "admin"])
def test_notification_read_requires_auth_and_enforces_ownership(client, app, role):
    with app.app_context():
        first_user = create_user("First", f"first-{role}@test.com", role)
        second_user = create_user("Second", f"second-{role}@test.com", role)
        first_notification = Notification(
            user_id=first_user.id,
            message="First update",
        )
        second_notification = Notification(
            user_id=second_user.id,
            message="Second update",
        )
        db.session.add_all([first_notification, second_notification])
        db.session.commit()
        first_notification_id = first_notification.id
        second_notification_id = second_notification.id

    assert client.get("/api/notifications").status_code == 401
    assert client.put(
        f"/api/notifications/{first_notification_id}/read",
        json={},
    ).status_code == 401

    first_headers = login(client, f"first-{role}@test.com")
    assert client.put(
        f"/api/notifications/{second_notification_id}/read",
        headers=first_headers,
        json={},
    ).status_code == 403
    assert client.put(
        "/api/notifications/99999/read",
        headers=first_headers,
        json={},
    ).status_code == 404

    with app.app_context():
        assert Notification.query.get(first_notification_id).is_read is False
        assert Notification.query.get(second_notification_id).is_read is False


def test_donation_and_ngo_profile_events_notify_expected_recipients(client, app):
    with app.app_context():
        create_user("Event Donor", "event-donor@test.com", "donor")
        create_user("Event NGO", "event-ngo@test.com", "ngo")
        create_user("Event Admin", "event-admin@test.com", "admin")
        db.session.commit()

    donor_headers = login(client, "event-donor@test.com")
    ngo_headers = login(client, "event-ngo@test.com")
    admin_headers = login(client, "event-admin@test.com")

    profile = client.post(
        "/api/ngo/profile",
        headers=ngo_headers,
        json={
            "organization_name": "Community Kitchen",
            "latitude": 12.5,
            "longitude": 77.0,
        },
    )
    assert profile.status_code == 201
    ngo_notices = client.get(
        "/api/notifications",
        headers=ngo_headers,
    ).get_json()["data"]
    admin_notices = client.get(
        "/api/notifications",
        headers=admin_headers,
    ).get_json()["data"]
    assert [notice["type"] for notice in ngo_notices] == ["NGO_PROFILE_CREATED"]
    assert [notice["type"] for notice in admin_notices] == ["NGO_PROFILE_REVIEW"]

    donation = client.post(
        "/api/donations",
        headers=donor_headers,
        json={
            "food_name": "Prepared meals",
            "food_type": "cooked",
            "food_category": "vegetarian",
            "storage_condition": "refrigerated",
            "quantity": 5,
            "servings": 6,
            "pickup_location": "Donor kitchen",
            "latitude": 12.5,
            "longitude": 77.0,
            "expiry_time": (
                datetime.now(timezone.utc) + timedelta(hours=8)
            ).isoformat(),
        },
    )
    assert donation.status_code == 201
    donation_id = donation.get_json()["data"]["id"]
    donor_notices = client.get(
        "/api/notifications",
        headers=donor_headers,
    ).get_json()["data"]
    admin_notices = client.get(
        "/api/notifications",
        headers=admin_headers,
    ).get_json()["data"]
    ngo_notices = client.get(
        "/api/notifications",
        headers=ngo_headers,
    ).get_json()["data"]
    assert [notice["type"] for notice in donor_notices] == ["NEW_DONATION"]
    assert [notice["type"] for notice in admin_notices] == [
        "NEW_DONATION",
        "NGO_PROFILE_REVIEW",
    ]
    assert [notice["type"] for notice in ngo_notices].count(
        "NEW_DONATION_AVAILABLE",
    ) == 1

    claim = client.post(
        f"/api/ngo/claim/{donation_id}",
        headers=ngo_headers,
    )
    assert claim.status_code == 200
    delivery = client.post(
        "/api/delivery",
        headers=ngo_headers,
        json={
            "donation_id": donation_id,
            "pickup_method": "SELF_PICKUP",
        },
    )
    assert delivery.status_code == 201
    delivery_id = delivery.get_json()["data"]["id"]
    scheduled_types = [
        notice["type"]
        for notice in client.get(
            "/api/notifications",
            headers=donor_headers,
        ).get_json()["data"]
    ]
    assert scheduled_types.count("DONATION_ACCEPTED") == 1
    assert scheduled_types.count("PICKUP_SCHEDULED") == 1

    receipt = client.post(
        f"/api/delivery/{delivery_id}/confirm-receipt",
        headers=ngo_headers,
        json={},
    )
    assert receipt.status_code == 200
    assert client.post(
        f"/api/delivery/{delivery_id}/confirm-receipt",
        headers=ngo_headers,
        json={},
    ).status_code == 400
    completed_types = [
        notice["type"]
        for notice in client.get(
            "/api/notifications",
            headers=donor_headers,
        ).get_json()["data"]
    ]
    assert completed_types.count("DONATION_COMPLETED") == 1


def test_volunteer_lifecycle_notifications_are_created_once(client, app):
    with app.app_context():
        donor = create_user("Lifecycle Donor", "life-donor@test.com", "donor")
        ngo = create_user("Lifecycle NGO", "life-ngo@test.com", "ngo")
        volunteer = create_user(
            "Lifecycle Volunteer",
            "life-volunteer@test.com",
            "volunteer",
        )
        db.session.add(VolunteerProfile(user_id=volunteer.id))
        db.session.add(NGOProfile(
            user_id=ngo.id,
            organization_name="Lifecycle NGO",
        ))
        donation = Donation(
            donor_id=donor.id,
            food_name="Fresh produce",
            quantity=4,
            servings=4,
            pickup_location="Pickup point",
            expiry_time=datetime.now(timezone.utc) + timedelta(hours=8),
            status="PICKUP_SCHEDULED",
            claimed_by=ngo.id,
        )
        db.session.add(donation)
        db.session.flush()
        delivery = Delivery(
            donation_id=donation.id,
            ngo_id=ngo.id,
            pickup_method="VOLUNTEER",
            status="PENDING",
        )
        db.session.add(delivery)
        db.session.commit()
        donation_id = donation.id
        delivery_id = delivery.id

    donor_headers = login(client, "life-donor@test.com")
    ngo_headers = login(client, "life-ngo@test.com")
    volunteer_headers = login(client, "life-volunteer@test.com")

    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/accept",
        headers=volunteer_headers,
    ).status_code == 200
    pickup_qr = client.get(
        f"/api/donations/{donation_id}/qr",
        headers=donor_headers,
    )
    assert pickup_qr.status_code == 200
    pickup_payload = pickup_qr.get_json()["data"]["payload"]
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/pickup",
        headers=volunteer_headers,
        json={"qr_payload": pickup_payload},
    ).status_code == 200
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/start",
        headers=volunteer_headers,
    ).status_code == 200
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/complete",
        headers=volunteer_headers,
    ).status_code == 200
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/accept",
        headers=volunteer_headers,
    ).status_code == 400
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/pickup",
        headers=volunteer_headers,
        json={"qr_payload": pickup_payload},
    ).status_code == 409
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/start",
        headers=volunteer_headers,
    ).status_code == 400
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/complete",
        headers=volunteer_headers,
    ).status_code == 400

    for role, headers in (
        ("donor", donor_headers),
        ("ngo", ngo_headers),
        ("volunteer", volunteer_headers),
    ):
        response = client.get("/api/notifications", headers=headers)
        assert response.status_code == 200
        types = [item["type"] for item in response.get_json()["data"]]
        assert types.count("DELIVERY_COMPLETED") == (
            1 if role == "volunteer" else 0
        )
        assert types.count("DONATION_COMPLETED") == (
            1 if role in {"donor", "ngo"} else 0
        )

    with app.app_context():
        assert Notification.query.filter_by(
            user_id=User.query.filter_by(email="life-donor@test.com").first().id,
            type="DONATION_COMPLETED",
        ).count() == 1


def test_scheduling_volunteer_pickup_notifies_active_volunteers(client, app):
    with app.app_context():
        donor = create_user("Pickup Donor", "pickup-donor@test.com", "donor")
        ngo = create_user("Pickup NGO", "pickup-ngo@test.com", "ngo")
        volunteer = create_user(
            "Available Volunteer",
            "available-volunteer@test.com",
            "volunteer",
        )
        inactive_volunteer = create_user(
            "Inactive Volunteer",
            "inactive-volunteer@test.com",
            "volunteer",
        )
        inactive_volunteer.is_active = False
        db.session.add(NGOProfile(
            user_id=ngo.id,
            organization_name="Pickup NGO",
        ))
        donation = Donation(
            donor_id=donor.id,
            food_name="Fresh vegetables",
            quantity=5,
            servings=5,
            pickup_location="Community kitchen",
            expiry_time=datetime.now(timezone.utc) + timedelta(hours=8),
            status="AVAILABLE",
        )
        db.session.add(donation)
        db.session.commit()
        donation_id = donation.id

    ngo_headers = login(client, "pickup-ngo@test.com")
    volunteer_headers = login(client, "available-volunteer@test.com")
    assert client.post(
        f"/api/ngo/claim/{donation_id}",
        headers=ngo_headers,
    ).status_code == 200
    scheduled = client.post(
        "/api/delivery",
        headers=ngo_headers,
        json={
            "donation_id": donation_id,
            "pickup_method": "VOLUNTEER",
        },
    )
    assert scheduled.status_code == 201

    active_notifications = client.get(
        "/api/notifications",
        headers=volunteer_headers,
    ).get_json()["data"]
    assert [item["type"] for item in active_notifications] == [
        "DELIVERY_AVAILABLE",
    ]

    with app.app_context():
        inactive_id = User.query.filter_by(
            email="inactive-volunteer@test.com",
        ).first().id
        assert Notification.query.filter_by(user_id=inactive_id).count() == 0
