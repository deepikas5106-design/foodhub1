from datetime import datetime, timezone
import hmac

from flask import Blueprint, request, jsonify

from flask_jwt_extended import get_jwt_identity

from extensions import db
from sqlalchemy import update

from models import (
    VolunteerProfile,
    Delivery,
    Donation,
    Claim,
)

from routes.utils.decorators import role_required
from routes.utils.rewards import award_donor_reward_points
from routes.utils.coordinates import parse_coordinate_pair
from routes.notifications import queue_notification
from routes.utils.pickup_qr import hash_pickup_token, parse_pickup_payload


volunteer_bp = Blueprint(
    "volunteer",
    __name__
)


def _validated_profile_data(data, partial=False):
    if not isinstance(data, dict):
        return None, "A JSON object is required"

    result = {}
    for field, max_length in (
        ("vehicle_type", 50),
        ("phone", 20),
        ("city", 100),
    ):
        if partial and field not in data:
            continue

        value = data.get(field)
        if value is not None and not isinstance(value, str):
            return None, f"{field} must be text"

        value = (value or "").strip()
        if len(value) > max_length:
            return None, f"{field} must be {max_length} characters or fewer"
        result[field] = value or None

    if not partial or "latitude" in data or "longitude" in data:
        latitude, longitude, error = parse_coordinate_pair(
            data.get("latitude"),
            data.get("longitude"),
        )
        if error:
            return None, error
        result["latitude"] = latitude
        result["longitude"] = longitude

    return result, None


@volunteer_bp.route(
    "/profile",
    methods=["POST"]
)
@role_required("volunteer")
def create_profile():

    user_id = int(
        get_jwt_identity()
    )

    if VolunteerProfile.query.filter_by(
        user_id=user_id
    ).first():

        return jsonify({
            "success": False,
            "error":
                "Profile already exists"
        }), 409

    profile_data, error = _validated_profile_data(
        request.get_json(silent=True) or {}
    )
    if error:
        return jsonify({
            "success": False,
            "error": error,
        }), 400

    profile = VolunteerProfile(
        user_id=user_id,
        **profile_data,
        availability="AVAILABLE"
    )

    db.session.add(profile)
    db.session.commit()

    return jsonify({
        "success": True,
        "data":
            profile.to_dict()
    }), 201


@volunteer_bp.route(
    "/profile",
    methods=["PUT"]
)
@role_required("volunteer")
def update_profile():
    user_id = int(get_jwt_identity())
    profile = VolunteerProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        return jsonify({
            "success": False,
            "error": "Profile not found",
        }), 404

    profile_data, error = _validated_profile_data(
        request.get_json(silent=True) or {},
        partial=True,
    )
    if error:
        return jsonify({
            "success": False,
            "error": error,
        }), 400

    for field, value in profile_data.items():
        setattr(profile, field, value)

    db.session.commit()
    return jsonify({
        "success": True,
        "data": profile.to_dict(),
    })


@volunteer_bp.route(
    "/profile",
    methods=["GET"]
)
@role_required("volunteer")
def get_profile():

    user_id = int(
        get_jwt_identity()
    )

    profile = VolunteerProfile.query.filter_by(
        user_id=user_id
    ).first()

    if not profile:

        return jsonify({
            "success": False,
            "error":
                "Profile not found"
        }), 404

    return jsonify({
        "success": True,
        "data":
            profile.to_dict()
    })


@volunteer_bp.route(
    "/available-deliveries",
    methods=["GET"]
)
@role_required("volunteer")
def available_deliveries():

    deliveries = Delivery.query.filter_by(
        status="PENDING",
        pickup_method="VOLUNTEER",
    ).all()

    return jsonify({
        "success": True,
        "data": [
            delivery.to_dict()
            for delivery in deliveries
        ]
    })


@volunteer_bp.route(
    "/my-deliveries",
    methods=["GET"]
)
@role_required("volunteer")
def my_deliveries():

    user_id = int(
        get_jwt_identity()
    )

    deliveries = Delivery.query.filter_by(
        volunteer_id=user_id
    ).all()

    return jsonify({
        "success": True,
        "data": [
            delivery.to_dict()
            for delivery in deliveries
        ]
    })


@volunteer_bp.route(
    "/delivery/<int:delivery_id>/accept",
    methods=["POST"]
)
@role_required("volunteer")
def accept_delivery(delivery_id):

    user_id = int(
        get_jwt_identity()
    )

    delivery = Delivery.query.get(
        delivery_id
    )

    if not delivery:

        return jsonify({
            "success": False,
            "error":
                "Delivery not found"
        }), 404

    if delivery.pickup_method != "VOLUNTEER":
        return jsonify({
            "success": False,
            "error": "This pickup was not assigned to volunteers"
        }), 400

    assignment = db.session.execute(
        update(Delivery)
        .where(
            Delivery.id == delivery_id,
            Delivery.status == "PENDING",
            Delivery.pickup_method == "VOLUNTEER",
            Delivery.volunteer_id.is_(None),
        )
        .values(
            volunteer_id=user_id,
            status="ASSIGNED",
        )
    )
    if assignment.rowcount != 1:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error":
                "Delivery unavailable"
        }), 400

    profile = VolunteerProfile.query.filter_by(
        user_id=user_id
    ).first()

    if profile:

        profile.availability = "BUSY"

    donation = Donation.query.get(delivery.donation_id)
    food_name = donation.food_name if donation else "your accepted delivery"
    queue_notification(
        user_id,
        f"You accepted delivery for '{food_name}'.",
        "DELIVERY_ACCEPTED",
    )
    queue_notification(
        delivery.ngo_id,
        f"A volunteer accepted pickup for '{food_name}'.",
        "VOLUNTEER_ASSIGNED",
    )
    if donation:
        queue_notification(
            donation.donor_id,
            f"A volunteer accepted pickup for your donation '{food_name}'.",
            "VOLUNTEER_ASSIGNED",
        )

    db.session.commit()

    return jsonify({
        "success": True,
        "message":
            "Delivery accepted",
        "data":
            delivery.to_dict()
    })


@volunteer_bp.route(
    "/delivery/<int:delivery_id>/pickup",
    methods=["POST"]
)
@role_required("volunteer")
def pickup(delivery_id):

    user_id = int(
        get_jwt_identity()
    )

    delivery = Delivery.query.get(
        delivery_id
    )

    if not delivery:

        return jsonify({
            "success": False,
            "error":
                "Delivery not found"
        }), 404

    if delivery.volunteer_id != user_id:

        return jsonify({
            "success": False,
            "error":
                "Not authorized"
        }), 403

    data = request.get_json(silent=True)
    qr_payload = data.get("qr_payload") if isinstance(data, dict) else None
    parsed_payload = parse_pickup_payload(qr_payload)
    if not parsed_payload:
        return jsonify({
            "success": False,
            "error": "A valid pickup QR payload is required"
        }), 400

    payload_delivery_id, payload_donation_id, token = parsed_payload
    if payload_delivery_id != delivery.id:
        return jsonify({
            "success": False,
            "error": "Pickup QR does not match this delivery"
        }), 400

    if (
        not delivery.pickup_qr_token_hash
        or not hmac.compare_digest(
            hash_pickup_token(token),
            delivery.pickup_qr_token_hash,
        )
    ):
        return jsonify({
            "success": False,
            "error": "Pickup QR is invalid"
        }), 400

    if delivery.pickup_qr_used_at is not None:
        return jsonify({
            "success": False,
            "error": "Pickup QR has already been used"
        }), 409

    now = datetime.now(timezone.utc)
    expires_at = delivery.pickup_qr_expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at is None or expires_at <= now:
        return jsonify({
            "success": False,
            "error": "Pickup QR has expired"
        }), 410

    if (
        delivery.status != "ASSIGNED"
        or delivery.pickup_method != "VOLUNTEER"
    ):
        return jsonify({
                "success": False,
                "error": "Delivery must be assigned before pickup"
        }), 400

    donation = Donation.query.get(delivery.donation_id)
    if not donation:
        return jsonify({
            "success": False,
            "error": "Donation not found"
        }), 404

    if payload_donation_id != donation.id:
        return jsonify({
            "success": False,
            "error": "Pickup QR does not match this donation"
        }), 400

    if donation.status != "PICKUP_SCHEDULED":
        return jsonify({
            "success": False,
            "error": "Donation is not awaiting pickup"
        }), 400

    pickup_time = now
    pickup_result = db.session.execute(
        update(Delivery)
        .where(
            Delivery.id == delivery_id,
            Delivery.volunteer_id == user_id,
            Delivery.status == "ASSIGNED",
            Delivery.pickup_method == "VOLUNTEER",
            Delivery.pickup_qr_token_hash == hash_pickup_token(token),
            Delivery.pickup_qr_used_at.is_(None),
            Delivery.pickup_qr_expires_at > pickup_time,
        )
        .values(
            status="PICKED_UP",
            pickup_time=pickup_time,
            pickup_qr_used_at=pickup_time,
        )
        .execution_options(synchronize_session=False)
    )
    if pickup_result.rowcount != 1:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "Delivery pickup was already recorded"
        }), 400

    donation_result = db.session.execute(
        update(Donation)
        .where(
            Donation.id == delivery.donation_id,
            Donation.status == "PICKUP_SCHEDULED",
        )
        .values(status="PICKED_UP")
    )
    if donation_result.rowcount != 1:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "Donation is not awaiting pickup"
        }), 400

    queue_notification(
        donation.donor_id,
        f"Your donation '{donation.food_name}' has been picked up.",
        "DONATION_PICKED_UP",
    )
    queue_notification(
        delivery.ngo_id,
        f"A volunteer picked up '{donation.food_name}'.",
        "DONATION_PICKED_UP",
    )

    db.session.commit()

    return jsonify({
        "success": True,
        "message":
            "Pickup QR verified and food picked up"
    })


@volunteer_bp.route(
    "/delivery/<int:delivery_id>/start",
    methods=["POST"]
)
@role_required("volunteer")
def start_delivery(delivery_id):

    user_id = int(
        get_jwt_identity()
    )

    delivery = Delivery.query.get(
        delivery_id
    )

    if not delivery:

        return jsonify({
            "success": False,
            "error":
                "Delivery not found"
        }), 404

    if delivery.volunteer_id != user_id:

        return jsonify({
            "success": False,
            "error":
                "Not authorized"
        }), 403

    if (
        delivery.status != "PICKED_UP"
        or delivery.pickup_method != "VOLUNTEER"
    ):
        return jsonify({
                "success": False,
                "error": "Food must be picked up before delivery can start"
        }), 400

    start_result = db.session.execute(
        update(Delivery)
        .where(
            Delivery.id == delivery_id,
            Delivery.volunteer_id == user_id,
            Delivery.status == "PICKED_UP",
            Delivery.pickup_method == "VOLUNTEER",
        )
        .values(status="IN_TRANSIT")
    )
    if start_result.rowcount != 1:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "Delivery cannot be started from its current status"
        }), 400

    if delivery.donation_id:
        donation = Donation.query.get(delivery.donation_id)
        donation_result = db.session.execute(
            update(Donation)
            .where(
                Donation.id == delivery.donation_id,
                Donation.status == "PICKED_UP",
            )
            .values(status="IN_TRANSIT")
        )
        if donation_result.rowcount != 1:
            db.session.rollback()
            return jsonify({
                "success": False,
                "error": "Donation is not ready for transit"
            }), 400
        if donation:
            queue_notification(
                donation.donor_id,
                f"Your donation '{donation.food_name}' is on its way to the NGO.",
                "DONATION_IN_TRANSIT",
            )
            queue_notification(
                delivery.ngo_id,
                f"Donation '{donation.food_name}' is on its way.",
                "DONATION_IN_TRANSIT",
            )

    db.session.commit()

    return jsonify({
        "success": True,
        "message":
            "Delivery started"
    })


@volunteer_bp.route(
    "/delivery/<int:delivery_id>/complete",
    methods=["POST"]
)
@role_required("volunteer")
def complete_delivery(delivery_id):

    user_id = int(
        get_jwt_identity()
    )

    delivery = Delivery.query.get(
        delivery_id
    )

    if not delivery:

        return jsonify({
            "success": False,
            "error":
                "Delivery not found"
        }), 404

    if delivery.volunteer_id != user_id:

        return jsonify({
            "success": False,
            "error":
                "Not authorized"
        }), 403

    if (
        delivery.status != "IN_TRANSIT"
        or delivery.pickup_method != "VOLUNTEER"
    ):
        return jsonify({
                "success": False,
                "error": "Delivery must be in transit before completion"
        }), 400

    donation = Donation.query.get(
        delivery.donation_id
    )

    if not donation:
        return jsonify({
                "success": False,
                "error": "Donation not found"
        }), 404

    if donation.status != "IN_TRANSIT":
        return jsonify({
                "success": False,
                "error": "Donation is not in transit"
        }), 400

    completed_at = datetime.now(timezone.utc)
    completion_result = db.session.execute(
        update(Delivery)
        .where(
            Delivery.id == delivery_id,
            Delivery.volunteer_id == user_id,
            Delivery.status == "IN_TRANSIT",
            Delivery.pickup_method == "VOLUNTEER",
        )
        .values(
            status="DELIVERED",
            actual_delivery_time=completed_at,
        )
    )
    if completion_result.rowcount != 1:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "Delivery was already completed"
        }), 400

    reward_points_awarded = award_donor_reward_points(donation)
    if reward_points_awarded is None:
        db.session.refresh(donation)
        if donation.status == "COMPLETED":
            return jsonify({
                "success": False,
                "error": "Donation already completed"
            }), 400
        reward_points_awarded = 0

    donation.status = "COMPLETED"
    donation.completed_at = completed_at
    db.session.execute(
        update(Claim)
        .where(
            Claim.donation_id == donation.id,
            Claim.ngo_id == delivery.ngo_id,
            Claim.status == "ACCEPTED",
        )
        .values(status="COMPLETED")
    )

    profile = VolunteerProfile.query.filter_by(
        user_id=user_id
    ).first()

    if profile:

        profile.availability = "AVAILABLE"

    queue_notification(
        donation.donor_id,
        f"Your donation '{donation.food_name}' was delivered successfully.",
        "DONATION_COMPLETED",
    )
    queue_notification(
        delivery.ngo_id,
        f"Donation '{donation.food_name}' has been delivered.",
        "DONATION_COMPLETED",
    )
    queue_notification(
        user_id,
        f"Delivery for '{donation.food_name}' is complete.",
        "DELIVERY_COMPLETED",
    )

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "Delivery completed",
        "reward_points_awarded": reward_points_awarded,
        "data": delivery.to_dict()
    })
