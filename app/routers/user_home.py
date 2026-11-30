from fastapi import APIRouter, HTTPException, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi import status
from app.dependencies.session import SessionDep
from app.dependencies.auth import AuthDep, IsUserLoggedIn, get_current_user, is_admin
from . import router, templates


@router.get("/app", response_class=HTMLResponse)
async def user_home_view(
    request: Request,
    user: AuthDep,
    db:SessionDep
):
    if user.role == "employer":
        template_name = "employer.html"
    elif user.role == "graduate":
        template_name = "graduate.html"
    else:
        template_name = "app.html"
    return templates.TemplateResponse(
        request=request, 
        name=template_name,
        context={
            "user": user
        }
    )