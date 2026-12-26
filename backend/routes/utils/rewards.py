from sqlalchemy import func, update

from extensions import db
from models import Donation, User


def award_donor_reward_points(donation: Donation) -> int | None:
    if donation.status == "COMPLETED" or (donation.reward_points or 0) > 0:
        return None

    donor = User.query.get(donation.donor_id)
    if donor is None:
        return None

    points = max(0, donation.servings or 0)
    result = db.session.execute(
        update(Donation)
        .where(
            Donation.id == donation.id,
            Donation.status != "COMPLETED",
            func.coalesce(Donation.reward_points, 0) == 0,
        )
        .values(reward_points=points)
    )
    if result.rowcount != 1:
        db.session.refresh(donation)
        return None

    if points:
        db.session.execute(
            update(User)
            .where(User.id == donor.id)
            .values(
                reward_points=func.coalesce(User.reward_points, 0) + points
            )
        )

    return points
