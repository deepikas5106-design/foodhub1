import getpass

from app import create_app
from extensions import db
from models import User


def main():
    app = create_app()
    with app.app_context():
        name = input("Admin name: ").strip()
        email = input("Admin email: ").strip().lower()
        if not name or not email:
            raise SystemExit("Name and email are required.")
        if User.query.filter_by(email=email).first():
            raise SystemExit("That email already has an account.")

        password = getpass.getpass("Admin password (12+ characters): ")
        confirmation = getpass.getpass("Confirm admin password: ")
        if len(password) < 12:
            raise SystemExit("Admin password must be at least 12 characters.")
        if password != confirmation:
            raise SystemExit("Passwords do not match.")

        admin = User(name=name, email=email, role="admin")
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        print(f"Admin account created for {email}.")


if __name__ == "__main__":
    main()
