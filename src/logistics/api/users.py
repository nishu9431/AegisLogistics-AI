"""Create a user from the terminal. This is how the first admin is made.

Run: uv run python -m logistics.api.users someone@example.com admin
The password is asked for privately and never shown or stored in readable form.
"""
import sys
from getpass import getpass

from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from pydantic import ValidationError

from logistics.api.auth import NewUser, create
from logistics.db import connect


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    password = getpass("Password (at least 10 characters): ")
    if password != getpass("Repeat it: "):
        sys.exit("The passwords are different.")
    try:
        new = NewUser(email=sys.argv[1], role=sys.argv[2], password=password)
        with connect() as conn:
            conn.row_factory = dict_row
            user = create(conn, new.email, new.password, new.role)
    except ValidationError as e:
        sys.exit("\n".join(f"{x['loc'][0]}: {x['msg']}" for x in e.errors(include_input=False)))
    except UniqueViolation:
        sys.exit("This email already has an account.")
    print(f"Created {user['role']} {user['email']}")


if __name__ == "__main__":
    main()
