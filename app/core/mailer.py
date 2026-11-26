"""Correo saliente por SMTP (recuperación de contraseña y avisos de seguridad)."""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage

from .config import Settings

log = logging.getLogger("linkhub")


class MailError(RuntimeError):
    pass


class Mailer:
    def __init__(self, settings: Settings):
        self.s = settings

    @property
    def enabled(self) -> bool:
        return self.s.email_enabled

    def _send_sync(self, to: str, subject: str, text: str) -> None:
        msg = EmailMessage()
        msg["From"] = self.s.smtp_from or self.s.smtp_user
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(text)
        ctx = ssl.create_default_context()
        try:
            if self.s.smtp_security == "ssl":
                smtp = smtplib.SMTP_SSL(self.s.smtp_host, self.s.smtp_port, context=ctx, timeout=20)
            else:
                smtp = smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=20)
            with smtp:
                if self.s.smtp_security == "starttls":
                    smtp.starttls(context=ctx)
                if self.s.smtp_user:
                    smtp.login(self.s.smtp_user, self.s.smtp_password)
                smtp.send_message(msg)
        except (OSError, smtplib.SMTPException) as exc:
            raise MailError(f"{type(exc).__name__}: {exc}") from exc

    async def send(self, to: str, subject: str, text: str) -> None:
        if not self.enabled:
            raise MailError("El correo saliente no está configurado (LINKHUB_SMTP_HOST)")
        await asyncio.to_thread(self._send_sync, to, subject, text)
        log.info("Correo enviado: %s", subject)


class MemoryMailer(Mailer):
    """Para tests: guarda los correos en vez de mandarlos."""

    def __init__(self, settings: Settings):
        super().__init__(settings)
        self.sent: list[dict[str, str]] = []

    @property
    def enabled(self) -> bool:
        return True

    async def send(self, to: str, subject: str, text: str) -> None:
        self.sent.append({"to": to, "subject": subject, "text": text})
