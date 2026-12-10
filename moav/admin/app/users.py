"""The users on state, read as MoaV writes them (state/users/<id>/credentials.env),
and the three changes the owner can make to them.

A change is a run of the one reconcile (bin/reconcile.sh) with an action: the
reconcile edits state and renders in the same run, so there is no second way to
write a config. Revoked users are moved to state/revoked/ and are not read here.
"""

import re
import threading
from dataclasses import dataclass

import boot
from settings import PROTOCOLS, STATE, enabled

USER_ID = re.compile(r"^[A-Za-z0-9._@-]{1,64}$")  # what may already be on state
NEW_NAME = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")  # what the owner may create
MAX_BATCH = 20

# One change at a time: each is a read of state, an edit and a render.
change_lock = threading.Lock()


class UserError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


DONATED_PREFIX = "mahsa-"
DONATED_PROTOCOLS = ("reality", "xhttp")  # the only protocols a donated user can have


@dataclass(frozen=True)
class User:
    id: str
    created_at: str
    donated: tuple[str, ...] = ()  # protocol keys, empty for the owner's own users

    @property
    def is_donated(self) -> bool:
        return bool(self.donated)


def _field(text: str, name: str) -> str:
    match = re.search(rf"^{name}=(.*)$", text, re.M)
    return match.group(1).strip() if match else ""


def _donated(user_dir) -> tuple[str, ...]:
    """The protocols a donated user was made for, from its marker (state/users/<id>/donated)."""
    try:
        text = (user_dir / "donated").read_text()
    except OSError:
        return ()
    chosen = _field(text, "DONATED_PROTOCOLS").split(",")
    return tuple(p for p in DONATED_PROTOCOLS if p in chosen)


def list_users() -> list[User]:
    """Only what a list may show: the id, the date, whether it is donated. Never a credential.

    The owner's own users come first, then the donated ones, each in name order."""
    users = []
    base = STATE / "users"
    if base.is_dir():
        for path in sorted(base.glob("*/credentials.env")):
            user_id = path.parent.name
            if USER_ID.match(user_id):
                users.append(User(user_id, _field(path.read_text(), "CREATED_AT"), _donated(path.parent)))
    return sorted(users, key=lambda u: u.is_donated)  # stable: name order inside each group


def get_user(user_id: str) -> User | None:
    if not USER_ID.match(user_id):
        return None
    return next((u for u in list_users() if u.id == user_id), None)


def protocols_for_users(user: User | None = None) -> list[dict]:
    """The protocols the owner has switched on. Every one of the owner's users gets
    every one of them; a donated user only the ones it was donated for."""
    return [{"key": p["key"], "name": p["name"]} for p in PROTOCOLS if enabled(p["env"])
            and not (p["key"] == "wstunnel" and not enabled("ENABLE_AMNEZIAWG"))
            and (user is None or not user.is_donated or p["key"] in user.donated)]


def plan_names(name: str, count: int) -> list[str]:
    """The names a create request means. One user is `name` as typed; a batch is
    `name-N`, numbered on from the highest N already in use under that prefix."""
    if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= MAX_BATCH:
        raise UserError(400, f"the number of users is 1 to {MAX_BATCH}")
    if not isinstance(name, str) or not NEW_NAME.match(name):
        raise UserError(400, "a name is 1 to 32 letters, digits, - or _")
    have = {u.id.lower() for u in list_users()}
    if count == 1:
        if name.lower() in have:
            raise UserError(409, "there is already a user with that name")
        return [name]
    taken = [int(m.group(1)) for u in have if (m := re.fullmatch(re.escape(name.lower()) + r"-(\d{1,6})", u))]
    first = max(taken, default=0) + 1
    names = [f"{name}-{n}" for n in range(first, first + count)]
    if any(not NEW_NAME.match(n) for n in names):
        raise UserError(400, "the prefix is too long for a batch: the numbers are added to it")
    return names


def plan_donated_names(count: int) -> list[str]:
    """`mahsa-01`, `mahsa-02`...: the next free numbers, past every one already used by a
    user or a revoked user, so that a name is never made twice."""
    used = [0]
    for base in (STATE / "users", STATE / "revoked"):
        if base.is_dir():
            for path in base.iterdir():
                if (m := re.match(rf"^{re.escape(DONATED_PREFIX)}(\d{{2,4}})(?:-|$)", path.name)):
                    used.append(int(m.group(1)))
    first = max(used) + 1
    if first + count - 1 > 9999:
        raise UserError(409, "too many donated users have been made")
    return [f"{DONATED_PREFIX}{n:02d}" for n in range(first, first + count)]


def _reconcile(*action: str) -> None:
    error = boot.run_reconcile(*action)
    if error:
        raise UserError(500, error)


def create(name: str, count: int = 1) -> list[str]:
    with change_lock:
        names = plan_names(name, count)
        _reconcile("create", *names)
        return names


def create_donated(protocols: list[str], count: int) -> list[str]:
    """Make `count` users donated for `protocols`, in one reconcile. Returns their names."""
    wanted = [p for p in DONATED_PROTOCOLS if p in protocols]
    if not wanted:
        raise UserError(400, "choose Reality, XHTTP or both")
    with change_lock:
        names = plan_donated_names(count)
        _reconcile("create-donated", ",".join(wanted), *names)
        return names


def revoke(user_id: str) -> None:
    revoke_many([user_id])


def revoke_many(user_ids: list[str]) -> None:
    """Revoke users in one reconcile. Every one is checked first, so a name that is not
    there changes nothing."""
    with change_lock:
        for user_id in user_ids:
            if get_user(user_id) is None or not NEW_NAME.match(user_id):
                raise UserError(404, "no such user")
        _reconcile("revoke", *user_ids)


def regenerate(user_id: str) -> None:
    with change_lock:
        if get_user(user_id) is None or not NEW_NAME.match(user_id):
            raise UserError(404, "no such user")
        _reconcile("regenerate", user_id)
