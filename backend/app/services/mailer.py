"""Envio de e-mails transacionais por SMTP. Sem SMTP_HOST, fora de produção o conteúdo vai para o log."""
import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import get_settings

log = logging.getLogger("mailer")


def configured() -> bool:
    s = get_settings()
    return bool(s.SMTP_HOST and s.SMTP_FROM)


def send(to: str, subject: str, body: str) -> bool:
    """Nunca propaga erro (roda em segundo plano); o destinatário não vai para o log."""
    s = get_settings()
    if not configured():
        if s.ENV == "production":
            log.error("E-mail não enviado: SMTP não configurado (%s)", subject)
        else:
            log.warning("E-mail (dev, sem SMTP) — %s\n%s", subject, body)
        return False
    try:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = s.SMTP_FROM, to, subject
        msg.set_content(body)
        ctx = ssl.create_default_context()
        if s.SMTP_PORT == 465:
            server = smtplib.SMTP_SSL(s.SMTP_HOST, s.SMTP_PORT, timeout=15, context=ctx)
        else:
            server = smtplib.SMTP(s.SMTP_HOST, s.SMTP_PORT, timeout=15)
        with server:
            if s.SMTP_PORT != 465:
                server.starttls(context=ctx)
            if s.SMTP_USER and s.SMTP_PASSWORD:
                server.login(s.SMTP_USER, s.SMTP_PASSWORD.get_secret_value())
            server.send_message(msg)
        return True
    except Exception as e:  # noqa: BLE001
        log.error("Falha ao enviar e-mail (%s): %s", subject, type(e).__name__)
        return False
