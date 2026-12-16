from loguru import logger

from tests.support import demo_call, let_pipeline_settle

DATE_OF_BIRTH = "14 March 1990"
LAST_FOUR_DIGITS = "4821"
ACCOUNT_NUMBER = "501200004821"
SPOKEN_SECRET = f"my date of birth is {DATE_OF_BIRTH} and my account is {ACCOUNT_NUMBER}"


def speak_secrets_during_a_call(demo_app) -> None:
    with demo_call(demo_app) as call:
        call.say("yes")
        call.say(SPOKEN_SECRET)
        call.wait_for_transcript(5)
        let_pipeline_settle()


def test_nothing_the_caller_says_is_written_to_the_application_log(make_demo_app, capsys):
    demo_app = make_demo_app()

    speak_secrets_during_a_call(demo_app)

    logged = capsys.readouterr().err
    assert DATE_OF_BIRTH not in logged
    assert ACCOUNT_NUMBER not in logged
    assert LAST_FOUR_DIGITS not in logged


def test_application_log_does_not_carry_debug_records(make_demo_app, capsys):
    make_demo_app()

    logger.debug("debug-only-detail")
    logger.info("info-level-detail")

    logged = capsys.readouterr().err
    assert "debug-only-detail" not in logged
    assert "info-level-detail" in logged
