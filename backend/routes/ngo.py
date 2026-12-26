from datetime import datetime, timezone

from flask import Blueprint, request, jsonify

from flask_jwt_extended import (
    get_jwt_identity
)
from sqlalchemy import update

from extensions import db

from models import (
    User,
    NGOProfile,
    Donation,
    Claim,
    FoodRequest,
)

from routes.utils.decorators import role_required
from routes.utils.matching import calculate_match_score
from routes.utils.coordinates import parse_coordinate_pair
from routes.notifications import (
    queue_notification,
    queue_role_notification,
)


ngo_bp = Blueprint(
    "ngo",
    __name__
)


@ngo_bp.route(
    "/profile",
    methods=["POST"]
)
@role_required("ngo")
def create_profile():

    user_id = int(
        get_jwt_identity()
    )

    existing = NGOProfile.query.filter_by(
        user_id=user_id
    ).first()

    if existing:

        return jsonify({
            "success": False,
            "error":
                "NGO profile already exists"
        }), 409

    data = request.get_json(silent=True) or {}

    organization_name = (data.get("organization_name") or "").strip()
    if not organization_name:
        return jsonify({
            "success": False,
            "error": "organization_name is required"
        }), 400

    latitude, longitude, coordinate_error = parse_coordinate_pair(
        data.get("latitude"),
        data.get("longitude"),
    )
    if coordinate_error or latitude is None or longitude is None:
        return jsonify({
            "success": False,
            "error": (
                "Search for and select the organization address to "
                "calculate its coordinates."
            )
        }), 400

    try:
        capacity = int(data.get("capacity", 0))
    except (TypeError, ValueError):
        return jsonify({
            "success": False,
            "error": "capacity must be a non-negative whole number"
        }), 400
    if capacity < 0:
        return jsonify({
            "success": False,
            "error": "capacity must be a non-negative whole number"
        }), 400

    profile = NGOProfile(
        user_id=user_id,
        organization_name=organization_name,
        registration_number=data.get(
            "registration_number"
        ),
        address=data.get(
            "address"
        ),
        city=data.get(
            "city"
        ),
        pincode=data.get(
            "pincode"
        ),
        latitude=latitude,
        longitude=longitude,
        food_types_required=data.get(
            "food_types_required"
        ),
        capacity=capacity,
        description=data.get(
            "description"
        )
    )

    db.session.add(profile)
    queue_notification(
        user_id,
        f"NGO profile created for {profile.organization_name}.",
        "NGO_PROFILE_CREATED",
    )
    queue_role_notification(
        "admin",
        f"NGO profile pending verification: {profile.organization_name}",
        "NGO_PROFILE_REVIEW",
    )
    db.session.commit()

    return jsonify({
        "success": True,
        "data":
            profile.to_dict()
    }), 201


@ngo_bp.route(
    "/profile",
    methods=["PUT"]
)
@role_required("ngo")
def update_profile():
    user_id = int(get_jwt_identity())
    profile = NGOProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        return jsonify({
            "success": False,
            "error": "NGO profile not found"
        }), 404

    data = request.get_json(silent=True) or {}
    organization_name = None
    if "organization_name" in data:
        organization_name = (data.get("organization_name") or "").strip()
        if not organization_name:
            return jsonify({
                "success": False,
                "error": "organization_name cannot be empty"
            }), 400

    location_fields = ("address", "city", "pincode")
    location_changed = any(
        field in data and data[field] != getattr(profile, field)
        for field in location_fields
    )
    coordinates_submitted = "latitude" in data or "longitude" in data
    if location_changed and not coordinates_submitted:
        return jsonify({
            "success": False,
            "error": (
                "Search for and select the updated organization address "
                "to calculate its coordinates."
            )
        }), 400

    coordinates = None
    if coordinates_submitted:
        latitude, longitude, coordinate_error = parse_coordinate_pair(
            data.get("latitude"),
            data.get("longitude"),
        )
        if coordinate_error or latitude is None or longitude is None:
            return jsonify({
                "success": False,
                "error": (
                    "Search for and select a valid organization address "
                    "to calculate its coordinates."
                )
            }), 400

        coordinates = latitude, longitude

    capacity = None
    if "capacity" in data:
        try:
            capacity = int(data["capacity"])
        except (TypeError, ValueError):
            return jsonify({
                "success": False,
                "error": "capacity must be a non-negative whole number"
            }), 400
        if capacity < 0:
            return jsonify({
                "success": False,
                "error": "capacity must be a non-negative whole number"
            }), 400

    if organization_name is not None:
        profile.organization_name = organization_name

    if coordinates is not None:
        profile.latitude, profile.longitude = coordinates

    for field in (
        "registration_number",
        "address",
        "city",
        "pincode",
        "food_types_required",
        "description",
    ):
        if field in data:
            setattr(profile, field, data[field])

    if capacity is not None:
        profile.capacity = capacity

    db.session.commit()
    return jsonify({
        "success": True,
        "data": profile.to_dict()
    })


@ngo_bp.route(
    "/profile",
    methods=["GET"]
)
@role_required("ngo")
def get_profile():

    user_id = int(
        get_jwt_identity()
    )

    profile = NGOProfile.query.filter_by(
        user_id=user_id
    ).first()

    if not profile:

        return jsonify({
            "success": False,
            "error":
                "NGO profile not found"
        }), 404

    return jsonify({
        "success": True,
        "data":
            profile.to_dict()
    })


@ngo_bp.route(
    "/available-donations",
    methods=["GET"]
)
@role_required("ngo")
def available_donations():

    donations = Donation.query.filter_by(
        status="AVAILABLE"
    ).all()

    result = []

    priority_order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}

    for donation in donations:

        expiry_time = donation.expiry_time
        if expiry_time.tzinfo is None:
            expiry_time = expiry_time.replace(tzinfo=timezone.utc)

        if expiry_time <= datetime.now(timezone.utc):

            donation.status = "EXPIRED"
            donation.priority = "Low"
            donation.freshness_score = 0
            donation.freshness_reason = "Donation expired."
            donation.priority_confidence = 0.0

            continue

        freshness = donation.freshness_summary()
        current_priority = (donation.priority or "").strip()
        if not current_priority or current_priority.lower() not in {"low", "medium", "high", "critical"}:
            donation.priority = freshness["priority"]
        donation.priority = (donation.priority or "Low").strip().title()
        donation.freshness_score = freshness["freshness_score"]
        donation.freshness_reason = freshness["reason"]
        if not donation.priority_confidence:
            donation.priority_confidence = 0.5

        result.append(
            donation.to_dict()
        )

    result.sort(key=lambda item: priority_order.get((item.get("priority") or "Low").title(), 99))
    db.session.commit()

    return jsonify({
        "success": True,
        "count": len(result),
        "data": result
    })


@ngo_bp.route(
    "/claim/<int:donation_id>",
    methods=["POST"]
)
@role_required("ngo")
def claim_donation(donation_id):

    ngo_id = int(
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

    existing = Claim.query.filter_by(
        donation_id=donation_id,
        ngo_id=ngo_id
    ).first()

    if existing:
        return jsonify({
                "success": False,
                "error": "Donation already claimed"
        }), 409

    if donation.status not in ["AVAILABLE", "MATCHED"]:
        return jsonify({
            "success": False,
            "error": "Donation is no longer available to claim",
        }), 409

    expiry_time = donation.expiry_time
    if expiry_time.tzinfo is None:
        expiry_time = expiry_time.replace(tzinfo=timezone.utc)

    if expiry_time <= datetime.now(timezone.utc):

        donation.status = "EXPIRED"

        db.session.commit()

        return jsonify({
            "success": False,
            "error":
                "Donation has expired"
        }), 400

    claim_result = db.session.execute(
        update(Donation)
        .where(
            Donation.id == donation_id,
            Donation.status.in_(("AVAILABLE", "MATCHED")),
            Donation.claimed_by.is_(None),
        )
        .values(status="ACCEPTED", claimed_by=ngo_id)
    )
    if claim_result.rowcount != 1:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "Donation is no longer available to claim"
        }), 409

    claim = Claim(
        donation_id=donation_id,
        ngo_id=ngo_id,
        status="ACCEPTED"
    )

    db.session.add(claim)

    queue_notification(
        donation.donor_id,
        f"Your donation '{donation.food_name}' has been accepted by an NGO.",
        "DONATION_ACCEPTED",
    )

    db.session.commit()

    return jsonify({
        "success": True,
        "message":
            "Donation claimed successfully"
    })


@ngo_bp.route(
    "/claims",
    methods=["GET"]
)
@role_required("ngo")
def claims():

    ngo_id = int(
        get_jwt_identity()
    )

    claims = Claim.query.filter_by(
        ngo_id=ngo_id
    ).all()

    result = []

    for claim in claims:

        donation = Donation.query.get(
            claim.donation_id
        )

        result.append({
            "claim_id": claim.id,
            "status": claim.status,
            "claimed_at":
                claim.claimed_at.isoformat(),
            "donation":
                donation.to_dict()
                if donation else None
        })

    return jsonify({
        "success": True,
        "data": result
    })


@ngo_bp.route(
    "/food-request",
    methods=["POST"]
)
@role_required("ngo")
def create_food_request():

    ngo_id = int(
        get_jwt_identity()
    )

    data = request.get_json() or {}

    if not data.get("food_type"):
        return jsonify({
            "success": False,
            "error": "food_type is required"
        }), 400

    try:
        quantity_required = float(data.get("quantity_required", 0))
        if quantity_required <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({
            "success": False,
            "error": "quantity_required must be a positive number"
        }), 400

    request_data = FoodRequest(
        ngo_id=ngo_id,
        food_type=data.get("food_type"),
        quantity_required=quantity_required,
        servings_required=data.get("servings_required"),
        urgency=(data.get("urgency") or "NORMAL").upper()
    )

    db.session.add(request_data)
    db.session.commit()

    return jsonify({
        "success": True,
        "data": request_data.to_dict()
    }), 201


@ngo_bp.route(
    "/food-requests",
    methods=["GET"]
)
@role_required("ngo")
def food_requests():

    ngo_id = int(
        get_jwt_identity()
    )

    requests = FoodRequest.query.filter_by(
        ngo_id=ngo_id
    ).all()

    return jsonify({
        "success": True,
        "data": [
            item.to_dict()
            for item in requests
        ]
    })

@ngo_bp.route(
    "/smart-matches/<int:donation_id>",
    methods=["GET"]
)
@role_required("ngo")
def smart_matches(donation_id):

    donation = Donation.query.get(donation_id)

    if not donation:
        return jsonify({
            "success": False,
            "error": "Donation not found"
        }), 404

    ngos = NGOProfile.query.all()

    matches = []

    for ngo in ngos:

        result = calculate_match_score(
            donation,
            ngo
        )

        matches.append({
            "ngo_id": ngo.user_id,
            "organization_name":
                ngo.organization_name,
            "city":
                ngo.city,
            "distance_km":
                result["distance_km"],
            "match_score":
                result["score"],
            "reasons":
                result["reasons"]
        })

    matches.sort(
        key=lambda item: item["match_score"],
        reverse=True
    )

    return jsonify({
        "success": True,
        "donation_id": donation_id,
        "matches": matches
    })
