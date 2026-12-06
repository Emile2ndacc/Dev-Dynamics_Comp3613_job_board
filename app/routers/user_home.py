from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette import status

from app.dependencies.auth import AuthDep
from app.services import listings
from . import router, templates


@router.get("/app", response_class=HTMLResponse)
async def user_home_view(request: Request, user: AuthDep):
    return templates.TemplateResponse(
        request=request,
        name="app.html",
        context={
            "user": user,
            "jobs": listings.list_jobs_for_graduates(),
        },
    )


@router.get("/workspace", response_class=HTMLResponse)
async def role_workspace_view(request: Request, user: AuthDep):
    if user.role == "admin":
        return RedirectResponse(
            url=request.url_for("admin_home_view"),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    template_name = {
        "employer": "employer.html",
        "graduate": "graduate.html",
    }.get(user.role)
    if template_name is None:
        return RedirectResponse(
            url=request.url_for("user_home_view"),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context={"user": user},
    )
