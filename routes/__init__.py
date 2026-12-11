"""
Modular route organization for better code maintainability
"""

# auth_router / tickets_router / requests_router / tasks_router / admin_router
# / analysis_router were the pre-React Jinja routers. None of them are
# registered in main.py — every app.include_router() call for them is
# commented out there, in favor of the React frontend + the api_* routers
# (routes/api_v1.py, api_tickets.py, api_tasks.py, api_analysis.py,
# api_admin.py — separate files from the ones below, not the same modules).
#
# They were still being imported here anyway, unconditionally, every time
# anything touched this package — which is what turned "delete an unused
# class from database.py" into "the whole app won't start", twice in a row:
# first requests.py's own RequestDB import, then tasks.py's. Any of the
# remaining ones (auth.py, tickets.py, admin.py, analysis.py) could
# reference something else that changes later and fail exactly the same
# way. Removing the dead imports here removes that risk instead of
# patching it one file at a time as each one happens to surface.
from .api import router as api_router

__all__ = [
    'api_router'
]
