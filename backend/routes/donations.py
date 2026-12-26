import hmac
from math import isfinite
from datetime import datetime, timedelta, timezone

from flask import Blueprint, request, jsonify, current_app
from sqlalchemy.exc import SQLAlchemyError

from flask_jwt_extended import (
    jwt_required,
    get_jwt_identity,
    get_jwt
)

from extensions import db
from models import Donation, Delivery
from ml.predict import predict_food_priority
from routes.notifications import (
    queue_notification,
    queue_role_notification,
)
from routes.utils.freshness import calculate_freshness_priority
from routes.utils.coordinates import parse_coordinate_pair
from routes.utils.decorators import role_required
from routes.utils.pickup_qr import create_pickup_token
from ml.predict import (
    CATEGORY_ALIASES,
    FOOD_TYPE_ALIASES,
    STORAGE_ALIASES,
    infer_food_category,
    normalize_food_type,
    normalize_storage_condition,
)


donations_bp = Blueprint(
    "donations",
    __name__
)


@donations_bp.route(
    "",
    methods=["POST"]
)
@role_required("donor")
def create_donation():

    user_id = int(
        get_jwt_identity()
    )

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "error": "A JSON object is required",
        }), 400

    required_text_fields = (
        "food_name",
        "food_type",
        "food_category",
        "storage_condition",
        "pickup_location",
    )
    for field in required_text_fields:
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            return jsonify({
                "success": False,
                "error": f"{field} is required",
            }), 400

        data[field] = value.strip()

    for field in ("quantity", "expiry_time"):
        if field not in data or data[field] in (None, ""):
            return jsonify({
                "success": False,
                "error": f"{field} is required",
            }), 400

    try:
        if isinstance(data["quantity"], bool):
            raise ValueError
        quantity = float(
            data["quantity"]
        )
        if not isfinite(quantity) or quantity <= 0:
            raise ValueError

    except (ValueError, TypeError):

        return jsonify({
            "success": False,
            "error":
                "Quantity must be positive"
        }), 400

    try:

        expiry = datetime.fromisoformat(
            data["expiry_time"]
        )
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)

    except (TypeError, ValueError):

        return jsonify({
            "success": False,
            "error":
                "Invalid expiry_time format"
        }), 400

    if expiry <= datetime.now(timezone.utc):

        return jsonify({
            "success": False,
            "error":
                "Expiry time must be in the future"
        }), 400

    food_type = normalize_food_type(data["food_type"])
    valid_food_types = set(FOOD_TYPE_ALIASES) | set(FOOD_TYPE_ALIASES.values()) | {
        "raw",
        "other",
    }
    if food_type not in valid_food_types:
        return jsonify({
            "success": False,
            "error": "food_type is not supported",
        }), 400

    storage_condition = normalize_storage_condition(data["storage_condition"])
    valid_storage_conditions = set(STORAGE_ALIASES.values())
    if storage_condition not in valid_storage_conditions:
        return jsonify({
            "success": False,
            "error": "storage_condition is not supported",
        }), 400

    food_category = infer_food_category(
        food_type,
        data["food_category"],
    )
    valid_food_categories = set(CATEGORY_ALIASES.values())
    if food_category not in valid_food_categories:
        return jsonify({
            "success": False,
            "error": "food_category is not supported",
        }), 400

    try:
        if isinstance(data.get("donation_age_hours"), bool):
            raise ValueError
        donation_age_hours = float(data.get("donation_age_hours") or 0)
    except (TypeError, ValueError):
        return jsonify({
            "success": False,
            "error": "donation_age_hours must be numeric"
        }), 400

    if not isfinite(donation_age_hours) or donation_age_hours < 0:
        return jsonify({
            "success": False,
            "error": "donation_age_hours must be zero or greater"
        }), 400

    latitude, longitude, coordinate_error = parse_coordinate_pair(
        data.get("latitude"),
        data.get("longitude"),
    )
    if coordinate_error or latitude is None or longitude is None:
        return jsonify({
            "success": False,
            "error": (
                "Search for and confirm a pickup location to calculate "
                "its coordinates."
            )
        }), 400

    servings = data.get("servings")
    if servings in ("", None):
        servings = None
    else:
        try:
            if isinstance(servings, bool):
                raise ValueError
            servings = int(servings)
        except (TypeError, ValueError):
            return jsonify({
                "success": False,
                "error": "servings must be a positive whole number"
            }), 400
        if servings <= 0:
            return jsonify({
                "success": False,
                "error": "servings must be a positive whole number"
            }), 400

    expiry_hours = max(0.01, round((expiry - datetime.now(timezone.utc)).total_seconds() / 3600, 2))

    prediction = predict_food_priority(
        expiry_hours=expiry_hours,
        quantity=quantity,
        food_type=food_type,
        donation_age_hours=donation_age_hours,
        storage_condition=storage_condition,
        food_category=food_category,
    )

    if not prediction["success"]:
        return jsonify(prediction), 400

    donation = Donation(

        donor_id=user_id,

        food_name=data["food_name"],

        food_type=food_type,

        food_category=food_category,

        storage_condition=storage_condition,

        quantity=quantity,

        unit=data.get(
            "unit",
            "kg"
        ),

        servings=servings,

        description=data.get(
            "description"
        ),

        image=data.get(
            "image"
        ),

        pickup_location=data[
            "pickup_location"
        ],

        latitude=latitude,
        longitude=longitude,

        expiry_time=expiry,
        expiry_hours=expiry_hours,
        donation_age_hours=donation_age_hours,
        status="AVAILABLE",
        priority=prediction["priority"],
        priority_confidence=prediction["confidence"],
    )

    freshness = calculate_freshness_priority(
        expiry,
        donation.food_type
    )
    donation.status = "AVAILABLE"
    donation.priority = prediction["priority"]
    donation.priority_confidence = prediction["confidence"]
    donation.freshness_score = freshness["freshness_score"]
    donation.freshness_reason = freshness["reason"]

    db.session.add(donation)
    queue_notification(
        user_id=user_id,
        message=(
            f"New donation submitted: {donation.food_name} "
            f"({donation.priority})"
        ),
        notification_type="NEW_DONATION",
    )
    queue_role_notification(
        "admin",
        f"New donation submitted: {donation.food_name}",
        "NEW_DONATION",
    )
    queue_role_notification(
        "ngo",
        f"New donation available: {donation.food_name}.",
        "NEW_DONATION_AVAILABLE",
    )
    db.session.commit()

    response = donation.to_dict()
    response["freshness"] = freshness
    response["ml_priority"] = {
        "priority": donation.priority,
        "confidence": donation.priority_confidence
    }

    return jsonify({
        "success": True,
        "message":
            "Donation created successfully",
        "data":
            response
    }), 201


@donations_bp.route(
    "",
    methods=["GET"]
)
@jwt_required()
def get_donations():

    user_id = int(get_jwt_identity())
    role = get_jwt().get("role")

    if role == "admin":
        query = Donation.query
    elif role == "donor":
        query = Donation.query.filter_by(donor_id=user_id)
    elif role == "ngo":
        query = Donation.query.filter(
            (Donation.status.in_(("AVAILABLE", "MATCHED")))
            | (Donation.claimed_by == user_id)
        )
    elif role == "volunteer":
        assigned_donation_ids = db.session.query(
            Delivery.donation_id
        ).filter_by(volunteer_id=user_id)
        query = Donation.query.filter(
            Donation.id.in_(assigned_donation_ids)
        )
    else:
        return jsonify({
            "success": False,
            "error": "Not authorized to list donations"
        }), 403

    donations = query.order_by(
        Donation.created_at.desc()
    ).all()

    return jsonify({
        "success": True,
        "count": len(donations),
        "data": [
            donation.to_dict()
            for donation in donations
        ]
    })


@donations_bp.route(
    "/my",
    methods=["GET"]
)
@jwt_required()
def my_donations():

    user_id = int(
        get_jwt_identity()
    )

    donations = Donation.query.filter_by(
        donor_id=user_id
    ).order_by(
        Donation.created_at.desc()
    ).all()

    return jsonify({
        "success": True,
        "data": [
            donation.to_dict()
            for donation in donations
        ]
    })


@donations_bp.route(
    "/<int:donation_id>",
    methods=["GET"]
)
@jwt_required()
def get_donation(donation_id):

    donation = Donation.query.get(
        donation_id
    )

    if not donation:

        return jsonify({
            "success": False,
            "error":
                "Donation not found"
        }), 404

    user_id = int(get_jwt_identity())
    role = get_jwt().get("role")
    can_access = (
        role == "admin"
        or (role == "donor" and donation.donor_id == user_id)
        or (
            role == "ngo"
            and (
                donation.status in ("AVAILABLE", "MATCHED")
                or donation.claimed_by == user_id
            )
        )
        or (
            role == "volunteer"
            and Delivery.query.filter_by(
                donation_id=donation.id,
                volunteer_id=user_id,
            ).first() is not None
        )
    )
    if not can_access:
        return jsonify({
            "success": False,
            "error": "Not authorized to view this donation"
        }), 403

    return jsonify({
        "success": True,
        "data":
            donation.to_dict()
    })


@donations_bp.route(
    "/<int:donation_id>/qr",
    methods=["GET"]
)
@role_required("donor")
def donation_qr(donation_id):
    donation = Donation.query.get(donation_id)

    if not donation:
        return jsonify({
            "success": False,
            "error": "Donation not found"
        }), 404

    if donation.donor_id != int(get_jwt_identity()):
        return jsonify({
            "success": False,
            "error": "Not authorized to generate this pickup QR"
        }), 403

    delivery = Delivery.query.filter_by(
        donation_id=donation.id,
        pickup_method="VOLUNTEER",
        status="ASSIGNED",
    ).first()
    if not delivery or delivery.volunteer_id is None:
        return jsonify({
            "success": False,
            "error": "A volunteer must be assigned before generating a pickup QR"
        }), 409

    now = datetime.now(timezone.utc).replace(microsecond=0)
    expires_at = delivery.pickup_qr_expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    token = None
    if (
        delivery.pickup_qr_token_hash
        and delivery.pickup_qr_used_at is None
        and expires_at is not None
        and expires_at > now
    ):
        existing_token, existing_hash = create_pickup_token(
            delivery.id,
            donation.id,
            expires_at,
            current_app.config["SECRET_KEY"],
        )
        if hmac.compare_digest(
            existing_hash,
            delivery.pickup_qr_token_hash,
        ):
            token = existing_token

    if token is None:
        expires_at = now + timedelta(minutes=10)
        token, token_hash = create_pickup_token(
            delivery.id,
            donation.id,
            expires_at,
            current_app.config["SECRET_KEY"],
        )
        delivery.pickup_qr_token_hash = token_hash
        delivery.pickup_qr_expires_at = expires_at
        delivery.pickup_qr_used_at = None

    try:
        import base64
        import io

        import qrcode

        payload = (
            f"foodredistribute://handover/"
            f"{delivery.id}/{donation.id}/{token}"
        )
        qr_image = qrcode.make(payload)
        buffer = io.BytesIO()
        qr_image.save(buffer, format="PNG")
        image_b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")

        db.session.commit()
        response = jsonify({
            "success": True,
            "data": {
                "donation_id": donation.id,
                "delivery_id": delivery.id,
                "qr_code": image_b64,
                "payload": payload,
                "expires_at": expires_at.isoformat(),
            }
        })
        response.headers["Cache-Control"] = "no-store"
        return response
    except (ImportError, OSError, ValueError, SQLAlchemyError):
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "QR generation failed"
        }), 500


@donations_bp.route(
    "/<int:donation_id>",
    methods=["PUT"]
)
@jwt_required()
def update_donation(donation_id):

    user_id = int(
        get_jwt_identity()
    )

    donation = Donation.query.get(
        donation_id
    )

    if not donation:

        return jsonify({
            "success": False,
            "error":
                "Donation not found"
        }), 404

    if donation.donor_id != user_id:

        return jsonify({
            "success": False,
            "error":
                "You can only modify your donations"
        }), 403

    if donation.status != "AVAILABLE":

        return jsonify({
            "success": False,
            "error":
                "Donation cannot be modified now"
        }), 400

    data = request.get_json()

    fields = [
        "food_name",
        "food_type",
        "quantity",
        "unit",
        "servings",
        "description",
        "pickup_location"
    ]

    pickup_location_changed = (
        "pickup_location" in data
        and data["pickup_location"] != donation.pickup_location
    )
    coordinates_submitted = "latitude" in data or "longitude" in data
    if pickup_location_changed and not coordinates_submitted:
        return jsonify({
            "success": False,
            "error": (
                "Search for and confirm the new pickup location to "
                "calculate its coordinates."
            )
        }), 400

    for field in fields:

        if field in data:

            setattr(
                donation,
                field,
                data[field]
            )

    if coordinates_submitted:
        latitude, longitude, coordinate_error = parse_coordinate_pair(
            data.get("latitude"),
            data.get("longitude"),
        )
        if coordinate_error or latitude is None or longitude is None:
            return jsonify({
                "success": False,
                "error": (
                    "Search for and confirm a valid pickup location to "
                    "calculate its coordinates."
                )
            }), 400
        donation.latitude = latitude
        donation.longitude = longitude

    if "expiry_time" in data:

        try:

            donation.expiry_time = (
                datetime.fromisoformat(
                    data["expiry_time"]
                )
            )

        except ValueError:

            return jsonify({
                "success": False,
                "error":
                    "Invalid expiry_time"
            }), 400

    db.session.commit()

    expiry_time = donation.expiry_time
    if expiry_time.tzinfo is None:
        expiry_time = expiry_time.replace(tzinfo=timezone.utc)
    expiry_hours = max(
        0.01,
        round(
            (expiry_time - datetime.now(timezone.utc)).total_seconds() / 3600,
            2,
        ),
    )
    donation.expiry_hours = expiry_hours
    donation.donation_age_hours = donation.donation_age_hours or 0
    prediction = predict_food_priority(
        expiry_hours=donation.expiry_hours,
        quantity=donation.quantity,
        food_type=donation.food_type or "packaged",
        donation_age_hours=donation.donation_age_hours,
        storage_condition=donation.storage_condition or "room_temperature",
        food_category=donation.food_category or "unknown",
    )

    freshness = calculate_freshness_priority(
        donation.expiry_time,
        donation.food_type
    )
    donation.priority = prediction["priority"] if prediction["success"] else freshness["priority"]
    donation.priority_confidence = prediction["confidence"] if prediction["success"] else 0.0
    donation.freshness_score = freshness["freshness_score"]
    donation.freshness_reason = freshness["reason"]

    db.session.commit()

    return jsonify({
        "success": True,
        "message":
            "Donation updated",
        "data":
            donation.to_dict()
    })


@donations_bp.route(
    "/<int:donation_id>/cancel",
    methods=["POST"]
)
@jwt_required()
def cancel_donation(donation_id):

    user_id = int(
        get_jwt_identity()
    )

    donation = Donation.query.get(
        donation_id
    )

    if not donation:

        return jsonify({
            "success": False,
            "error":
                "Donation not found"
        }), 404

    if donation.donor_id != user_id:

        return jsonify({
            "success": False,
            "error":
                "Not authorized"
        }), 403

    donation.status = "CANCELLED"

    db.session.commit()

    return jsonify({
        "success": True,
        "message":
            "Donation cancelled"
    })


@donations_bp.route(
    "/<int:donation_id>",
    methods=["DELETE"]
)
@jwt_required()
def delete_donation(donation_id):

    user_id = int(
        get_jwt_identity()
    )

    donation = Donation.query.get(
        donation_id
    )

    if not donation:

        return jsonify({
            "success": False,
            "error":
                "Donation not found"
        }), 404

    if donation.donor_id != user_id:

        return jsonify({
            "success": False,
            "error":
                "Not authorized"
        }), 403

    donation.status = "CANCELLED"

    db.session.commit()

    return jsonify({
        "success": True,
        "message":
            "Donation cancelled"
    })
