"""The real sign-in sessions decide whether an open dashboard still counts."""


def test_signing_out_through_the_api_drops_the_supervisor_from_the_free_list(demo_app):
    with demo_app.free_supervisor():
        assert demo_app.client.app.state.presence.has_free_supervisor() is True

        assert demo_app.client.post("/api/auth/sign-out").status_code == 204

        assert demo_app.client.app.state.presence.has_free_supervisor() is False


def test_an_expired_sign_in_session_drops_the_supervisor_from_the_free_list(demo_app):
    with demo_app.free_supervisor():
        demo_app.clock.advance(hours=8, seconds=1)

        assert demo_app.client.app.state.presence.has_free_supervisor() is False


def test_a_supervisor_with_a_live_session_stays_free_just_before_it_expires(demo_app):
    with demo_app.free_supervisor():
        demo_app.clock.advance(hours=7, minutes=59)

        assert demo_app.client.app.state.presence.has_free_supervisor() is True
