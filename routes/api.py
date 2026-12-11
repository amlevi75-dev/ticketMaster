"""
Asset lookup API.

RECONSTRUCTED, and the weakest of the reconstructed files by a real margin —
be aware of that before trusting it. Every other file in this project I
could reconstruct from how it's called elsewhere: request_helper's function
signatures, exchange_client's interface, auth's dependency contracts. This
one is different: I have almost no concrete evidence of what it actually
did. All I know is that it's registered as `api_router` and used somewhere
by ticket creation for "Looked up in Asset Management by name" — implying
an integration with a separate internal asset-management system whose
name, API, and data shape were never described anywhere in this project.

What's below is a safe, honest placeholder: it always reports "not found"
rather than inventing a fake asset database that pretends to validate
against something real. Ticket creation treats the asset field as optional
and doesn't hard-block on a lookup failure, so the app runs correctly with
this in place — it just means asset validation doesn't do anything useful
yet. Replace /lookup's body with a real call to whatever your asset system
actually is once you have those details; nothing else in the app needs to
change to support that.
"""
from fastapi import APIRouter

router = APIRouter(prefix="/api")


@router.get("/assets/lookup")
async def lookup_asset(name: str = ""):
    """
    Look up an asset by name for the ticket-creation form's asset field.

    Always returns not-found for now — see the module docstring. This is
    deliberately honest rather than silently pretending to validate
    something it has no way to actually check.
    """
    return {"found": False, "name": name, "asset": None}
