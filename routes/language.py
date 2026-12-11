from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from utils.i18n import LANGUAGES

router = APIRouter()


@router.get("/language/{lang_code}")
async def set_language(request: Request, lang_code: str):
    """Set the user's language preference"""
    if lang_code not in LANGUAGES:
        lang_code = 'en'

    request.session['language'] = lang_code

    referer = request.headers.get('referer', '/')
    response = RedirectResponse(url=referer, status_code=302)
    response.set_cookie(key='language', value=lang_code, max_age=31536000, httponly=True)
    return response
