from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import create_app, ensure_delivery_schema, ensure_pickup_qr_schema
from extensions import db
from models import Claim, Delivery, Donation, NGOProfile, User, VolunteerProfile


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


def create_user(name, email, role):
    user = User(name=name, email=email, role=role)
    user.set_password("TestPass123")
    db.session.add(user)
    db.session.flush()
    return user


def create_delivery(servings=4, pickup_method="VOLUNTEER"):
    donor = create_user("Donor", "donor@test.com", "donor")
    ngo = create_user("NGO", "ngo@test.com", "ngo")
    volunteer = create_user("Volunteer", "volunteer@test.com", "volunteer")
    db.session.add(VolunteerProfile(user_id=volunteer.id))
    db.session.add(NGOProfile(
        user_id=ngo.id,
        organization_name="Test NGO",
    ))

    donation = Donation(
        donor_id=donor.id,
        food_name="Prepared meals",
        quantity=10,
        pickup_location="Donor location",
        expiry_time=datetime.now(timezone.utc) + timedelta(hours=8),
        servings=servings,
        status="PICKUP_SCHEDULED",
    )
    db.session.add(donation)
    db.session.flush()

    delivery = Delivery(
        donation_id=donation.id,
        ngo_id=ngo.id,
        pickup_method=pickup_method,
        pickup_location=donation.pickup_location,
        delivery_location="NGO location",
        status="PENDING",
    )
    db.session.add(delivery)
    db.session.commit()
    return donor.id, ngo.id, volunteer.id, donation.id, delivery.id


def login(client, email):
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": "TestPass123"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.get_json()['access_token']}"}


def valid_donation_submission():
    return {
        "food_name": "Test prepared meals",
        "food_type": "cooked",
        "food_category": "vegetarian",
        "storage_condition": "refrigerated",
        "description": "Freshly prepared meal boxes",
        "quantity": 5,
        "unit": "kg",
        "servings": 5,
        "pickup_location": "Test pickup",
        "latitude": 12.5,
        "longitude": 77.0,
        "expiry_time": (
            datetime.now(timezone.utc) + timedelta(hours=8)
        ).isoformat(),
        "donation_age_hours": 1,
    }


@pytest.mark.parametrize(
    "field",
    [
        "food_name",
        "food_type",
        "food_category",
        "storage_condition",
        "quantity",
        "pickup_location",
        "expiry_time",
    ],
)
def test_donation_creation_requires_dashboard_form_fields(
    client,
    app,
    field,
):
    with app.app_context():
        create_user("Required Fields Donor", "required-fields@test.com", "donor")
        db.session.commit()
    headers = login(client, "required-fields@test.com")
    payload = valid_donation_submission()
    payload.pop(field)

    response = client.post(
        "/api/donations",
        headers=headers,
        json=payload,
    )

    assert response.status_code == 400
    assert f"{field} is required" in response.get_json()["error"]
    with app.app_context():
        assert Donation.query.count() == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("food_name", "  "),
        ("food_type", "unsupported"),
        ("food_category", "unsupported"),
        ("storage_condition", "unsupported"),
        ("quantity", 0),
        ("quantity", -1),
        ("quantity", True),
        ("quantity", "Infinity"),
        ("pickup_location", "  "),
        ("expiry_time", "not-a-date"),
        ("expiry_time", "past"),
        ("donation_age_hours", -1),
        ("servings", 0),
    ],
)
def test_donation_creation_rejects_invalid_dashboard_values(
    client,
    app,
    field,
    value,
):
    with app.app_context():
        create_user("Invalid Values Donor", "invalid-values@test.com", "donor")
        db.session.commit()
    headers = login(client, "invalid-values@test.com")
    payload = valid_donation_submission()
    if field == "expiry_time" and value == "past":
        value = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    payload[field] = value

    response = client.post(
        "/api/donations",
        headers=headers,
        json=payload,
    )

    assert response.status_code == 400, response.get_json()
    with app.app_context():
        assert Donation.query.count() == 0


def test_empty_dashboard_lists_and_admin_totals(client, app):
    with app.app_context():
        create_user("Empty Donor", "empty-donor@test.com", "donor")
        ngo = create_user("Empty NGO", "empty-ngo@test.com", "ngo")
        create_user("Empty Volunteer", "empty-volunteer@test.com", "volunteer")
        create_user("Empty Admin", "empty-admin@test.com", "admin")
        db.session.add(NGOProfile(
            user_id=ngo.id,
            organization_name="Empty Community Kitchen",
        ))
        db.session.commit()

    donor_headers = login(client, "empty-donor@test.com")
    ngo_headers = login(client, "empty-ngo@test.com")
    volunteer_headers = login(client, "empty-volunteer@test.com")
    admin_headers = login(client, "empty-admin@test.com")

    empty_responses = [
        client.get("/api/donations/my", headers=donor_headers),
        client.get("/api/ngo/available-donations", headers=ngo_headers),
        client.get("/api/ngo/claims", headers=ngo_headers),
        client.get("/api/delivery/my-deliveries", headers=ngo_headers),
        client.get(
            "/api/volunteer/available-deliveries",
            headers=volunteer_headers,
        ),
        client.get("/api/volunteer/my-deliveries", headers=volunteer_headers),
        client.get("/api/admin/donations", headers=admin_headers),
        client.get("/api/admin/deliveries", headers=admin_headers),
    ]
    for response in empty_responses:
        assert response.status_code == 200
        assert response.get_json().get("data") == []

    stats = client.get("/api/admin/stats", headers=admin_headers)
    assert stats.status_code == 200
    assert stats.get_json()["data"] == {
        "users": 4,
        "donations": 0,
        "completed_donations": 0,
        "pending_donations": 0,
        "high_priority_food": 0,
        "ngos": 1,
        "deliveries": 0,
        "total_reward_points": 0,
    }


def test_volunteer_delivery_lifecycle_awards_points_once(client, app):
    donor_id, _, _, donation_id, delivery_id = create_delivery()
    headers = login(client, "volunteer@test.com")
    donor_headers = login(client, "donor@test.com")
    with app.app_context():
        create_user("Other Volunteer", "other-lifecycle@test.com", "volunteer")
        db.session.commit()
    other_volunteer_headers = login(client, "other-lifecycle@test.com")

    accepted = client.post(
        f"/api/volunteer/delivery/{delivery_id}/accept",
        headers=headers,
    )
    assert accepted.status_code == 200
    pickup_qr = client.get(
        f"/api/donations/{donation_id}/qr",
        headers=donor_headers,
    )
    assert pickup_qr.status_code == 200
    pickup_payload = pickup_qr.get_json()["data"]["payload"]
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/pickup",
        headers=other_volunteer_headers,
        json={"qr_payload": pickup_payload},
    ).status_code == 403
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/start",
        headers=other_volunteer_headers,
    ).status_code == 403
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/complete",
        headers=other_volunteer_headers,
    ).status_code == 403
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/start",
        headers=headers,
    ).status_code == 400

    picked_up = client.post(
        f"/api/volunteer/delivery/{delivery_id}/pickup",
        headers=headers,
        json={"qr_payload": pickup_payload},
    )
    assert picked_up.status_code == 200
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/pickup",
        headers=headers,
        json={"qr_payload": pickup_payload},
    ).status_code == 409
    with app.app_context():
        delivery = Delivery.query.get(delivery_id)
        assert delivery.status == "PICKED_UP"
        assert delivery.pickup_time is not None

    started = client.post(
        f"/api/volunteer/delivery/{delivery_id}/start",
        headers=headers,
    )
    assert started.status_code == 200
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/start",
        headers=headers,
    ).status_code == 400

    completed = client.post(
        f"/api/volunteer/delivery/{delivery_id}/complete",
        headers=headers,
    )
    assert completed.status_code == 200
    assert completed.get_json()["reward_points_awarded"] == 4

    duplicate = client.post(
        f"/api/volunteer/delivery/{delivery_id}/complete",
        headers=headers,
    )
    assert duplicate.status_code == 400

    with app.app_context():
        assert User.query.get(donor_id).reward_points == 4
        donation = Donation.query.get(donation_id)
        assert donation.reward_points == 4
        assert donation.status == "COMPLETED"
        assert Delivery.query.get(delivery_id).status == "DELIVERED"


def test_ngo_cannot_complete_a_volunteer_delivery(client, app):
    donor_id, _, _, donation_id, delivery_id = create_delivery(servings=7)
    headers = login(client, "ngo@test.com")

    with app.app_context():
        delivery = Delivery.query.get(delivery_id)
        delivery.status = "IN_TRANSIT"
        Donation.query.get(donation_id).status = "IN_TRANSIT"
        db.session.commit()

    completed = client.put(
        f"/api/delivery/{delivery_id}/complete",
        headers=headers,
    )
    assert completed.status_code == 400
    assert completed.get_json()["success"] is False

    with app.app_context():
        assert User.query.get(donor_id).reward_points == 0
        assert Donation.query.get(donation_id).reward_points == 0
        assert Donation.query.get(donation_id).status == "IN_TRANSIT"
        assert Delivery.query.get(delivery_id).status == "IN_TRANSIT"


def test_donor_to_ngo_self_pickup_confirms_receipt_and_awards_once(client, app):
    with app.app_context():
        donor = create_user("Self Donor", "self-donor@test.com", "donor")
        create_user("Self NGO", "self-ngo@test.com", "ngo")
        create_user("Other NGO", "self-other-ngo@test.com", "ngo")
        create_user(
            "Self Volunteer",
            "self-volunteer@test.com",
            "volunteer",
        )
        donor_id = donor.id
        db.session.commit()

    donor_headers = login(client, "self-donor@test.com")
    ngo_headers = login(client, "self-ngo@test.com")
    other_ngo_headers = login(client, "self-other-ngo@test.com")
    volunteer_headers = login(client, "self-volunteer@test.com")

    created = client.post(
        "/api/donations",
        headers=donor_headers,
        json={
            "food_name": "Fresh lunch packs",
            "food_type": "cooked",
            "food_category": "vegetarian",
            "storage_condition": "refrigerated",
            "quantity": 6,
            "unit": "kg",
            "servings": 6,
            "pickup_location": "Donor kitchen",
            "latitude": 12.5,
            "longitude": 77.0,
            "expiry_time": (
                datetime.now(timezone.utc) + timedelta(hours=6)
            ).isoformat(),
            "donation_age_hours": 1,
        },
    )
    assert created.status_code == 201
    donation_id = created.get_json()["data"]["id"]
    priority = created.get_json()["data"]["ml_priority"]
    assert priority["priority"]
    assert isinstance(priority["confidence"], (int, float))

    donor_list = client.get("/api/donations/my", headers=donor_headers)
    assert [item["id"] for item in donor_list.get_json()["data"]] == [donation_id]
    available = client.get(
        "/api/ngo/available-donations",
        headers=ngo_headers,
    )
    assert [item["id"] for item in available.get_json()["data"]] == [donation_id]

    claimed = client.post(
        f"/api/ngo/claim/{donation_id}",
        headers=ngo_headers,
        json={},
    )
    assert claimed.status_code == 200
    duplicate_claim = client.post(
        f"/api/ngo/claim/{donation_id}",
        headers=ngo_headers,
        json={},
    )
    assert duplicate_claim.status_code == 409
    competing_claim = client.post(
        f"/api/ngo/claim/{donation_id}",
        headers=other_ngo_headers,
        json={},
    )
    assert competing_claim.status_code == 409

    delivery_response = client.post(
        "/api/delivery",
        headers=ngo_headers,
        json={
            "donation_id": donation_id,
            "pickup_method": "SELF_PICKUP",
        },
    )
    assert delivery_response.status_code == 201
    delivery_id = delivery_response.get_json()["data"]["id"]
    assert delivery_response.get_json()["data"]["pickup_method"] == "SELF_PICKUP"
    assert delivery_response.get_json()["data"]["volunteer_id"] is None
    assert client.post(
        "/api/delivery",
        headers=other_ngo_headers,
        json={
            "donation_id": donation_id,
            "pickup_method": "SELF_PICKUP",
        },
    ).status_code == 403
    assert client.post(
        "/api/delivery",
        headers=ngo_headers,
        json={
            "donation_id": donation_id,
            "pickup_method": "INVALID",
        },
    ).status_code == 400

    volunteer_list = client.get(
        "/api/volunteer/available-deliveries",
        headers=volunteer_headers,
    )
    assert volunteer_list.get_json()["data"] == []
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/accept",
        headers=volunteer_headers,
    ).status_code == 400
    assert client.post(
        f"/api/delivery/{delivery_id}/confirm-receipt",
        headers=other_ngo_headers,
        json={},
    ).status_code == 403
    assert client.post(
        f"/api/delivery/{delivery_id}/confirm-receipt",
        headers=volunteer_headers,
        json={},
    ).status_code == 403
    assert client.put(
        f"/api/delivery/{delivery_id}/complete",
        headers=ngo_headers,
    ).status_code == 400

    received = client.post(
        f"/api/delivery/{delivery_id}/confirm-receipt",
        headers=ngo_headers,
        json={},
    )
    assert received.status_code == 200
    assert received.get_json()["reward_points_awarded"] == 6
    assert received.get_json()["data"]["status"] == "DELIVERED"
    assert received.get_json()["data"]["pickup_time"]
    assert received.get_json()["data"]["actual_delivery_time"]
    assert client.post(
        f"/api/delivery/{delivery_id}/confirm-receipt",
        headers=ngo_headers,
        json={},
    ).status_code == 400

    claims = client.get("/api/ngo/claims", headers=ngo_headers)
    assert claims.status_code == 200
    assert claims.get_json()["data"][0]["status"] == "COMPLETED"
    assert claims.get_json()["data"][0]["donation"]["status"] == "COMPLETED"
    ngo_analytics = client.get("/api/analytics/ngo", headers=ngo_headers)
    assert ngo_analytics.get_json()["data"]["accepted"] == 0
    assert ngo_analytics.get_json()["data"]["completed"] == 1
    with app.app_context():
        assert User.query.get(donor_id).reward_points == 6
        assert Donation.query.get(donation_id).reward_points == 6
        assert Delivery.query.get(delivery_id).volunteer_id is None


def test_only_donors_can_create_donations(client, app):
    with app.app_context():
        create_user("Role NGO", "role-ngo@test.com", "ngo")
        db.session.commit()
    ngo_headers = login(client, "role-ngo@test.com")

    response = client.post(
        "/api/donations",
        headers=ngo_headers,
        json={
            "food_name": "Not a donor submission",
            "quantity": 1,
            "pickup_location": "Test location",
            "expiry_time": (
                datetime.now(timezone.utc) + timedelta(hours=2)
            ).isoformat(),
        },
    )
    assert response.status_code == 403


def test_donation_cannot_be_claimed_more_than_once(client, app):
    with app.app_context():
        donor = create_user("Claim Donor", "claim-donor@test.com", "donor")
        ngo = create_user("Claim NGO", "claim-ngo@test.com", "ngo")
        create_user(
            "Other Claim NGO",
            "other-claim-ngo@test.com",
            "ngo",
        )
        donation = Donation(
            donor_id=donor.id,
            food_name="Claim test meals",
            quantity=4,
            pickup_location="Donor location",
            expiry_time=datetime.now(timezone.utc) + timedelta(hours=8),
            servings=4,
            status="AVAILABLE",
        )
        db.session.add(donation)
        db.session.commit()
        donation_id = donation.id
        ngo_id = ngo.id

    ngo_headers = login(client, "claim-ngo@test.com")
    competing_ngo_headers = login(client, "other-claim-ngo@test.com")

    claimed = client.post(
        f"/api/ngo/claim/{donation_id}",
        headers=ngo_headers,
    )
    assert claimed.status_code == 200

    duplicate_claim = client.post(
        f"/api/ngo/claim/{donation_id}",
        headers=ngo_headers,
    )
    assert duplicate_claim.status_code == 409
    assert duplicate_claim.get_json()["error"] == "Donation already claimed"

    competing_claim = client.post(
        f"/api/ngo/claim/{donation_id}",
        headers=competing_ngo_headers,
    )
    assert competing_claim.status_code == 409

    with app.app_context():
        assert Claim.query.filter_by(donation_id=donation_id).count() == 1
        donation = Donation.query.get(donation_id)
        assert donation.status == "ACCEPTED"
        assert donation.claimed_by == ngo_id


def test_legacy_delivery_schema_upgrade_preserves_rows():
    legacy_app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "JWT_SECRET_KEY": "isolated-test-signing-key-with-more-than-32-bytes",
        "INITIALIZE_DATABASE": False,
    })

    with legacy_app.app_context():
        db.session.execute(text(
            "CREATE TABLE deliveries ("
            "id INTEGER PRIMARY KEY, "
            "status VARCHAR(30) NOT NULL)"
        ))
        db.session.execute(text(
            "INSERT INTO deliveries (status) VALUES ('PENDING')"
        ))
        db.session.commit()

        ensure_delivery_schema()
        ensure_delivery_schema()
        ensure_pickup_qr_schema()
        ensure_pickup_qr_schema()

        delivery = db.session.execute(text(
            "SELECT status, pickup_method, pickup_qr_token_hash, "
            "pickup_qr_expires_at, pickup_qr_used_at FROM deliveries"
        )).one()
        assert delivery == ("PENDING", "VOLUNTEER", None, None, None)


def test_delivery_without_recorded_servings_awards_no_points(client):
        donor_id, _, _, donation_id, delivery_id = create_delivery(servings=None)
        headers = login(client, "volunteer@test.com")
        donor_headers = login(client, "donor@test.com")

        assert client.post(
            f"/api/volunteer/delivery/{delivery_id}/accept",
            headers=headers,
        ).status_code == 200
        qr = client.get(
            f"/api/donations/{donation_id}/qr",
            headers=donor_headers,
        )
        assert qr.status_code == 200
        assert client.post(
            f"/api/volunteer/delivery/{delivery_id}/pickup",
            headers=headers,
            json={"qr_payload": qr.get_json()["data"]["payload"]},
        ).status_code == 200
        assert client.post(
            f"/api/volunteer/delivery/{delivery_id}/start",
            headers=headers,
        ).status_code == 200
        completed = client.post(
            f"/api/volunteer/delivery/{delivery_id}/complete",
            headers=headers,
        )

        assert completed.status_code == 200
        assert completed.get_json()["reward_points_awarded"] == 0
        assert User.query.get(donor_id).reward_points == 0


def test_ngo_claim_to_volunteer_completion_uses_saved_coordinates_and_awards_once(
    client,
    app,
):
    with app.app_context():
        donor = create_user("Route Donor", "route-donor@test.com", "donor")
        ngo = create_user("Route NGO", "route-ngo@test.com", "ngo")
        other_ngo = create_user(
            "Other Route NGO",
            "other-route-ngo@test.com",
            "ngo",
        )
        volunteer = create_user(
            "Route Volunteer",
            "route-volunteer@test.com",
            "volunteer",
        )
        create_user("Route Admin", "route-admin@test.com", "admin")
        db.session.add_all([
            NGOProfile(
                user_id=ngo.id,
                organization_name="Route Test NGO",
                address="NGO delivery address",
                latitude=12.51,
                longitude=77.02,
                food_types_required="cooked, vegetarian",
                capacity=10,
            ),
            NGOProfile(
                user_id=other_ngo.id,
                organization_name="Other Route NGO",
                address="Other NGO address",
                latitude=13.2,
                longitude=77.9,
                food_types_required="dairy",
                capacity=1,
            ),
            VolunteerProfile(user_id=volunteer.id),
        ])
        db.session.commit()
        donor_id = donor.id
        ngo_id = ngo.id

    donor_headers = login(client, "route-donor@test.com")
    ngo_headers = login(client, "route-ngo@test.com")
    other_ngo_headers = login(client, "other-route-ngo@test.com")
    volunteer_headers = login(client, "route-volunteer@test.com")
    admin_headers = login(client, "route-admin@test.com")

    def assert_admin_state_matches_database():
        stats_response = client.get("/api/admin/stats", headers=admin_headers)
        assert stats_response.status_code == 200
        with app.app_context():
            active_statuses = (
                "AVAILABLE",
                "MATCHED",
                "ACCEPTED",
                "PICKUP_SCHEDULED",
                "PICKED_UP",
                "IN_TRANSIT",
            )
            expected_stats = {
                "users": User.query.count(),
                "donations": Donation.query.count(),
                "completed_donations": Donation.query.filter(
                    Donation.status.in_(("COMPLETED", "DELIVERED"))
                ).count(),
                "pending_donations": Donation.query.filter(
                    Donation.status.in_(active_statuses)
                ).count(),
                "high_priority_food": Donation.query.filter_by(
                    priority="HIGH"
                ).count(),
                "ngos": NGOProfile.query.count(),
                "deliveries": Delivery.query.count(),
                "total_reward_points": sum(
                    user.reward_points or 0
                    for user in User.query.all()
                ),
            }
            expected_donations = {
                donation.id: donation.status
                for donation in Donation.query.all()
            }
            expected_deliveries = {
                delivery.id: delivery.status
                for delivery in Delivery.query.all()
            }
            expected_analytics = {
                "total_users": User.query.count(),
                "total_donations": Donation.query.count(),
                "available": Donation.query.filter_by(status="AVAILABLE").count(),
                "matched": Donation.query.filter_by(status="MATCHED").count(),
                "accepted": Donation.query.filter_by(status="ACCEPTED").count(),
                "pickup_scheduled": Donation.query.filter_by(
                    status="PICKUP_SCHEDULED"
                ).count(),
                "picked_up": Donation.query.filter_by(status="PICKED_UP").count(),
                "in_transit": Donation.query.filter_by(status="IN_TRANSIT").count(),
                "delivered": Donation.query.filter(
                    Donation.status.in_(("DELIVERED", "COMPLETED"))
                ).count(),
                "expired": Donation.query.filter_by(status="EXPIRED").count(),
                "total_deliveries": Delivery.query.count(),
            }
        assert stats_response.get_json()["data"] == expected_stats
        analytics_response = client.get(
            "/api/analytics/admin",
            headers=admin_headers,
        )
        assert analytics_response.status_code == 200
        assert analytics_response.get_json()["data"] == expected_analytics

        admin_donations = client.get(
            "/api/admin/donations",
            headers=admin_headers,
        )
        admin_deliveries = client.get(
            "/api/admin/deliveries",
            headers=admin_headers,
        )
        assert admin_donations.status_code == admin_deliveries.status_code == 200
        assert {
            item["id"]: item["status"]
            for item in admin_donations.get_json()["data"]
        } == expected_donations
        assert {
            item["id"]: item["status"]
            for item in admin_deliveries.get_json()["data"]
        } == expected_deliveries

    assert_admin_state_matches_database()

    created = client.post(
        "/api/donations",
        headers=donor_headers,
        json={
            "food_name": "Route test meals",
            "food_type": "cooked",
            "food_category": "vegetarian",
            "storage_condition": "refrigerated",
            "description": "Freshly prepared meal boxes",
            "quantity": 5,
            "unit": "kg",
            "servings": 5,
            "pickup_location": "Donor pickup address",
            "latitude": 12.50,
            "longitude": 77.00,
            "expiry_time": (
                datetime.now(timezone.utc) + timedelta(hours=8)
            ).isoformat(),
            "donation_age_hours": 1,
        },
    )
    assert created.status_code == 201
    created_data = created.get_json()["data"]
    donation_id = created_data["id"]
    assert created_data["status"] == "AVAILABLE"
    assert created_data["food_name"] == "Route test meals"
    assert created_data["quantity"] == 5
    assert created_data["pickup_location"] == "Donor pickup address"
    assert created_data["storage_condition"] == "refrigerated"
    assert created_data["food_category"] == "vegetarian"
    prediction = created_data["ml_priority"]
    assert prediction["priority"] == created_data["priority"]
    assert 0 <= prediction["confidence"] <= 1
    own_donations = client.get("/api/donations/my", headers=donor_headers)
    refreshed_donations = client.get("/api/donations/my", headers=donor_headers)
    assert own_donations.get_json()["data"] == refreshed_donations.get_json()["data"]
    donor_donation = own_donations.get_json()["data"][0]
    assert donor_donation["id"] == donation_id
    assert donor_donation["priority"] == prediction["priority"]
    assert donor_donation["status"] == "AVAILABLE"

    available = client.get(
        "/api/ngo/available-donations",
        headers=ngo_headers,
    )
    assert available.status_code == 200
    available_donation = available.get_json()["data"][0]
    assert available_donation["id"] == donation_id
    assert available_donation["food_type"] == "cooked"
    assert available_donation["food_category"] == "vegetarian"
    assert available_donation["storage_condition"] == "refrigerated"
    assert available_donation["servings"] == 5
    assert available_donation["description"] == "Freshly prepared meal boxes"

    matches = client.get(
        f"/api/ngo/smart-matches/{donation_id}",
        headers=ngo_headers,
    )
    assert matches.status_code == 200
    ngo_match = next(
        item
        for item in matches.get_json()["matches"]
        if item["ngo_id"] == ngo_id
    )
    assert isinstance(ngo_match["match_score"], (int, float))
    assert {
        "Food matches NGO requirement",
        "Nearby donor",
        "NGO has sufficient capacity",
    }.issubset(set(ngo_match["reasons"]))
    other_matches = client.get(
        f"/api/ngo/smart-matches/{donation_id}",
        headers=other_ngo_headers,
    )
    other_match = next(
        item
        for item in other_matches.get_json()["matches"]
        if item["organization_name"] == "Other Route NGO"
    )
    assert ngo_match["match_score"] > other_match["match_score"]

    claimed = client.post(
        f"/api/ngo/claim/{donation_id}",
        headers=ngo_headers,
        json={},
    )
    assert claimed.status_code == 200
    competing_claim = client.post(
        f"/api/ngo/claim/{donation_id}",
        headers=other_ngo_headers,
    )
    assert competing_claim.status_code == 409
    assert "no longer available" in competing_claim.get_json()["error"].lower()
    assert client.get(
        "/api/ngo/available-donations",
        headers=ngo_headers,
    ).get_json()["data"] == []
    assert client.get(
        "/api/ngo/available-donations",
        headers=other_ngo_headers,
    ).get_json()["data"] == []
    donor_after_acceptance = client.get(
        "/api/donations/my",
        headers=donor_headers,
    ).get_json()["data"][0]
    assert donor_after_acceptance["status"] == "ACCEPTED"
    claims = client.get("/api/ngo/claims", headers=ngo_headers)
    assert claims.status_code == 200
    assert claims.get_json()["data"][0]["donation"]["id"] == donation_id
    assert claims.get_json()["data"][0]["donation"]["status"] == "ACCEPTED"
    assert client.get(
        "/api/volunteer/available-deliveries",
        headers=volunteer_headers,
    ).get_json()["data"] == []
    with app.app_context():
        assert Claim.query.filter_by(
            donation_id=donation_id,
        ).one().status == "ACCEPTED"
    assert_admin_state_matches_database()

    scheduled = client.post(
        "/api/delivery",
        headers=ngo_headers,
        json={
            "donation_id": donation_id,
            "pickup_method": "VOLUNTEER",
        },
    )
    assert scheduled.status_code == 201
    assert scheduled.get_json()["data"]["pickup_method"] == "VOLUNTEER"
    assert scheduled.get_json()["data"]["status"] == "PENDING"
    assert client.get(
        "/api/donations/my",
        headers=donor_headers,
    ).get_json()["data"][0]["status"] == "PICKUP_SCHEDULED"
    route = scheduled.get_json()["route"]
    assert route["route_status"] == "Route calculated"
    assert route["distance_km"] > 0
    delivery_id = scheduled.get_json()["data"]["id"]
    assert_admin_state_matches_database()

    delivery_list = client.get(
        "/api/delivery/my-deliveries",
        headers=ngo_headers,
    )
    assert delivery_list.status_code == 200
    stored_route = delivery_list.get_json()["data"][0]
    assert (
        stored_route["pickup_latitude"],
        stored_route["pickup_longitude"],
        stored_route["delivery_latitude"],
        stored_route["delivery_longitude"],
    ) == (12.50, 77.00, 12.51, 77.02)

    available_deliveries = client.get(
        "/api/volunteer/available-deliveries",
        headers=volunteer_headers,
    )
    assert [
        item["id"] for item in available_deliveries.get_json()["data"]
    ] == [delivery_id]
    assert client.get(
        "/api/volunteer/my-deliveries",
        headers=volunteer_headers,
    ).get_json()["data"] == []
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/accept",
        headers=volunteer_headers,
    ).status_code == 200
    available_after_claim = client.get(
        "/api/volunteer/available-deliveries",
        headers=volunteer_headers,
    )
    my_deliveries = client.get(
        "/api/volunteer/my-deliveries",
        headers=volunteer_headers,
    )
    assert available_after_claim.get_json()["data"] == []
    assert my_deliveries.get_json()["data"][0]["status"] == "ASSIGNED"
    assert my_deliveries.get_json()["data"][0]["id"] == delivery_id
    assert_admin_state_matches_database()

    pickup_qr = client.get(
        f"/api/donations/{donation_id}/qr",
        headers=donor_headers,
    )
    assert pickup_qr.status_code == 200
    reopened_qr = client.get(
        f"/api/donations/{donation_id}/qr",
        headers=donor_headers,
    )
    assert reopened_qr.status_code == 200
    assert (
        reopened_qr.get_json()["data"]["payload"]
        == pickup_qr.get_json()["data"]["payload"]
    )
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/pickup",
        headers=volunteer_headers,
        json={"qr_payload": pickup_qr.get_json()["data"]["payload"]},
    ).status_code == 200
    repeated_pickup = client.post(
        f"/api/volunteer/delivery/{delivery_id}/pickup",
        headers=volunteer_headers,
        json={"qr_payload": pickup_qr.get_json()["data"]["payload"]},
    )
    assert repeated_pickup.status_code == 409
    assert client.get(
        "/api/donations/my",
        headers=donor_headers,
    ).get_json()["data"][0]["status"] == "PICKED_UP"
    assert client.get(
        "/api/ngo/claims",
        headers=ngo_headers,
    ).get_json()["data"][0]["donation"]["status"] == "PICKED_UP"
    assert_admin_state_matches_database()
    assert client.post(
        f"/api/volunteer/delivery/{delivery_id}/start",
        headers=volunteer_headers,
    ).status_code == 200
    assert client.get(
        "/api/donations/my",
        headers=donor_headers,
    ).get_json()["data"][0]["status"] == "IN_TRANSIT"
    assert_admin_state_matches_database()
    completed = client.post(
        f"/api/volunteer/delivery/{delivery_id}/complete",
        headers=volunteer_headers,
    )
    assert completed.status_code == 200
    assert completed.get_json()["reward_points_awarded"] == 5

    duplicate = client.post(
        f"/api/volunteer/delivery/{delivery_id}/complete",
        headers=volunteer_headers,
    )
    assert duplicate.status_code == 400
    final_donor = client.get(
        "/api/donations/my",
        headers=donor_headers,
    ).get_json()["data"][0]
    final_claim = client.get(
        "/api/ngo/claims",
        headers=ngo_headers,
    ).get_json()["data"][0]
    final_delivery = client.get(
        "/api/volunteer/my-deliveries",
        headers=volunteer_headers,
    ).get_json()["data"][0]
    assert final_donor["status"] == "COMPLETED"
    assert final_claim["status"] == "COMPLETED"
    assert final_claim["donation"]["status"] == "COMPLETED"
    assert final_delivery["status"] == "DELIVERED"
    ngo_analytics = client.get("/api/analytics/ngo", headers=ngo_headers)
    assert ngo_analytics.status_code == 200
    assert ngo_analytics.get_json()["data"]["accepted"] == 0
    assert ngo_analytics.get_json()["data"]["completed"] == 1
    donor_analytics = client.get("/api/analytics/donor", headers=donor_headers)
    assert donor_analytics.status_code == 200
    assert donor_analytics.get_json()["data"]["delivered"] == 1
    assert_admin_state_matches_database()
    with app.app_context():
        assert User.query.get(donor_id).reward_points == 5
        assert Donation.query.get(donation_id).reward_points == 5
        assert Claim.query.filter_by(donation_id=donation_id).one().status == "COMPLETED"


def test_delivery_details_are_limited_to_the_owning_ngo_or_assigned_volunteer(
        client,
):
        _, _, _, _, delivery_id = create_delivery()
        other_ngo = create_user("Other NGO", "other-ngo@test.com", "ngo")
        other_volunteer = create_user(
            "Other Volunteer",
            "other-volunteer@test.com",
            "volunteer",
        )
        db.session.add(NGOProfile(
            user_id=other_ngo.id,
            organization_name="Other NGO",
        ))
        db.session.add(VolunteerProfile(user_id=other_volunteer.id))
        db.session.commit()

        ngo_headers = login(client, "ngo@test.com")
        other_ngo_headers = login(client, "other-ngo@test.com")
        volunteer_headers = login(client, "volunteer@test.com")
        other_volunteer_headers = login(client, "other-volunteer@test.com")

        assert client.get(
            f"/api/delivery/{delivery_id}",
            headers=ngo_headers,
        ).status_code == 200
        assert client.get(
            f"/api/delivery/{delivery_id}",
            headers=other_ngo_headers,
        ).status_code == 403
        assert client.get(
            f"/api/delivery/{delivery_id}",
            headers=volunteer_headers,
        ).status_code == 403

        accepted = client.post(
            f"/api/volunteer/delivery/{delivery_id}/accept",
            headers=volunteer_headers,
        )
        assert accepted.status_code == 200
        volunteer_donations = client.get(
            "/api/donations",
            headers=volunteer_headers,
        )
        assert volunteer_donations.status_code == 200
        assert len(volunteer_donations.get_json()["data"]) == 1
        assert client.get(
            f"/api/delivery/{delivery_id}",
            headers=volunteer_headers,
        ).status_code == 200
        assert client.get(
            "/api/donations",
            headers=other_volunteer_headers,
        ).get_json()["data"] == []
        assert client.get(
            f"/api/donations/{volunteer_donations.get_json()['data'][0]['id']}",
            headers=other_volunteer_headers,
        ).status_code == 403
        assert client.get(
            f"/api/delivery/{delivery_id}",
            headers=other_volunteer_headers,
        ).status_code == 403
