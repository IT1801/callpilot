import pytest
from sqlmodel import Session, select

from callpilot.access.routes import SESSION_COOKIE, SIGN_IN_FAILED_MESSAGE
from callpilot.access.users import User
from tests.conftest import SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD

PROTECTED_PATHS = ["/api/calls", "/api/calls/anything", "/api/events", "/api/auth/me"]


def sign_in(demo_app, email, password):
    return demo_app.client.post("/api/auth/sign-in", json={"email": email, "password": password})


def test_correct_credentials_return_the_supervisor(demo_app):
    response = sign_in(demo_app, SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD)

    assert response.status_code == 200
    assert response.json() == {"id": 1, "name": "Priya Nair", "email": SUPERVISOR_EMAIL}


def test_session_cookie_is_http_only_and_not_readable_by_page_scripts(demo_app):
    response = sign_in(demo_app, SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD)

    cookie_header = response.headers["set-cookie"]

    assert cookie_header.startswith(f"{SESSION_COOKIE}=")
    assert "HttpOnly" in cookie_header
    assert "SameSite=lax" in cookie_header


def test_session_cookie_lifetime_matches_configured_hours(demo_app):
    response = sign_in(demo_app, SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD)

    assert f"Max-Age={8 * 3600}" in response.headers["set-cookie"]


def test_session_cookie_is_marked_secure_when_configured(make_demo_app):
    demo_app = make_demo_app(cookie_secure=True)

    response = sign_in(demo_app, SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD)

    assert "Secure" in response.headers["set-cookie"]


def test_session_token_is_long_random_and_does_not_contain_the_password(demo_app):
    response = sign_in(demo_app, SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD)

    token = response.cookies[SESSION_COOKIE]

    assert SUPERVISOR_PASSWORD not in token
    assert len(token) >= 32


def test_email_is_matched_ignoring_case_and_surrounding_spaces(demo_app):
    response = sign_in(demo_app, "  Priya.Nair@NovaBank.example ", SUPERVISOR_PASSWORD)

    assert response.status_code == 200


def test_wrong_password_and_unknown_email_get_the_identical_error(demo_app):
    wrong_password = sign_in(demo_app, SUPERVISOR_EMAIL, "not-the-password")
    unknown_email = sign_in(demo_app, "nobody@novabank.example", SUPERVISOR_PASSWORD)

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json() == {"detail": SIGN_IN_FAILED_MESSAGE}


def test_failed_sign_in_sets_no_cookie(demo_app):
    response = sign_in(demo_app, SUPERVISOR_EMAIL, "wrong")

    assert "set-cookie" not in response.headers


def test_password_is_not_stored_in_clear_text(demo_app):
    with Session(demo_app.engine) as db:
        hashes = [user.password_hash for user in db.exec(select(User))]

    assert hashes and all(SUPERVISOR_PASSWORD not in h and h.startswith("$argon2") for h in hashes)


def test_both_seeded_supervisors_can_sign_in(demo_app):
    response = sign_in(demo_app, "meera.iyer@novabank.example", SUPERVISOR_PASSWORD)

    assert response.json()["name"] == "Meera Iyer"


@pytest.mark.parametrize("path", PROTECTED_PATHS)
def test_dashboard_data_is_refused_without_signing_in(demo_app, path):
    assert demo_app.client.get(path).status_code == 401


@pytest.mark.parametrize("path", PROTECTED_PATHS[:2])
def test_dashboard_data_is_refused_with_a_forged_cookie(demo_app, path):
    demo_app.client.cookies.set(SESSION_COOKIE, "forged-token")

    assert demo_app.client.get(path).status_code == 401


def test_signed_in_supervisor_can_read_their_identity(demo_app):
    demo_app.sign_in()

    assert demo_app.client.get("/api/auth/me").json()["email"] == SUPERVISOR_EMAIL


def test_signing_out_ends_the_session(demo_app):
    demo_app.sign_in()

    sign_out = demo_app.client.post("/api/auth/sign-out")

    assert sign_out.status_code == 204
    assert demo_app.client.get("/api/auth/me").status_code == 401


def test_signing_out_invalidates_the_old_token_even_if_replayed(demo_app):
    demo_app.sign_in()
    token = demo_app.client.cookies[SESSION_COOKIE]
    demo_app.client.post("/api/auth/sign-out")

    demo_app.client.cookies.set(SESSION_COOKIE, token)

    assert demo_app.client.get("/api/auth/me").status_code == 401


def test_session_expires_after_the_configured_lifetime(demo_app):
    demo_app.sign_in()
    demo_app.clock.advance(hours=7, minutes=59)
    assert demo_app.client.get("/api/auth/me").status_code == 200

    demo_app.clock.advance(minutes=1)

    assert demo_app.client.get("/api/auth/me").status_code == 401


def test_sign_out_without_a_session_is_harmless(demo_app):
    assert demo_app.client.post("/api/auth/sign-out").status_code == 204


@pytest.mark.parametrize("body", [{}, {"email": "a@b.c"}, {"email": "", "password": ""}])
def test_malformed_sign_in_is_rejected_without_a_session(demo_app, body):
    response = demo_app.client.post("/api/auth/sign-in", json=body)

    assert response.status_code == 422
    assert "set-cookie" not in response.headers


def test_no_supervisors_exist_when_no_seed_password_is_configured(make_demo_app):
    demo_app = make_demo_app(seed_password=None)

    assert sign_in(demo_app, SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD).status_code == 401
