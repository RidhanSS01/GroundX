"""Email delivery behind an interface. Only a console sender exists; a real provider is a deploy-time task."""
import logging
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)


class EmailSender(ABC):
    @abstractmethod
    async def send_verification(self, to: str, link: str) -> None: ...

    @abstractmethod
    async def send_password_reset(self, to: str, link: str) -> None: ...

    @abstractmethod
    async def send_signup_notice(self, to: str) -> None: ...


class ConsoleEmailSender(EmailSender):
    """Dev only: the "email" is a log line. The link contains a token, so it is only printed
    when ENV == dev; anywhere else this logs that delivery is not configured and nothing more."""

    def __init__(self, env: str = "dev"):
        self.env = env

    def _emit(self, kind: str, to: str, link: str | None) -> None:
        if self.env == "dev" and link:
            logger.info("[dev email] %s to %s: %s", kind, to, link)
        else:
            logger.warning("Email delivery is not configured: dropped %s email", kind)

    async def send_verification(self, to, link):
        self._emit("verification", to, link)

    async def send_password_reset(self, to, link):
        self._emit("password reset", to, link)

    async def send_signup_notice(self, to):
        self._emit("signup notice", to, None)


class RecordingEmailSender(EmailSender):
    """For tests."""

    def __init__(self):
        self.sent: list[dict] = []

    async def send_verification(self, to, link):
        self.sent.append({"kind": "verification", "to": to, "link": link})

    async def send_password_reset(self, to, link):
        self.sent.append({"kind": "password_reset", "to": to, "link": link})

    async def send_signup_notice(self, to):
        self.sent.append({"kind": "signup_notice", "to": to, "link": None})
