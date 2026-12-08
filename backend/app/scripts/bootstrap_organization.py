"""Create the first organization and admin account in an initialized database.

Run once after ``alembic upgrade head`` from the ``backend`` directory:

    python -m app.scripts.bootstrap_organization \
      --organization-name "HireFlow" \
      --public-slug "hireflow-careers" \
      --admin-name "HireFlow Admin" \
      --admin-email "admin@example.com"

The password is requested interactively and is never printed.
"""

import argparse
import getpass
import re

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Organization, User, UserRole, UserStatus


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--organization-name", required=True)
    parser.add_argument("--public-slug", required=True)
    parser.add_argument("--admin-name", required=True)
    parser.add_argument("--admin-email", required=True)
    args = parser.parse_args()

    args.organization_name = args.organization_name.strip()
    args.public_slug = args.public_slug.strip().lower()
    args.admin_name = args.admin_name.strip()
    args.admin_email = args.admin_email.strip()

    if len(args.organization_name) < 2:
        parser.error("--organization-name must contain at least two characters")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args.public_slug):
        parser.error("--public-slug must contain lowercase letters, numbers, and single hyphens")
    if len(args.public_slug) > 80:
        parser.error("--public-slug must be at most 80 characters")
    if len(args.admin_name) < 2 or len(args.admin_name) > 255:
        parser.error("--admin-name must contain 2–255 characters")
    try:
        args.admin_email = str(TypeAdapter(EmailStr).validate_python(args.admin_email)).casefold()
    except ValidationError:
        parser.error("--admin-email must be a valid email address")
    if len(args.admin_email) > 255:
        parser.error("--admin-email must be at most 255 characters")
    return args


def main() -> None:
    args = parse_args()
    password = getpass.getpass("New admin password (8–128 characters): ")
    confirmation = getpass.getpass("Confirm admin password: ")
    if not 8 <= len(password) <= 128:
        raise SystemExit("Password must be between 8 and 128 characters.")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")

    with SessionLocal() as db:
        if db.scalar(select(Organization.id).where(Organization.public_slug == args.public_slug)):
            raise SystemExit(f"An organization with public slug {args.public_slug!r} already exists.")
        if db.scalar(select(User.id).where(User.email == args.admin_email)):
            raise SystemExit(f"An account with email {args.admin_email!r} already exists.")

        organization = Organization(name=args.organization_name, public_slug=args.public_slug)
        db.add(organization)
        db.flush()
        admin = User(
            organization_id=organization.id,
            email=args.admin_email,
            full_name=args.admin_name,
            password_hash=hash_password(password),
            role=UserRole.ADMIN,
            status=UserStatus.ACTIVE,
        )
        db.add(admin)
        db.commit()

    print(f"Created organization {args.organization_name!r} with public slug {args.public_slug!r}.")
    print(f"Created organization admin {args.admin_email!r}.")


if __name__ == "__main__":
    main()
