"""
Email sending: SMTP (and a best-effort EWS path) behind one small interface.

RECONSTRUCTED — see utils/auth.py's module docstring. The interface
(send_email, send_ticket_notification) matches every call site across this
project: main.py's test-email route calls send_email directly; api_tickets.py
calls send_ticket_notification directly for internal-note mentions.

config.yaml's exchange.method selects "smtp" or "ews" — your config had
method: "smtp", so that path is fully implemented with the standard library
(smtplib), nothing new to install. EWS is a best-effort fallback using
exchangelib if it happens to be installed; if you're actually on "smtp" this
never matters.
"""
import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import List, Optional

from modules.config import config

log = logging.getLogger(__name__)


class ExchangeClient:
    def __init__(self):
        self.cfg = getattr(config, "exchange", {}) or {}
        self.enabled = self.cfg.get("enabled", False)
        self.method = self.cfg.get("method", "smtp")

    def _signature(self) -> str:
        return self.cfg.get("settings", {}).get("signature", "")

    # ── Public interface ─────────────────────────────────────────────────

    def send_email(self, to_addresses: List[str], subject: str, body: str,
                    is_html: bool = True) -> bool:
        """The one method everything else in this file funnels through."""
        if not self.enabled:
            log.info("Email disabled (exchange.enabled=false) — not sending: %s", subject)
            return False
        if not to_addresses:
            log.warning("send_email called with no recipients — skipping: %s", subject)
            return False

        full_body = body
        sig = self._signature()
        if sig and sig not in body:
            full_body = f"{body}\n{sig}" if not is_html else f"{body}<pre>{sig}</pre>"

        try:
            if self.method == "smtp":
                return self._send_smtp(to_addresses, subject, full_body, is_html)
            else:
                return self._send_ews(to_addresses, subject, full_body, is_html)
        except Exception as e:
            log.error("Failed to send email %r to %s: %s", subject, to_addresses, e)
            return False

    def send_ticket_notification(self, ticket: dict, action: str,
                                  recipients: List[str],
                                  comment_text: Optional[str] = None) -> bool:
        """
        Used directly for mention-driven notifications — bypasses the
        higher-level send_*_notification helpers in email_helper.py, since
        those add the ticket's normal recipients (reporter/assignee), which
        is exactly wrong for an internal note someone was explicitly
        mentioned on.
        """
        subject = f"[{ticket.get('ticket_number', '?')}] {ticket.get('subject', '')}"
        body = f"<p>Update on ticket {ticket.get('ticket_number', '?')}: {action}</p>"
        if comment_text:
            body += f"<blockquote>{comment_text}</blockquote>"
        return self.send_email(recipients, subject, body, is_html=True)

    # ── Transport implementations ────────────────────────────────────────

    def _send_smtp(self, to_addresses, subject, body, is_html) -> bool:
        smtp_cfg = self.cfg.get("smtp", {})
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = smtp_cfg.get("from_email") or smtp_cfg.get("username", "")
        msg["To"] = ", ".join(to_addresses)
        msg.attach(MIMEText(body, "html" if is_html else "plain"))

        server = smtp_cfg.get("server")
        port = smtp_cfg.get("port", 587)
        with smtplib.SMTP(server, port, timeout=15) as smtp:
            if smtp_cfg.get("use_tls", True):
                smtp.starttls()
            username = smtp_cfg.get("username")
            password = smtp_cfg.get("password")
            if username and password:
                smtp.login(username, password)
            smtp.sendmail(msg["From"], to_addresses, msg.as_string())

        log.info("Email sent via SMTP: %r to %s", subject, to_addresses)
        return True

    def _send_ews(self, to_addresses, subject, body, is_html) -> bool:
        try:
            from exchangelib import Account, Credentials, Message, HTMLBody, Configuration
        except ImportError:
            log.error(
                "exchange.method is 'ews' but the exchangelib package isn't "
                "installed. Either `pip install exchangelib`, or switch "
                "exchange.method to 'smtp' in config.yaml."
            )
            return False

        ews_cfg = self.cfg.get("ews", {})
        creds = Credentials(ews_cfg.get("username"), ews_cfg.get("password"))
        config_kwargs = {"credentials": creds}
        if not ews_cfg.get("autodiscover", False):
            config_kwargs["server"] = ews_cfg.get("server")
        account = Account(
            primary_smtp_address=ews_cfg.get("email"),
            config=Configuration(**config_kwargs) if "server" in config_kwargs else None,
            autodiscover=ews_cfg.get("autodiscover", False),
            access_type="delegate",
        )

        m = Message(
            account=account,
            subject=subject,
            body=HTMLBody(body) if is_html else body,
            to_recipients=to_addresses,
        )
        m.send()
        log.info("Email sent via EWS: %r to %s", subject, to_addresses)
        return True


exchange_client = ExchangeClient()
