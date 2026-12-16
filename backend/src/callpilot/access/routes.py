from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from callpilot.access.sessions import SessionStore
from callpilot.access.users import User, UserDirectory

SESSION_COOKIE = "callpilot_session"
SIGN_IN_FAILED_MESSAGE = "Incorrect email or password."


class SignInRequest(BaseModel):
    email: str = Field(min_length=1)
    password: str = Field(min_length=1)


class UserOut(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)
    id: int
    name: str
    email: str


class Authenticator:
    def __init__(self, directory: UserDirectory, sessions: SessionStore):
        self._directory = directory
        self._sessions = sessions

    def __call__(self, request: Request) -> User:
        user_id = self._sessions.resolve_user_id(request.cookies.get(SESSION_COOKIE))
        user = self._directory.find(user_id) if user_id is not None else None
        if user is None:
            raise HTTPException(status_code=401, detail="Sign in required.")
        return user


def build_access_router(
    directory: UserDirectory,
    sessions: SessionStore,
    require_user: Authenticator,
    cookie_secure: bool,
) -> APIRouter:
    router = APIRouter(prefix="/api/auth", tags=["auth"])

    @router.post("/sign-in", response_model=UserOut)
    def sign_in(body: SignInRequest, response: Response) -> User:
        user = directory.authenticate(body.email, body.password)
        if user is None:
            raise HTTPException(status_code=401, detail=SIGN_IN_FAILED_MESSAGE)
        token = sessions.open(user.id)
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=sessions.ttl_seconds,
            httponly=True,
            samesite="lax",
            secure=cookie_secure,
            path="/",
        )
        return user

    @router.post("/sign-out", status_code=204)
    def sign_out(request: Request, response: Response) -> None:
        sessions.close(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/")

    @router.get("/me", response_model=UserOut)
    def current_user(user: Annotated[User, Depends(require_user)]) -> User:
        return user

    return router
