from datetime import datetime, timedelta, timezone

import pytest
from flask_jwt_extended import decode_token

from app import create_app
from extensions import db


@pytest.fixture
def client():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "JWT_SECRET_KEY": "isolated-test-signing-key-with-more-than-32-bytes",
        "INITIALIZE_DATABASE": False,
    })

    with app.app_context():
        db.create_all()

    with app.test_client() as client:
        yield client

    with app.app_context():
        db.drop_all()


def test_individual_role_is_accepted(client):
    response = client.post(
        "/api/auth/register",
        json={
            "name": "Test Individual",
            "email": "individual@test.com",
            "password": "TestPass123",
            "role": "individual"
        },
    )

    assert response.status_code == 201, response.get_data(as_text=True)
    payload = response.get_json()
    assert payload["success"] is True
    assert payload["data"]["role"] == "donor"


def test_public_registration_cannot_create_admin_accounts(client):
    response = client.post(
        "/api/auth/register",
        json={
            "name": "Untrusted Admin",
            "email": "self-created-admin@test.com",
            "password": "TestPass123",
            "role": "admin",
        },
    )
    assert response.status_code == 403
    assert response.get_json()["success"] is False
    assert "deployment administrator" in response.get_json()["error"].lower()
    assert client.post(
        "/api/auth/login",
        json={
            "email": "self-created-admin@test.com",
            "password": "TestPass123",
        },
    ).status_code == 401


def test_admin_bootstrap_requires_configured_key(client):
    response = client.post(
        "/api/auth/register",
        json={
            "name": "Untrusted Admin",
            "email": "untrusted-admin@test.com",
            "password": "TestPass123",
            "role": "admin",
            "admin_bootstrap_key": "guess",
        },
    )
    assert response.status_code == 403
    assert "deployment administrator" in response.get_json()["error"].lower()


def test_admin_bootstrap_rejects_incorrect_key(client):
    client.application.config["ADMIN_BOOTSTRAP_KEY"] = (
        "test-only-high-entropy-bootstrap-key"
    )
    response = client.post(
        "/api/auth/register",
        json={
            "name": "Untrusted Admin",
            "email": "wrong-key-admin@test.com",
            "password": "TestPass123",
            "role": "admin",
            "admin_bootstrap_key": "incorrect",
        },
    )
    assert response.status_code == 403
    assert "invalid" in response.get_json()["error"].lower()


def test_admin_bootstrap_key_creates_only_the_first_admin(client):
    client.application.config["ADMIN_BOOTSTRAP_KEY"] = (
        "test-only-high-entropy-bootstrap-key"
    )
    first_response = client.post(
        "/api/auth/register",
        json={
            "name": "First Admin",
            "email": "first-admin@test.com",
            "password": "TestPass123",
            "role": "admin",
            "admin_bootstrap_key": "test-only-high-entropy-bootstrap-key",
        },
    )
    assert first_response.status_code == 201
    assert first_response.get_json()["data"]["role"] == "admin"

    second_response = client.post(
        "/api/auth/register",
        json={
            "name": "Second Admin",
            "email": "second-admin@test.com",
            "password": "TestPass123",
            "role": "admin",
            "admin_bootstrap_key": "test-only-high-entropy-bootstrap-key",
        },
    )
    assert second_response.status_code == 403
    assert "already complete" in second_response.get_json()["error"].lower()


@pytest.mark.parametrize("role", ["donor", "ngo", "volunteer", "admin"])
def test_roles_can_register_login_and_only_admin_can_access_admin_dashboard(
    client,
    role,
):
    if role == "admin":
        client.application.config["DEBUG"] = True

    payload = {
        "name": f"Registered {role}",
        "email": f"registered-{role}@test.com",
        "password": "TestPass123",
        "role": role,
    }

    response = client.post(
        "/api/auth/register",
        json=payload,
    )
    assert response.status_code == 201
    assert response.get_json()["data"]["role"] == role

    login_response = client.post(
        "/api/auth/login",
        json={
            "email": payload["email"],
            "password": payload["password"],
        },
    )
    assert login_response.status_code == 200
    assert login_response.get_json()["user"]["role"] == role
    admin_headers = {
        "Authorization": f"Bearer {login_response.get_json()['access_token']}",
    }
    dashboard_response = client.get(
        "/api/admin/stats",
        headers=admin_headers,
    )
    assert dashboard_response.status_code == (
        200 if role == "admin" else 403
    )


def test_debug_admin_registration_rejects_non_local_requests(client):
    client.application.config["DEBUG"] = True
    response = client.post(
        "/api/auth/register",
        json={
            "name": "Remote Admin",
            "email": "remote-admin@test.com",
            "password": "TestPass123",
            "role": "admin",
        },
        environ_base={"REMOTE_ADDR": "192.0.2.10"},
    )
    assert response.status_code == 403
    assert "deployment administrator" in response.get_json()["error"].lower()


def test_registered_donor_can_login_and_submit_a_geolocated_donation(client):
    registration = client.post(
        "/api/auth/register",
        json={
            "name": "Demo Donor",
            "email": "demo-donor@test.com",
            "password": "TestPass123",
            "role": "donor",
        },
    )
    assert registration.status_code == 201
    assert registration.get_json()["data"]["role"] == "donor"

    login = client.post(
        "/api/auth/login",
        json={
            "email": "demo-donor@test.com",
            "password": "TestPass123",
        },
    )
    assert login.status_code == 200
    login_data = login.get_json()
    assert login_data["user"]["role"] == "donor"
    with client.application.app_context():
        claims = decode_token(login_data["access_token"])
    issued_at = datetime.fromtimestamp(claims["iat"], timezone.utc)
    expires_at = datetime.fromtimestamp(claims["exp"], timezone.utc)
    assert expires_at - issued_at == timedelta(hours=2)
    headers = {"Authorization": f"Bearer {login_data['access_token']}"}

    donation = client.post(
        "/api/donations",
        headers=headers,
        json={
            "food_name": "Demo meals",
            "food_type": "cooked",
            "quantity": 5,
            "pickup_location": "Demo pickup address",
            "latitude": 12.5,
            "longitude": 77.0,
            "expiry_time": (
                datetime.now(timezone.utc) + timedelta(hours=4)
            ).isoformat(),
            "servings": 6,
            "food_category": "vegetarian",
            "storage_condition": "refrigerated",
        },
    )
    assert donation.status_code == 201, donation.get_data(as_text=True)
    donation_data = donation.get_json()["data"]
    assert donation_data["latitude"] == 12.5
    assert donation_data["longitude"] == 77.0
    assert donation_data["servings"] == 6

    history = client.get("/api/donations/my", headers=headers)
    assert history.status_code == 200
    assert [item["id"] for item in history.get_json()["data"]] == [
        donation_data["id"]
    ]
