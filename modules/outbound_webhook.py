"""
Outbound webhook — sends a ticket to another system (Kairos), which opens a
task from it. The connection is edited in Admin, falling back to config.yaml's
`webhooks.outbound` until it is first saved there; with no url the feature is
off. Each team can send only to the projects Admin assigned to it. The payload
is documented in WEBHOOK.md.
"""
import requests

from modules.config import config
from modules.database import TeamProjectDB, WebhookOutboundDB

TIMEOUT_SECONDS = 10


class WebhookError(Exception):
    """Delivery failed. The message is safe to show to staff."""


def settings() -> dict:
    """The connection in effect: name, url and token. An empty url means off."""
    conf = WebhookOutboundDB.get() or config.webhook_outbound
    return {
        "name": str(conf.get("name") or "Kairos"),
        "url": str(conf.get("url") or ""),
        "token": str(conf.get("token") or ""),
    }


def target() -> dict | None:
    """
    The destination and each team's projects, or None when the feature is off.
    Safe to show to staff: no url or token.
    """
    conf = settings()
    if not conf["url"]:
        return None
    return {"name": conf["name"], "projects": TeamProjectDB.all()}


def send_ticket(ticket: dict, project_name: str) -> None:
    """POST the ticket. Returns on a 2xx answer, raises WebhookError otherwise."""
    conf = settings()
    name = conf["name"]
    headers = {"Authorization": f"Bearer {conf['token']}"} if conf["token"] else {}

    try:
        resp = requests.post(
            conf["url"],
            json={
                "title": ticket.get("subject") or "",
                "description": ticket.get("description") or "",
                "priority": ticket.get("priority"),
                "project_name": project_name,
            },
            headers=headers,
            timeout=TIMEOUT_SECONDS,
            # A path on this server, so it stays in config.yaml.
            verify=config.webhook_outbound.get("ca_bundle") or True,
            # A followed redirect turns the POST into a GET, which could
            # answer 200 without creating anything.
            allow_redirects=False,
        )
    except requests.ReadTimeout:
        raise WebhookError(
            f"{name} did not answer in time. The task may have been created; "
            "check there before sending again."
        )
    except requests.RequestException as e:
        raise WebhookError(f"Could not reach {name} ({type(e).__name__}).") from e

    if not 200 <= resp.status_code < 300:
        # Listeners explain themselves in `detail` (e.g. "Unknown project").
        try:
            detail = resp.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        reason = f": {detail[:300]}" if isinstance(detail, str) else "."
        raise WebhookError(
            f"{name} did not accept the ticket (HTTP {resp.status_code}){reason}"
        )
