"""The users on state, read as MoaV writes them (state/users/<id>/credentials.env)."""

import re
from dataclasses import dataclass

from settings import STATE

USER_ID = re.compile(r"^[A-Za-z0-9._@-]{1,64}$")


@dataclass(frozen=True)
class User:
    id: str
    created_at: str


def _field(text: str, name: str) -> str:
    match = re.search(rf"^{name}=(.*)$", text, re.M)
    return match.group(1).strip() if match else ""


def list_users() -> list[User]:
    """Only what a list may show: the id and the date. Never a credential."""
    users = []
    base = STATE / "users"
    if base.is_dir():
        for path in sorted(base.glob("*/credentials.env")):
            user_id = path.parent.name
            if USER_ID.match(user_id):
                users.append(User(user_id, _field(path.read_text(), "CREATED_AT")))
    return users


def get_user(user_id: str) -> User | None:
    if not USER_ID.match(user_id):
        return None
    return next((u for u in list_users() if u.id == user_id), None)
