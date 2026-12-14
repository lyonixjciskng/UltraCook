"""Verify an explicit, host-selected continuation without searching other sessions."""
from dataclasses import dataclass, field
import re
import unicodedata

from maf11.storage import digest


@dataclass(frozen=True)
class PriorResult:
    case: str
    revision: int
    text: str = field(repr=False)


def admitted(prior, project, session, read_receipt):
    """The host authenticates the current terminal receipt and its scope."""
    if not (isinstance(prior, PriorResult) and isinstance(session, str) and session.strip()
            and isinstance(prior.case, str) and prior.case.strip()
            and type(prior.revision) is int and prior.revision > 0
            and isinstance(prior.text, str) and prior.text.strip()
            and len(prior.text.encode()) <= 12_000 and callable(read_receipt)):
        return False
    receipt = read_receipt(prior.case)
    return (isinstance(receipt, dict) and receipt.get("state") == "accepted"
            and receipt.get("protected") is False
            and receipt.get("project") == project and receipt.get("session") == session
            and receipt.get("case") == prior.case
            and type(receipt.get("revision")) is int and receipt["revision"] == prior.revision
            and receipt.get("sha256") == digest(prior.text.encode())
            and isinstance(receipt.get("witness"), str)
            and re.fullmatch(r"[a-f0-9]{64}", receipt["witness"]) is not None)


def restricted(text):
    """A local backstop for explicit restrictions. Host authorization still applies."""
    normalized = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    plain = re.sub(r"[\W_]+", " ", re.sub(r"[\u200b-\u200f\ufeff]", "", normalized))
    return (len(text.encode()) > 64_000 or re.search(r"(?<!\w)\.env\b", normalized)
            or re.search(r"\b(?:private key|confidential|restricted|local only|do not share|"
                         r"конфиденциальн\w*|только локально|не передава\w*|не отправля\w*)\b", plain)
            or (re.search(r"\b(?:do not|don t|never|no|without|не|нельзя|без|запрещ\w*)\b", plain)
                and re.search(r"\b(?:transfer|send|upload|disclose|external|outside|delegate|"
                              r"переда\w*|публику\w*|внешн\w*|делегир\w*|отправ\w*)\b", plain)))
