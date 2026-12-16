import pytest

from callpilot.config import DEFAULT_ALLOWED_ORIGINS, Settings


def test_defaults_are_safe_for_local_development():
    settings = Settings.from_env({})

    assert settings.provider_mode == "real"
    assert settings.allowed_origins == DEFAULT_ALLOWED_ORIGINS
    assert settings.cookie_secure is False
    assert settings.session_ttl_hours == 8
    assert settings.seed_password is None


def test_fake_provider_mode_is_selected_from_the_environment():
    assert Settings.from_env({"CALLPILOT_PROVIDERS": "fake"}).provider_mode == "fake"


def test_unknown_provider_mode_is_refused_with_a_clear_message():
    with pytest.raises(ValueError, match="CALLPILOT_PROVIDERS must be 'real' or 'fake'"):
        Settings.from_env({"CALLPILOT_PROVIDERS": "mock"})


def test_allowed_origins_are_split_on_commas_and_trimmed():
    env = {"CALLPILOT_ALLOWED_ORIGINS": " http://localhost:3100 , http://127.0.0.1:3100,, "}

    assert Settings.from_env(env).allowed_origins == (
        "http://localhost:3100",
        "http://127.0.0.1:3100",
    )


def test_blank_allowed_origins_fall_back_to_the_defaults():
    assert Settings.from_env({"CALLPILOT_ALLOWED_ORIGINS": ""}).allowed_origins == (
        DEFAULT_ALLOWED_ORIGINS
    )


def test_cookie_secure_flag_is_read_case_insensitively():
    assert Settings.from_env({"CALLPILOT_COOKIE_SECURE": "True"}).cookie_secure is True


def test_blank_api_key_counts_as_missing():
    assert Settings.from_env({"SARVAM_API_KEY": ""}).sarvam_api_key is None
