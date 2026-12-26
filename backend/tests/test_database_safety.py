import pytest

from app import create_app
from models import User


@pytest.mark.parametrize(
    "config_overrides",
    [
        {
            "SQLALCHEMY_DATABASE_URI": "sqlite:///blocked-test.sqlite",
            "INITIALIZE_DATABASE": False,
        },
        {
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "SQLALCHEMY_BINDS": {
                "blocked": "sqlite:///blocked-bind.sqlite",
            },
            "INITIALIZE_DATABASE": False,
        },
    ],
)
def test_file_backed_database_uris_are_rejected_before_sqlalchemy_init(
    config_overrides,
    original_db_init_app_calls,
):
    with pytest.raises(RuntimeError, match="Unsafe test database configuration"):
        create_app(config_overrides)

    assert original_db_init_app_calls == []


def test_initialized_app_serves_frontend_without_seeding_demo_users():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "INITIALIZE_DATABASE": True,
        "SEED_DEMO_USERS": False,
    })

    with app.app_context():
        assert User.query.count() == 0

    client = app.test_client()
    homepage = client.get("/")
    assert homepage.status_code == 200
    assert b"FoodRedistribute" in homepage.data
    assert client.get("/script.js").status_code == 200
    assert client.get("/api/health").get_json()["status"] == "healthy"
