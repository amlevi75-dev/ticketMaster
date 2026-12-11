"""
Server-side language constant, backing routes/language.py's session/cookie
endpoint.

RECONSTRUCTED, but with more confidence than most files in this batch: the
real, current i18n system lives entirely in the React frontend
(frontend-src/src/i18n/strings.js, LangContext.jsx) and uses localStorage,
not this server endpoint at all — the two languages it supports (en, he)
are an established fact from that code, not a guess. This endpoint is
almost certainly vestigial (still registered in main.py, but nothing in the
current frontend calls it), kept working rather than removed so main.py's
existing, non-commented-out include_router(language.router) doesn't crash.
"""

LANGUAGES = {
    "en": "English",
    "he": "עברית",
}
