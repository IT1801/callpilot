from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import Engine
from sqlmodel import Field, Session, SQLModel, select

_hasher = PasswordHasher()
_UNKNOWN_USER_HASH = _hasher.hash("callpilot-unknown-user")

DEV_SUPERVISORS = (
    ("Priya Nair", "priya.nair@novabank.example"),
    ("Meera Iyer", "meera.iyer@novabank.example"),
)


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    email: str = Field(unique=True, index=True)
    password_hash: str


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def password_matches(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


class UserDirectory:
    def __init__(self, engine: Engine):
        self._engine = engine

    def authenticate(self, email: str, password: str) -> User | None:
        with Session(self._engine) as session:
            user = session.exec(select(User).where(User.email == email.strip().lower())).first()
        stored_hash = user.password_hash if user else _UNKNOWN_USER_HASH
        matches = password_matches(stored_hash, password)
        return user if user and matches else None

    def find(self, user_id: int) -> User | None:
        with Session(self._engine) as session:
            return session.get(User, user_id)


def seed_supervisors(engine: Engine, password: str) -> None:
    with Session(engine) as session:
        for name, email in DEV_SUPERVISORS:
            if session.exec(select(User).where(User.email == email)).first() is None:
                session.add(User(name=name, email=email, password_hash=hash_password(password)))
        session.commit()
