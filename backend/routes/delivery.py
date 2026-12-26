from datetime import datetime, timezone, timedelta

from flask import Blueprint, request, jsonify

from flask_jwt_extended import (
    get_jwt_identity,
    get_jwt
)
from sqlalchemy import update

from extensions import db

from models import (
    Delivery,
    Donation,
    Claim,
    NGOProfile
)

from routes.utils.decorators import role_required
from routes.utils.route_optimizer import (
    RouteOptimizationError,
    optimize_multi_stop_route,
    optimize_route,
)
from routes.utils.coordinates import parse_coordinate_pair
from routes.utils.rewards import award_donor_reward_points
from routes.notifications import (
    queue_notification,
    queue_role_notification,
)


delivery_bp = Blueprint(
    "delivery",
    __name__
)


# ==========================================
# CREATE DELIVERY
# ==========================================

@delivery_bp.route(
    "",
    methods=["POST"]
)
@role_required("ngo")
def create_delivery():

    ngo_id = int(
        get_jwt_identity()
    )

    data = request.get_json(silent=True) or {}
    donation_id = data.get("donation_id")
    pickup_method = str(
        data.get("pickup_method", "VOLUNTEER")
    ).strip().upper()
    if pickup_method not in {"SELF_PICKUP", "VOLUNTEER"}:
        return jsonify({
            "success": False,
            "error": "pickup_method must be SELF_PICKUP or VOLUNTEER"
        }), 400

    donation = Donation.query.get(
        donation_id
    )

    if not donation:

        return jsonify({
            "success": False,
            "error":
                "Donation not found"
        }), 404

    if donation.status != "ACCEPTED" or donation.claimed_by != ngo_id:
        return jsonify({
            "success": False,
            "error": "This NGO must claim the donation before scheduling pickup"
        }), 403

    claim = Claim.query.filter_by(
        donation_id=donation_id,
        ngo_id=ngo_id,
        status="ACCEPTED"
    ).first()
    if not claim:
        return jsonify({
            "success": False,
            "error": "NGO has not claimed this donation"
        }), 403

    existing_delivery = Delivery.query.filter_by(
        donation_id=donation_id
    ).first()
    if existing_delivery:
        return jsonify({
            "success": False,
            "error": "A delivery already exists for this donation"
        }), 409

    expiry_time = donation.expiry_time
    if expiry_time.tzinfo is None:
        expiry_time = expiry_time.replace(tzinfo=timezone.utc)
    if expiry_time <= datetime.now(timezone.utc):
        donation.status = "EXPIRED"
        db.session.commit()
        return jsonify({
            "success": False,
            "error": "Donation has expired"
        }), 400

    ngo_profile = NGOProfile.query.filter_by(
        user_id=ngo_id
    ).first()
    if pickup_method == "VOLUNTEER" and not ngo_profile:
        return jsonify({
            "success": False,
            "error": "Add an NGO delivery address before requesting a volunteer"
        }), 404

    route = optimize_route(
        donation.latitude,
        donation.longitude,
        ngo_profile.latitude if ngo_profile else None,
        ngo_profile.longitude if ngo_profile else None
    )

    estimated_delivery_time = None

    if route[
        "estimated_travel_time_minutes"
    ] is not None:

        estimated_delivery_time = (
            datetime.now(timezone.utc)
            + timedelta(
                minutes=route[
                    "estimated_travel_time_minutes"
                ]
            )
        )

    delivery = Delivery(
        donation_id=donation_id,
        ngo_id=ngo_id,
        pickup_method=pickup_method,
        pickup_location=donation.pickup_location,
        delivery_location=ngo_profile.address if ngo_profile else None,
        estimated_delivery_time=estimated_delivery_time,
        status="PENDING"
    )

    scheduling_result = db.session.execute(
        update(Donation)
        .where(
            Donation.id == donation_id,
            Donation.status == "ACCEPTED",
            Donation.claimed_by == ngo_id,
        )
        .values(status="PICKUP_SCHEDULED")
    )
    if scheduling_result.rowcount != 1:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "Donation pickup is already scheduled"
        }), 409

    db.session.add(delivery)
    queue_notification(
        donation.donor_id,
        (
            f"Pickup has been scheduled for your donation "
            f"'{donation.food_name}'."
        ),
        "PICKUP_SCHEDULED",
    )
    if pickup_method == "VOLUNTEER":
        queue_role_notification(
            "volunteer",
            f"A new pickup is available for '{donation.food_name}'.",
            "DELIVERY_AVAILABLE",
        )
    db.session.commit()

    return jsonify({
        "success": True,
        "message":
            "Delivery created",
        "route": route,
        "data":
            delivery.to_dict()
    }), 201


# ==========================================
# GET DELIVERY
# ==========================================

@delivery_bp.route(
    "/<int:delivery_id>",
    methods=["GET"]
)
@role_required(
    "ngo",
    "volunteer",
    "admin"
)
def get_delivery(delivery_id):

    delivery = Delivery.query.get(
        delivery_id
    )

    if not delivery:

        return jsonify({
            "success": False,
            "error":
                "Delivery not found"
        }), 404

    user_id = int(get_jwt_identity())
    role = get_jwt().get("role")
    if role == "ngo" and delivery.ngo_id != user_id:
        return jsonify({
            "success": False,
            "error": "You are not authorized to view this delivery"
        }), 403
    if role == "volunteer" and delivery.volunteer_id != user_id:
        return jsonify({
            "success": False,
            "error": "You are not authorized to view this delivery"
        }), 403

    # Get donation
    donation = Donation.query.get(
        delivery.donation_id
    )

    if not donation:

        return jsonify({
            "success": False,
            "error":
                "Donation not found"
        }), 404

    # Get NGO profile
    ngo_profile = NGOProfile.query.filter_by(
        user_id=delivery.ngo_id
    ).first()

    route = optimize_route(
        donation.latitude,
        donation.longitude,
        ngo_profile.latitude if ngo_profile else None,
        ngo_profile.longitude if ngo_profile else None
    )

    # Convert delivery to dictionary
    data = delivery.to_dict()

    # Add route information
    data.update({

        "pickup_latitude":
            donation.latitude,

        "pickup_longitude":
            donation.longitude,

        "delivery_latitude":
            ngo_profile.latitude if ngo_profile else None,

        "delivery_longitude":
            ngo_profile.longitude if ngo_profile else None,

        "distance_km":
            route["distance_km"],

        "estimated_travel_time_minutes":
            route[
                "estimated_travel_time_minutes"
            ]
    })

    return jsonify({
        "success": True,
        "data": data
    }), 200


@delivery_bp.route(
    "/<int:delivery_id>/confirm-receipt",
    methods=["POST"]
)
@role_required("ngo")
def confirm_self_pickup_receipt(delivery_id):
    ngo_id = int(get_jwt_identity())
    delivery = Delivery.query.get(delivery_id)

    if not delivery:
        return jsonify({
            "success": False,
            "error": "Delivery not found"
        }), 404
    if delivery.ngo_id != ngo_id:
        return jsonify({
            "success": False,
            "error": "You are not authorized to confirm this pickup"
        }), 403
    if delivery.pickup_method != "SELF_PICKUP":
        return jsonify({
            "success": False,
            "error": "Only self-pickup deliveries can be confirmed here"
        }), 400
    if delivery.status != "PENDING":
        return jsonify({
            "success": False,
            "error": "Self-pickup receipt can only be confirmed once"
        }), 400

    donation = Donation.query.get(delivery.donation_id)
    if not donation:
        return jsonify({
            "success": False,
            "error": "Donation not found"
        }), 404
    if donation.status != "PICKUP_SCHEDULED":
        return jsonify({
            "success": False,
            "error": "Donation is not awaiting pickup confirmation"
        }), 400

    completed_at = datetime.now(timezone.utc)
    receipt_result = db.session.execute(
        update(Delivery)
        .where(
            Delivery.id == delivery_id,
            Delivery.ngo_id == ngo_id,
            Delivery.pickup_method == "SELF_PICKUP",
            Delivery.status == "PENDING",
        )
        .values(
            status="DELIVERED",
            pickup_time=completed_at,
            actual_delivery_time=completed_at,
        )
    )
    if receipt_result.rowcount != 1:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "Self-pickup receipt was already confirmed"
        }), 400

    reward_points_awarded = award_donor_reward_points(donation)
    queue_notification(
        donation.donor_id,
        f"Your donation '{donation.food_name}' was received by the NGO.",
        "DONATION_COMPLETED",
    )
    completion_result = db.session.execute(
        update(Donation)
        .where(
            Donation.id == donation.id,
            Donation.status == "PICKUP_SCHEDULED",
            Donation.claimed_by == ngo_id,
        )
        .values(status="COMPLETED", completed_at=completed_at)
    )
    if completion_result.rowcount != 1:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "Donation is no longer awaiting receipt"
        }), 400
    db.session.execute(
        update(Claim)
        .where(
            Claim.donation_id == donation.id,
            Claim.ngo_id == ngo_id,
            Claim.status == "ACCEPTED",
        )
        .values(status="COMPLETED")
    )

    db.session.commit()
    db.session.refresh(delivery)

    return jsonify({
        "success": True,
        "message": "Self-pickup receipt confirmed",
        "reward_points_awarded": reward_points_awarded or 0,
        "data": delivery.to_dict()
    }), 200


# ==========================================
# GET NGO DELIVERIES
# ==========================================

@delivery_bp.route(
    "/my-deliveries",
    methods=["GET"]
)
@role_required("ngo")
def get_my_deliveries():

    ngo_id = int(
        get_jwt_identity()
    )

    deliveries = Delivery.query.filter_by(
        ngo_id=ngo_id
    ).order_by(
        Delivery.id.desc()
    ).all()

    result = []

    for delivery in deliveries:

        donation = Donation.query.get(
            delivery.donation_id
        )

        ngo_profile = NGOProfile.query.filter_by(
            user_id=delivery.ngo_id
        ).first()

        data = delivery.to_dict()

        if donation:

            route = optimize_route(
                donation.latitude,
                donation.longitude,
                ngo_profile.latitude if ngo_profile else None,
                ngo_profile.longitude if ngo_profile else None
            )

            data.update({

                "pickup_latitude":
                    donation.latitude,

                "pickup_longitude":
                    donation.longitude,

                "delivery_latitude":
                    ngo_profile.latitude if ngo_profile else None,

                "delivery_longitude":
                    ngo_profile.longitude if ngo_profile else None,

                "distance_km":
                    route["distance_km"],

                "estimated_travel_time_minutes":
                    route[
                        "estimated_travel_time_minutes"
                    ]
            })

        result.append(data)

    return jsonify({
        "success": True,
        "data": result
    }), 200


@delivery_bp.route(
    "/optimize-route",
    methods=["POST"]
)
@role_required("ngo", "volunteer")
def optimize_delivery_route():
    data = request.get_json(silent=True)
    delivery_ids = data.get("delivery_ids") if isinstance(data, dict) else None
    pickup_method = str(
        data.get("pickup_method", "VOLUNTEER")
        if isinstance(data, dict)
        else "VOLUNTEER"
    ).strip().upper()
    if pickup_method not in {"VOLUNTEER", "SELF_PICKUP"}:
        return jsonify({
            "success": False,
            "error": "pickup_method must be VOLUNTEER or SELF_PICKUP.",
        }), 400

    if not isinstance(delivery_ids, list) or not 1 <= len(delivery_ids) <= 10:
        return jsonify({
            "success": False,
            "error": "Select between 1 and 10 delivery stops.",
        }), 400

    parsed_ids = []
    for delivery_id in delivery_ids:
        if isinstance(delivery_id, bool):
            return jsonify({
                "success": False,
                "error": "Delivery IDs must be positive integers.",
            }), 400
        try:
            parsed_id = int(delivery_id)
        except (TypeError, ValueError):
            return jsonify({
                "success": False,
                "error": "Delivery IDs must be positive integers.",
            }), 400
        if parsed_id < 1 or str(parsed_id) != str(delivery_id):
            return jsonify({
                "success": False,
                "error": "Delivery IDs must be positive integers.",
            }), 400
        parsed_ids.append(parsed_id)

    if len(set(parsed_ids)) != len(parsed_ids):
        return jsonify({
            "success": False,
            "error": "Select each delivery only once.",
        }), 400

    deliveries = Delivery.query.filter(
        Delivery.id.in_(parsed_ids)
    ).all()
    if len(deliveries) != len(parsed_ids):
        return jsonify({
            "success": False,
            "error": "One or more selected deliveries do not exist.",
        }), 404

    requester_id = int(get_jwt_identity())
    requester_role = get_jwt().get("role")
    delivery_by_id = {
        delivery.id: delivery
        for delivery in deliveries
    }
    ordered_deliveries = [
        delivery_by_id[delivery_id]
        for delivery_id in parsed_ids
    ]

    if requester_role == "ngo":
        if any(delivery.ngo_id != requester_id for delivery in deliveries):
            return jsonify({
                "success": False,
                "error": "You are not authorized to route these deliveries.",
            }), 403
        if pickup_method == "VOLUNTEER":
            volunteer_ids = {
                delivery.volunteer_id
                for delivery in deliveries
            }
            if None in volunteer_ids or len(volunteer_ids) != 1:
                return jsonify({
                    "success": False,
                    "error": (
                        "Selected deliveries must be assigned to the same volunteer "
                        "before they can be planned as one route."
                    ),
                }), 400
    else:
        if pickup_method != "VOLUNTEER":
            return jsonify({
                "success": False,
                "error": "Only NGOs can plan self-pickup routes.",
            }), 403
        if any(delivery.volunteer_id != requester_id for delivery in deliveries):
            return jsonify({
                "success": False,
                "error": "You are not assigned to every selected delivery.",
            }), 403

    ngo_ids = {delivery.ngo_id for delivery in deliveries}
    if len(ngo_ids) != 1:
        return jsonify({
            "success": False,
            "error": "Selected deliveries must have the same NGO destination.",
        }), 400

    active_statuses = (
        {"PENDING"}
        if pickup_method == "SELF_PICKUP"
        else {"PENDING", "ASSIGNED", "PICKED_UP", "IN_TRANSIT"}
    )
    if any(
        delivery.pickup_method != pickup_method
        or delivery.status not in active_statuses
        for delivery in deliveries
    ):
        return jsonify({
            "success": False,
            "error": (
                "Only scheduled self-pickup deliveries can be routed."
                if pickup_method == "SELF_PICKUP"
                else "Only active volunteer deliveries can be routed."
            ),
        }), 400

    ngo_id = next(iter(ngo_ids))
    ngo_profile = NGOProfile.query.filter_by(user_id=ngo_id).first()
    if not ngo_profile:
        return jsonify({
            "success": False,
            "error": "The NGO destination profile is unavailable.",
        }), 400

    destination_latitude, destination_longitude, destination_error = parse_coordinate_pair(
        ngo_profile.latitude,
        ngo_profile.longitude,
    )
    if (
        destination_error
        or destination_latitude is None
        or destination_longitude is None
    ):
        return jsonify({
            "success": False,
            "error": "The NGO must save valid destination coordinates first.",
        }), 400

    pickup_stops = []
    for delivery in ordered_deliveries:
        donation = Donation.query.get(delivery.donation_id)
        if not donation:
            return jsonify({
                "success": False,
                "error": (
                    f"Donation for delivery {delivery.id} is no longer available."
                ),
            }), 404

        pickup_latitude, pickup_longitude, pickup_error = parse_coordinate_pair(
            donation.latitude,
            donation.longitude,
        )
        if (
            pickup_error
            or pickup_latitude is None
            or pickup_longitude is None
        ):
            return jsonify({
                "success": False,
                "error": (
                    f"Donation {donation.id} needs valid pickup coordinates "
                    "before route planning."
                ),
            }), 400

        pickup_stops.append({
            "delivery_id": delivery.id,
            "donation_id": donation.id,
            "food_name": donation.food_name,
            "pickup_location": delivery.pickup_location or donation.pickup_location,
            "latitude": pickup_latitude,
            "longitude": pickup_longitude,
            "status": delivery.status,
        })

    destination = {
        "ngo_id": ngo_id,
        "organization_name": ngo_profile.organization_name,
        "location": ngo_profile.address,
        "latitude": ngo_profile.latitude,
        "longitude": ngo_profile.longitude,
    }

    try:
        route = optimize_multi_stop_route(
            pickup_stops,
            destination,
            start_and_end_at_destination=pickup_method == "SELF_PICKUP",
        )
    except RouteOptimizationError as error:
        return jsonify({
            "success": False,
            "error": str(error),
        }), 502

    return jsonify({
        "success": True,
        "data": route,
    }), 200


# ==========================================
# COMPLETE DELIVERY
# ==========================================

@delivery_bp.route(
    "/<int:delivery_id>/complete",
    methods=["PUT"]
)
@role_required(
    "ngo",
    "volunteer",
    "admin"
)
def complete_delivery(delivery_id):

    delivery = Delivery.query.get(
        delivery_id
    )

    if not delivery:

        return jsonify({
            "success": False,
            "error":
                "Delivery not found"
        }), 404

    current_user_id = int(
        get_jwt_identity()
    )

    current_role = get_jwt().get(
        "role"
    )

    # Check ownership for NGO
    if current_role == "ngo":

        if delivery.ngo_id != current_user_id:

            return jsonify({
                "success": False,
                "error":
                    "You are not authorized to complete this delivery"
            }), 403
        return jsonify({
            "success": False,
            "error": "An NGO must use the self-pickup receipt confirmation"
        }), 400

    # Check ownership for volunteer
    elif current_role == "volunteer":

        if delivery.volunteer_id != current_user_id:

            return jsonify({
                "success": False,
                "error":
                    "You are not authorized to complete this delivery"
            }), 403
        if delivery.pickup_method != "VOLUNTEER":
            return jsonify({
                    "success": False,
                    "error": "This delivery is not assigned to a volunteer"
            }), 400

    # Prevent completing the same delivery twice
    if delivery.status == "DELIVERED":

        return jsonify({
            "success": False,
            "error":
                "Delivery already completed"
        }), 400

    # Get donation
    donation = Donation.query.get(
        delivery.donation_id
    )

    if not donation:

        return jsonify({
            "success": False,
            "error":
                "Donation not found"
        }), 404

    # ==========================================
    # PREVENT DUPLICATE DONATION REWARD
    # ==========================================

    if donation.status == "COMPLETED":

        return jsonify({
            "success": False,
            "error":
                "Donation already completed and reward already awarded"
        }), 400

    if delivery.status != "IN_TRANSIT":
        return jsonify({
                "success": False,
                "error": "Delivery must be in transit before completion"
        }), 400

    reward_points_awarded = award_donor_reward_points(donation)
    if reward_points_awarded is None:
        db.session.refresh(donation)
        if donation.status == "COMPLETED":
            return jsonify({
                "success": False,
                "error": "Donation already completed and reward already awarded"
            }), 400
        reward_points_awarded = 0

    completed_at = datetime.now(timezone.utc)
    delivery.status = "DELIVERED"
    delivery.actual_delivery_time = completed_at
    donation_completion = db.session.execute(
        update(Donation)
        .where(
            Donation.id == donation.id,
            Donation.status == "IN_TRANSIT",
        )
        .values(status="COMPLETED", completed_at=completed_at)
    )
    if donation_completion.rowcount != 1:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "Donation is no longer in transit"
        }), 400
    db.session.execute(
        update(Claim)
        .where(
            Claim.donation_id == donation.id,
            Claim.ngo_id == delivery.ngo_id,
            Claim.status == "ACCEPTED",
        )
        .values(status="COMPLETED")
    )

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
    db.session.commit()
    db.session.refresh(delivery)

    return jsonify({
        "success": True,
        "message":
            "Delivery completed successfully",
        "reward_points_awarded":
            reward_points_awarded,
        "data":
            delivery.to_dict()
    }), 200