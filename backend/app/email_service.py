"""Configurable SMTP email with branded TRENDORA AI templates.

Delivery is reported only after the SMTP server accepts the message. When
SMTP is not configured the service raises ``EmailNotConfigured`` instead of
pretending a message was sent.
"""

import html
import smtplib
from email.message import EmailMessage

from app.config import get_settings

settings = get_settings()


class EmailNotConfigured(Exception):
    pass


class EmailDeliveryError(Exception):
    pass


def smtp_configured() -> bool:
    return bool(settings.smtp_host and settings.smtp_from)


def _render_template(title: str, body_lines: list[str]) -> str:
    contact = html.escape(settings.contact_email)
    rows = "".join(
        f'<p style="margin:0 0 12px;font-size:15px;line-height:1.6;color:#243447;">{html.escape(line)}</p>'
        for line in body_lines
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<body style="margin:0;background:#0b1020;font-family:Arial,sans-serif;padding:24px;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
    <tr><td align="center">
      <table role="presentation" width="560" cellpadding="0" cellspacing="0" style="background:#111a2b;border:1px solid #263b59;border-radius:14px;padding:32px;">
        <tr><td>
          <p style="margin:0;font-size:11px;letter-spacing:2px;color:#5eead4;font-weight:bold;">TRENDORA AI</p>
          <h1 style="margin:10px 0 16px;font-size:24px;color:#f2f6ff;">{html.escape(title)}</h1>
          {rows}
          <p style="margin:20px 0 0;font-size:12px;color:#7d8ea9;">Your Vision. Our Intelligence.<br/>Contact: {contact}</p>
        </tr></td>
      </table>
    </td></tr>
  </table>
</body>
</html>"""


def build_publish_notification(*, succeeded: bool, platform: str, title: str, external_id: str | None) -> tuple[str, str, str]:
    if succeeded:
        subject_title = f"Published on {platform}: {title}"
        lines = [
            "Your video was published successfully.",
            f"Platform: {platform}",
            f"Post ID: {external_id or 'unavailable'}",
        ]
    else:
        subject_title = f"Publishing needs review on {platform}: {title}"
        lines = [
            "A publishing job needs your review. Nothing was retried automatically.",
            f"Platform: {platform}",
            "Open TRENDORA AI to verify the destination before taking another action.",
        ]
    subject = f"[TRENDORA AI] {subject_title}"[:180]
    return subject, "\n".join(lines), _render_template(subject_title, lines)


def build_test_email(recipient: str) -> tuple[str, str, str]:
    subject = "[TRENDORA AI] Email delivery test"
    lines = [
        "This is a TRENDORA AI email delivery test.",
        f"Recipient: {recipient}",
    ]
    return subject, "\n".join(lines), _render_template("Email delivery test", lines)


def send_email(*, recipient: str, subject: str, text_body: str, html_body: str) -> None:
    if not smtp_configured():
        raise EmailNotConfigured("SMTP is not configured")
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise EmailDeliveryError("SMTP delivery failed") from exc


def notify_publish_result(*, recipient: str, succeeded: bool, platform: str, title: str, external_id: str | None) -> bool:
    """Best-effort owner notification. Returns False when email is not configured."""

    if not smtp_configured() or not recipient:
        return False
    subject, text_body, html_body = build_publish_notification(
        succeeded=succeeded,
        platform=platform,
        title=title,
        external_id=external_id,
    )
    try:
        send_email(recipient=recipient, subject=subject, text_body=text_body, html_body=html_body)
    except (EmailNotConfigured, EmailDeliveryError):
        return False
    return True
