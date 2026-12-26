from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import create_app, ensure_pickup_qr_schema
from extensions import db
from models import Delivery, Donation, NGOProfile, User
from routes import donations as donations_routes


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


def create_assigned_delivery():
    donor = create_user("QR Donor", "qr-donor@test.com", "donor")
    ngo = create_user("QR NGO", "qr-ngo@test.com", "ngo")
    volunteer = create_user(
        "QR Volunteer",
        "qr-volunteer@test.com",
        "volunteer",
    )
    other_volunteer = create_user(
        "Other Volunteer",
        "other-volunteer@test.com",
        "volunteer",
    )
    db.session.add(NGOProfile(
        user_id=ngo.id,
        organization_name="QR Food Center",
    ))
    donation = Donation(
        donor_id=donor.id,
        food_name="Fresh meals",
        quantity=8,
        pickup_location="Donor kitchen",
        expiry_time=datetime.now(timezone.utc) + timedelta(hours=5),
        servings=8,
        status="PICKUP_SCHEDULED",
        claimed_by=ngo.id,
    )
    db.session.add(donation)
    db.session.flush()
    delivery = Delivery(
        donation_id=donation.id,
        ngo_id=ngo.id,
        volunteer_id=volunteer.id,
        pickup_method="VOLUNTEER",
        pickup_location=donation.pickup_location,
        delivery_location="NGO address",
        status="ASSIGNED",
    )
    db.session.add(delivery)
    db.session.commit()
    return donor.id, other_volunteer.id, donation.id, delivery.id


def login(client, email):
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": "TestPass123"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.get_json()['access_token']}"}


def issue_pickup_qr(client, donor_headers, donation_id):
    response = client.get(
        f"/api/donations/{donation_id}/qr",
        headers=donor_headers,
    )
    assert response.status_code == 200
    return response.get_json()["data"]["payload"]


def scan_pickup_qr(client, headers, delivery_id, payload):
    return client.post(
        f"/api/volunteer/delivery/{delivery_id}/pickup",
        headers=headers,
        json={"qr_payload": payload},
    )


def assert_scan_status(client, headers, delivery_id, payload, expected_status):
    response = scan_pickup_qr(client, headers, delivery_id, payload)
    assert response.status_code == expected_status
    return response


def test_valid_qr_pickup_then_canonical_completion_awards_once(client, app):
    donor_id, _, donation_id, delivery_id = create_assigned_delivery()
    donor_headers = login(client, "qr-donor@test.com")
    volunteer_headers = login(client, "qr-volunteer@test.com")
    payload = issue_pickup_qr(client, donor_headers, donation_id)

    pickup = scan_pickup_qr(
        client,
        volunteer_headers,
        delivery_id,
        payload,
    )
    assert pickup.status_code == 200, pickup.get_json()
    assert "pickup qr verified" in pickup.get_json()["message"].lower()

    with app.app_context():
        delivery = db.session.get(Delivery, delivery_id)
        donation = db.session.get(Donation, donation_id)
        assert delivery.status == "PICKED_UP"
        assert delivery.pickup_qr_used_at is not None
        assert payload not in str(delivery.to_dict())
        assert payload.rsplit("/", 1)[-1] not in delivery.pickup_qr_token_hash
        assert donation.status == "PICKED_UP"

    started = client.post(
        f"/api/volunteer/delivery/{delivery_id}/start",
        headers=volunteer_headers,
    )
    assert started.status_code == 200
    completed = client.post(
        f"/api/volunteer/delivery/{delivery_id}/complete",
        headers=volunteer_headers,
    )
    assert completed.status_code == 200
    assert completed.get_json()["reward_points_awarded"] == 8
    duplicate = client.post(
        f"/api/volunteer/delivery/{delivery_id}/complete",
        headers=volunteer_headers,
    )
    assert duplicate.status_code == 400

    with app.app_context():
        assert db.session.get(User, donor_id).reward_points == 8
        donation = db.session.get(Donation, donation_id)
        assert donation.status == "COMPLETED"
        assert donation.reward_points == 8


def test_reopening_donor_qr_reuses_active_payload_but_renews_expired_payload(
    client,
    monkeypatch,
):
    _, _, donation_id, delivery_id = create_assigned_delivery()
    donor_headers = login(client, "qr-donor@test.com")

    first = client.get(
        f"/api/donations/{donation_id}/qr",
        headers=donor_headers,
    )
    second = client.get(
        f"/api/donations/{donation_id}/qr",
        headers=donor_headers,
    )

    assert first.status_code == second.status_code == 200
    first_data = first.get_json()["data"]
    second_data = second.get_json()["data"]
    assert second_data["payload"] == first_data["payload"]
    assert second_data["expires_at"] == first_data["expires_at"]

    class ExpiredClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(minutes=11)

    monkeypatch.setattr(donations_routes, "datetime", ExpiredClock)

    renewed = client.get(
        f"/api/donations/{donation_id}/qr",
        headers=donor_headers,
    )
    assert renewed.status_code == 200
    renewed_data = renewed.get_json()["data"]
    assert renewed_data["payload"] != first_data["payload"]
    assert renewed_data["expires_at"] != first_data["expires_at"]


@pytest.mark.parametrize(
    "payload",
    [
        "",
        "foodredistribute://donation/12",
        "foodredistribute://handover/1/2/not-a-token",
        123,
    ],
)
def test_invalid_or_malformed_qr_payload_is_rejected(client, payload):
    _, _, donation_id, delivery_id = create_assigned_delivery()
    donor_headers = login(client, "qr-donor@test.com")
    volunteer_headers = login(client, "qr-volunteer@test.com")
    if payload == "":
        payload = issue_pickup_qr(client, donor_headers, donation_id)
        payload = payload.rsplit("/", 1)[0] + "/not-a-token"

    response = scan_pickup_qr(
        client,
        volunteer_headers,
        delivery_id,
        payload,
    )
    assert response.status_code == 400
    assert "token" not in response.get_data(as_text=True).lower()


def test_expired_qr_is_rejected(client, app):
    _, _, donation_id, delivery_id = create_assigned_delivery()
    donor_headers = login(client, "qr-donor@test.com")
    volunteer_headers = login(client, "qr-volunteer@test.com")
    payload = issue_pickup_qr(client, donor_headers, donation_id)
    with app.app_context():
        delivery = db.session.get(Delivery, delivery_id)
        delivery.pickup_qr_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.session.commit()

    response = scan_pickup_qr(
        client,
        volunteer_headers,
        delivery_id,
        payload,
    )
    assert response.status_code == 410


def test_used_qr_cannot_be_replayed(client):
    _, _, donation_id, delivery_id = create_assigned_delivery()
    donor_headers = login(client, "qr-donor@test.com")
    volunteer_headers = login(client, "qr-volunteer@test.com")
    payload = issue_pickup_qr(client, donor_headers, donation_id)

    assert_scan_status(
        client,
        volunteer_headers,
        delivery_id,
        payload,
        200,
    )
    repeated = scan_pickup_qr(
        client,
        volunteer_headers,
        delivery_id,
        payload,
    )
    assert repeated.status_code == 409


def test_qr_for_another_delivery_or_donation_is_rejected(client, app):
    _, _, donation_id, delivery_id = create_assigned_delivery()
    donor_headers = login(client, "qr-donor@test.com")
    volunteer_headers = login(client, "qr-volunteer@test.com")
    payload = issue_pickup_qr(client, donor_headers, donation_id)

    with app.app_context():
        donor = User.query.filter_by(email="qr-donor@test.com").one()
        ngo = User.query.filter_by(email="qr-ngo@test.com").one()
        second_donation = Donation(
            donor_id=donor.id,
            food_name="Another meal",
            quantity=2,
            pickup_location="Another pickup",
            expiry_time=datetime.now(timezone.utc) + timedelta(hours=5),
            status="PICKUP_SCHEDULED",
            claimed_by=ngo.id,
        )
        db.session.add(second_donation)
        db.session.flush()
        second_delivery = Delivery(
            donation_id=second_donation.id,
            ngo_id=ngo.id,
            volunteer_id=User.query.filter_by(
                email="qr-volunteer@test.com"
            ).one().id,
            pickup_method="VOLUNTEER",
            status="ASSIGNED",
        )
        db.session.add(second_delivery)
        db.session.commit()
        second_delivery_id = second_delivery.id

    wrong_delivery = assert_scan_status(
        client,
        volunteer_headers,
        second_delivery_id,
        payload,
        400,
    )

    wrong_donation_payload = payload.replace(
        f"/{donation_id}/",
        f"/{donation_id + 1}/",
    )
    wrong_donation = assert_scan_status(
        client,
        volunteer_headers,
        delivery_id,
        wrong_donation_payload,
        400,
    )


def test_qr_generation_checks_donor_ownership_and_role(client, app):
    donor_id, _, donation_id, _ = create_assigned_delivery()
    with app.app_context():
        other_donor = create_user(
            "Other Donor",
            "other-donor@test.com",
            "donor",
        )
        create_user("Admin", "qr-admin@test.com", "admin")
        db.session.commit()
        other_donor_id = other_donor.id

    donor_headers = login(client, "qr-donor@test.com")
    other_donor_headers = login(client, "other-donor@test.com")
    admin_headers = login(client, "qr-admin@test.com")
    volunteer_headers = login(client, "qr-volunteer@test.com")

    assert client.get(
        f"/api/donations/{donation_id}/qr",
        headers=other_donor_headers,
    ).status_code == 403
    assert client.get(
        f"/api/donations/{donation_id}/qr",
        headers=admin_headers,
    ).status_code == 403
    assert client.get(
        f"/api/donations/{donation_id}/qr",
        headers=volunteer_headers,
    ).status_code == 403

    response = client.get(
        f"/api/donations/{donation_id}/qr",
        headers=donor_headers,
    )
    assert response.status_code == 200
    assert response.get_json()["data"]["donation_id"] == donation_id
    assert donor_id != other_donor_id


def test_qr_cannot_be_issued_before_a_volunteer_is_assigned(client, app):
    _, _, donation_id, delivery_id = create_assigned_delivery()
    donor_headers = login(client, "qr-donor@test.com")
    with app.app_context():
        delivery = db.session.get(Delivery, delivery_id)
        delivery.status = "PENDING"
        delivery.volunteer_id = None
        db.session.commit()

    response = client.get(
        f"/api/donations/{donation_id}/qr",
        headers=donor_headers,
    )
    assert response.status_code == 409


def test_only_assigned_volunteer_can_verify_pickup_qr(client):
    _, _, donation_id, delivery_id = create_assigned_delivery()
    donor_headers = login(client, "qr-donor@test.com")
    donor_role_headers = donor_headers
    other_volunteer_headers = login(client, "other-volunteer@test.com")
    payload = issue_pickup_qr(client, donor_headers, donation_id)

    assert_scan_status(
        client,
        donor_role_headers,
        delivery_id,
        payload,
        403,
    )
    response = assert_scan_status(
        client,
        other_volunteer_headers,
        delivery_id,
        payload,
        403,
    )


def test_qr_does_not_advance_delivery_from_wrong_stage(client, app):
    _, _, donation_id, delivery_id = create_assigned_delivery()
    donor_headers = login(client, "qr-donor@test.com")
    volunteer_headers = login(client, "qr-volunteer@test.com")
    payload = issue_pickup_qr(client, donor_headers, donation_id)
    with app.app_context():
        delivery = db.session.get(Delivery, delivery_id)
        delivery.status = "PICKED_UP"
        db.session.get(Donation, donation_id).status = "PICKED_UP"
        db.session.commit()

    response = assert_scan_status(
        client,
        volunteer_headers,
        delivery_id,
        payload,
        400,
    )
    with app.app_context():
        assert db.session.get(Delivery, delivery_id).status == "PICKED_UP"


def test_pickup_qr_fields_are_added_to_existing_delivery_table():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "JWT_SECRET_KEY": "isolated-test-signing-key-with-more-than-32-bytes",
        "INITIALIZE_DATABASE": False,
    })
    with app.app_context():
        db.session.execute(text(
            "CREATE TABLE deliveries (id INTEGER PRIMARY KEY)"
        ))
        db.session.commit()

        ensure_pickup_qr_schema()

        columns = {
            column["name"]
            for column in db.inspect(db.engine).get_columns("deliveries")
        }
        assert {
            "pickup_qr_token_hash",
            "pickup_qr_expires_at",
            "pickup_qr_used_at",
        }.issubset(columns)
        db.session.execute(text("DROP TABLE deliveries"))
        db.session.commit()
