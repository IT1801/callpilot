import re

from callpilot.conversation.masking import mask_verification_values_in

PIPECAT_LOGGER_PREFIX = "pipecat"
WITHHELD = "[withheld]"

CONTENT_LEAD_INS = re.compile(
    r"("
    r"Failed to parse function call arguments:?"
    r"|received non-JSON \w+ message:?"
    r"|Transcription[^:\[]*[:\[]"
    r"|Generating TTS \["
    r"|Calling function \["
    r"|function call (?:arguments|result)[^:]*:"
    r").*",
    re.IGNORECASE | re.DOTALL,
)


def redact_pipecat_content(record: dict) -> bool:
    """A loguru filter: Pipecat messages may quote what the caller said, so they never log raw."""
    if record["name"].startswith(PIPECAT_LOGGER_PREFIX):
        withheld = CONTENT_LEAD_INS.sub(rf"\1 {WITHHELD}", record["message"])
        record["message"] = mask_verification_values_in(withheld)
    return True
