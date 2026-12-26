# Webhooks

- [Creating tickets by webhook](#creating-tickets-by-webhook) (inbound)
- [Sending a ticket to another system](#sending-a-ticket-to-another-system) (outbound)

# Creating tickets by webhook

Other systems can open a ticket with one HTTP call.

## Setup

1. Generate a token (one per calling system):

       python -c "import secrets; print(secrets.token_urlsafe(48))"

2. Add the system to `config.yaml`:

       webhooks:
         sources:
           - name: monitoring          # shown in the ticket's activity trail
             token: "<the token>"      # at least 32 characters
             reporter: svc-monitoring  # username of an existing user

   The `reporter` user must already exist. It is the ticket's reporter, so it
   can see these tickets and receives their emails if it has an address.

3. Restart the service.

With no `webhooks:` block, every call gets a 401. To revoke a system, remove
its entry and restart.

## Request

    curl -X POST http://<server>:<port>/api/v1/webhooks/tickets \
      -H "Authorization: Bearer <the token>" \
      -H "Content-Type: application/json" \
      -d '{
            "team": "it",
            "category": "Network",
            "severity": "high",
            "title": "Switch SW-12 is down",
            "description": "No ping response for 5 minutes."
          }'

All five fields are required.

| Field | Value |
|---|---|
| `team` | Team id, e.g. `it`, `tech` |
| `category` | A category offered by that team |
| `severity` | `low`, `medium` or `high` — stored as the ticket's priority |
| `title` | Up to 300 characters |
| `description` | Up to 20,000 characters |

Team, category and severity ignore upper/lower case. A category's extra form
questions are not required from webhooks and stay empty.

## Response

`201` with `{"id": 62, "ticket_number": "TKT-000062"}`. Otherwise:

| Status | Meaning |
|---|---|
| 400 | Unknown team, category or severity (the message lists valid values), or empty text |
| 401 | Missing or wrong token |
| 403 | The license has expired |
| 422 | Missing field, wrong type or text too long |
| 503 | The source's `reporter` user does not exist |

Calls are not de-duplicated: sending the same request twice opens two tickets.
Use HTTPS if calls cross an untrusted network, since the token is sent with
each one.

# Sending a ticket to another system

Staff can send a ticket to another system, such as Kairos, to open a task
there. The ticket page shows a "Send to Kairos" panel to the staff of the
ticket's team and to admins, while the ticket is not resolved or closed.

## Setup

1. Run `migrations/013_outbound_webhook.sql` on the database, once.
2. In Admin, under "Webhook", fill in the system's name, address and token.
3. Below that, add the projects each team may send to, spelled as they are in
   the other system.

Changes apply without a restart. Only system admins see these settings, and
the saved token is never shown again. It is stored as plain text in the
database. Pointing the address at a different server requires entering the
token again. An empty address turns sending off and clears the token.

A ticket can go only to the projects of the team it belongs to, including when
an admin sends it. If that team has no projects, the panel is hidden.

Until the connection is first saved in Admin, it is read from `config.yaml`:

    webhooks:
      outbound:
        name: Kairos
        url: "https://<kairos>/<listener path>"
        token: "<a token the listener checks>"
        # ca_bundle: "C:/certs/company-root-ca.pem"

`ca_bundle` is only set in `config.yaml`, even after that: a PEM file, for when
the server's certificate comes from an internal CA.

## What the listener receives

    POST <url>
    Authorization: Bearer <token>
    Content-Type: application/json

    {
      "title": "Switch SW-12 is down",
      "description": "No ping response for 5 minutes.",
      "priority": "high",
      "project_name": "Infrastructure"
    }

`priority` is `low`, `medium` or `high`. `project_name` is the project staff
chose, spelled as it is in Admin.

## What the listener should answer

Any `2xx` within 10 seconds counts as success, and is recorded in the ticket's
activity. Anything else, including a redirect, is shown to the user as a
failure. If the answer is JSON with a `detail` text, e.g.
`{"detail": "Unknown project"}`, the user sees that text.

Nothing is retried automatically. Sending a ticket a second time asks for
confirmation, then sends the same request again.
