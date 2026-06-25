import json
import os
import uuid
from typing import Any, Optional
from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from personal_os.api.deps import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    create_session_cookie,
    get_db,
    get_settings,
    get_user_credentials,
    save_user_credentials,
    verify_password,
    verify_session_cookie,
    get_short_term_store,
    get_llm_provider,
    get_long_term_store,
    get_gcal_client,
)
from personal_os.config import Settings
from personal_os.core.logging import get_logger
from personal_os.db.models.task import Task
from personal_os.db.models.goal import Goal
from personal_os.db.models.commitment import Commitment
from personal_os.db.models.preference import UserPreference
from personal_os.reasoning.query_router import (
    focus_today,
    focus_this_week,
    what_am_i_neglecting,
    at_risk_deadlines,
)
from personal_os.memory.short_term_store import ShortTermStore
from personal_os.memory.long_term_store import LongTermStore

logger = get_logger(__name__)
router = APIRouter(tags=["Views"])

# Templates
templates_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "templates")
templates = Jinja2Templates(directory=templates_dir)


def check_auth(request: Request, settings: Settings) -> str:
    """Helper to determine auth state: setup, login, or authenticated."""
    creds = get_user_credentials(settings)
    if not creds:
        return "setup"
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return "login"
    user_id = verify_session_cookie(settings.SECRET_KEY, token)
    if not user_id or user_id != creds["username"]:
        return "login"
    return "authenticated"


# ---------------------------------------------------------------------------
# Page Routers
# ---------------------------------------------------------------------------

@router.get("/", response_class=HTMLResponse)
async def focus_page(request: Request, settings: Settings = Depends(get_settings)):
    auth_state = check_auth(request, settings)
    if auth_state == "setup":
        return RedirectResponse("/setup")
    if auth_state == "login":
        return RedirectResponse("/login")
        
    creds = get_user_credentials(settings)
    return templates.TemplateResponse(
        "focus.html",
        {
            "request": request,
            "user_authenticated": True,
            "user_id": creds["username"] if creds else "user",
            "active_page": "focus"
        }
    )


@router.get("/week", response_class=HTMLResponse)
async def week_page(request: Request, settings: Settings = Depends(get_settings)):
    auth_state = check_auth(request, settings)
    if auth_state == "setup":
        return RedirectResponse("/setup")
    if auth_state == "login":
        return RedirectResponse("/login")
        
    creds = get_user_credentials(settings)
    return templates.TemplateResponse(
        "week.html",
        {
            "request": request,
            "user_authenticated": True,
            "user_id": creds["username"] if creds else "user",
            "active_page": "week"
        }
    )


@router.get("/neglected", response_class=HTMLResponse)
async def neglected_page(request: Request, settings: Settings = Depends(get_settings)):
    auth_state = check_auth(request, settings)
    if auth_state == "setup":
        return RedirectResponse("/setup")
    if auth_state == "login":
        return RedirectResponse("/login")
        
    creds = get_user_credentials(settings)
    return templates.TemplateResponse(
        "neglected.html",
        {
            "request": request,
            "user_authenticated": True,
            "user_id": creds["username"] if creds else "user",
            "active_page": "neglected"
        }
    )


@router.get("/manage", response_class=HTMLResponse)
async def manage_page(request: Request, settings: Settings = Depends(get_settings)):
    auth_state = check_auth(request, settings)
    if auth_state == "setup":
        return RedirectResponse("/setup")
    if auth_state == "login":
        return RedirectResponse("/login")
        
    creds = get_user_credentials(settings)
    return templates.TemplateResponse(
        "manage.html",
        {
            "request": request,
            "user_authenticated": True,
            "user_id": creds["username"] if creds else "user",
            "active_page": "manage"
        }
    )


@router.get("/preferences", response_class=HTMLResponse)
async def preferences_page(request: Request, settings: Settings = Depends(get_settings)):
    auth_state = check_auth(request, settings)
    if auth_state == "setup":
        return RedirectResponse("/setup")
    if auth_state == "login":
        return RedirectResponse("/login")
        
    creds = get_user_credentials(settings)
    return templates.TemplateResponse(
        "preferences.html",
        {
            "request": request,
            "user_authenticated": True,
            "user_id": creds["username"] if creds else "user",
            "active_page": "preferences"
        }
    )


@router.get("/calendar", response_class=HTMLResponse)
async def calendar_page(request: Request, settings: Settings = Depends(get_settings)):
    auth_state = check_auth(request, settings)
    if auth_state == "setup":
        return RedirectResponse("/setup")
    if auth_state == "login":
        return RedirectResponse("/login")
        
    creds = get_user_credentials(settings)
    return templates.TemplateResponse(
        "calendar.html",
        {
            "request": request,
            "user_authenticated": True,
            "user_id": creds["username"] if creds else "user",
            "active_page": "calendar"
        }
    )


@router.get("/setup", response_class=HTMLResponse)
async def setup_page(request: Request, settings: Settings = Depends(get_settings)):
    auth_state = check_auth(request, settings)
    if auth_state == "authenticated":
        return RedirectResponse("/")
    return templates.TemplateResponse("setup.html", {"request": request, "user_authenticated": False})


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, settings: Settings = Depends(get_settings)):
    auth_state = check_auth(request, settings)
    if auth_state == "authenticated":
        return RedirectResponse("/")
    if auth_state == "setup":
        return RedirectResponse("/setup")
    return templates.TemplateResponse("login.html", {"request": request, "user_authenticated": False})


# ---------------------------------------------------------------------------
# Auth Actions
# ---------------------------------------------------------------------------

@router.post("/auth/setup")
async def handle_setup(
    request: Request,
    response: Response,
    username: str = Form(...),
    password: str = Form(...),
    settings: Settings = Depends(get_settings)
):
    creds = get_user_credentials(settings)
    if creds is not None:
        return templates.TemplateResponse("setup.html", {"request": request, "error": "Account setup has already been completed.", "user_authenticated": False})
        
    username = username.strip()
    if not username:
        return templates.TemplateResponse("setup.html", {"request": request, "error": "Username cannot be empty.", "user_authenticated": False})
        
    if len(password) < 8:
        return templates.TemplateResponse("setup.html", {"request": request, "error": "Password must be at least 8 characters long.", "user_authenticated": False})

    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    save_user_credentials(username, password_hash)

    token = create_session_cookie(settings.SECRET_KEY, username)
    res = RedirectResponse("/", status_code=303)
    res.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.ENV.lower() == "production",
    )
    return res


@router.post("/auth/login")
async def handle_login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    settings: Settings = Depends(get_settings)
):
    creds = get_user_credentials(settings)
    if not creds:
        return templates.TemplateResponse("login.html", {"request": request, "error": "No user account exists yet. Please set up first.", "user_authenticated": False})
        
    if username.strip() != creds["username"] or not verify_password(password, creds["password_hash"]):
        return templates.TemplateResponse("login.html", {"request": request, "error": "Incorrect username or password.", "user_authenticated": False})

    token = create_session_cookie(settings.SECRET_KEY, creds["username"])
    res = RedirectResponse("/", status_code=303)
    res.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.ENV.lower() == "production",
    )
    return res


@router.post("/auth/logout")
async def handle_logout(request: Request):
    request.session.clear()
    res = RedirectResponse("/login", status_code=303)
    res.delete_cookie(key=SESSION_COOKIE_NAME)
    return res


# ---------------------------------------------------------------------------
# HTMX Fragments Rendering
# ---------------------------------------------------------------------------

@router.get("/api/views/focus-fragment", response_class=HTMLResponse)
async def focus_fragment(
    request: Request,
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db),
    redis: ShortTermStore = Depends(get_short_term_store),
    llm: Any = Depends(get_llm_provider),
    long_term: LongTermStore = Depends(get_long_term_store),
    gcal: Any = Depends(get_gcal_client),
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    creds = get_user_credentials(settings)
    user_id = creds["username"] if creds else "user"
    
    # Call the focus logic
    rec = await focus_today(
        user_id=user_id,
        db_session=db,
        redis_store=redis,
        gcal_client=gcal,
        long_term_store=long_term,
        llm_provider=llm,
    )
    
    return templates.TemplateResponse("focus_fragment.html", {"request": request, "rec": rec})


@router.get("/api/views/week-fragment", response_class=HTMLResponse)
async def week_fragment_endpoint(
    request: Request,
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db),
    redis: ShortTermStore = Depends(get_short_term_store),
    llm: Any = Depends(get_llm_provider),
    long_term: LongTermStore = Depends(get_long_term_store),
    gcal: Any = Depends(get_gcal_client),
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    creds = get_user_credentials(settings)
    user_id = creds["username"] if creds else "user"
    
    # Call weekly focus
    rec = await focus_this_week(
        user_id=user_id,
        db_session=db,
        redis_store=redis,
        gcal_client=gcal,
        long_term_store=long_term,
        llm_provider=llm,
    )
    
    return templates.TemplateResponse("week_fragment.html", {"request": request, "rec": rec})


@router.get("/api/views/neglected-fragment", response_class=HTMLResponse)
async def neglected_fragment_endpoint(
    request: Request,
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db),
    redis: ShortTermStore = Depends(get_short_term_store),
    long_term: LongTermStore = Depends(get_long_term_store),
    gcal: Any = Depends(get_gcal_client),
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    creds = get_user_credentials(settings)
    user_id = creds["username"] if creds else "user"
    
    neglected = await what_am_i_neglecting(
        user_id=user_id,
        db_session=db,
        redis_store=redis,
        gcal_client=gcal,
        long_term_store=long_term,
    )
    
    at_risk = await at_risk_deadlines(
        user_id=user_id,
        db_session=db,
        redis_store=redis,
        gcal_client=gcal,
        long_term_store=long_term,
    )
    
    return templates.TemplateResponse(
        "neglected_fragment.html",
        {"request": request, "neglected": neglected, "at_risk": at_risk}
    )


@router.get("/api/views/manage-list", response_class=HTMLResponse)
async def manage_list_fragment(
    request: Request,
    type: str = "task",
    status: Optional[str] = None,
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db)
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    if type == "task":
        query = select(Task)
        if status:
            query = query.where(Task.status == status)
        query = query.order_by(Task.created_at.desc())
        res = await db.execute(query)
        items = res.scalars().all()
    elif type == "goal":
        query = select(Goal)
        if status:
            query = query.where(Goal.status == status)
        query = query.order_by(Goal.created_at.desc())
        res = await db.execute(query)
        items = res.scalars().all()
    elif type == "commitment":
        query = select(Commitment)
        if status:
            query = query.where(Commitment.status == status)
        query = query.order_by(Commitment.created_at.desc())
        res = await db.execute(query)
        items = res.scalars().all()
    else:
        items = []

    return templates.TemplateResponse(
        "manage_list_fragment.html",
        {"request": request, "items": items, "type": type}
    )


@router.post("/api/views/manage/create")
async def manage_create(
    request: Request,
    type: str,
    title: str = Form(...),
    description: Optional[str] = Form(None),
    priority: Optional[str] = Form(None),
    status: Optional[str] = Form(None),
    due_date: Optional[str] = Form(None),
    target_date: Optional[str] = Form(None),
    committed_to: Optional[str] = Form(None),
    deadline: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings)
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    try:
        if type == "task":
            due_dt = datetime.fromisoformat(due_date) if due_date else None
            item = Task(
                title=title,
                description=description,
                priority=priority or "medium",
                status=status or "todo",
                due_date=due_dt
            )
            db.add(item)
        elif type == "goal":
            target_dt = datetime.fromisoformat(target_date) if target_date else None
            item = Goal(
                title=title,
                description=description,
                priority=priority or "medium",
                status=status or "active",
                target_date=target_dt
            )
            db.add(item)
        elif type == "commitment":
            deadline_dt = datetime.fromisoformat(deadline) if deadline else None
            item = Commitment(
                title=title,
                description=description,
                committed_to=committed_to,
                status=status or "pending",
                deadline=deadline_dt
            )
            db.add(item)
            
        await db.commit()
        
        # Return header to trigger HTMX list reload
        res = Response(status_code=204)
        res.headers["HX-Trigger"] = "refreshItems"
        return res
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=422, detail=f"Failed to create item: {str(e)}")


@router.post("/api/views/manage/update-status")
async def manage_update_status(
    request: Request,
    type: str,
    id: str,
    status: str,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings)
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    try:
        item_uuid = uuid.UUID(id)
        if type == "task":
            res = await db.execute(select(Task).where(Task.id == item_uuid))
            item = res.scalar_one_or_none()
            if item:
                item.status = status
        elif type == "goal":
            res = await db.execute(select(Goal).where(Goal.id == item_uuid))
            item = res.scalar_one_or_none()
            if item:
                item.status = status
        elif type == "commitment":
            res = await db.execute(select(Commitment).where(Commitment.id == item_uuid))
            item = res.scalar_one_or_none()
            if item:
                item.status = status
                
        await db.commit()
        res = Response(status_code=204)
        res.headers["HX-Trigger"] = "refreshItems"
        return res
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=422, detail=f"Failed to update status: {str(e)}")


@router.delete("/api/views/manage/delete")
async def manage_delete(
    request: Request,
    type: str,
    id: str,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings)
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    try:
        item_uuid = uuid.UUID(id)
        if type == "task":
            res = await db.execute(select(Task).where(Task.id == item_uuid))
            item = res.scalar_one_or_none()
            if item:
                item.status = "archived"  # Soft delete
        elif type == "goal":
            res = await db.execute(select(Goal).where(Goal.id == item_uuid))
            item = res.scalar_one_or_none()
            if item:
                item.status = "archived"  # Soft delete
        elif type == "commitment":
            res = await db.execute(select(Commitment).where(Commitment.id == item_uuid))
            item = res.scalar_one_or_none()
            if item:
                item.status = "cancelled"  # Soft delete
                
        await db.commit()
        res = Response(status_code=204)
        res.headers["HX-Trigger"] = "refreshItems"
        return res
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=422, detail=f"Failed to delete/archive item: {str(e)}")


@router.get("/api/views/preferences-list", response_class=HTMLResponse)
async def preferences_list(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings)
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    query = select(UserPreference).order_by(UserPreference.key.asc())
    res = await db.execute(query)
    prefs = res.scalars().all()
    return templates.TemplateResponse("preferences_list_fragment.html", {"request": request, "prefs": prefs})


@router.post("/api/views/preferences/save")
async def preferences_save(
    request: Request,
    key: str = Form(...),
    value: str = Form(...),
    category: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings)
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    try:
        # Attempt to parse value as JSON
        try:
            parsed_val = json.loads(value)
        except json.JSONDecodeError:
            # Fall back to raw string
            parsed_val = value
            
        # Check if exists
        res = await db.execute(select(UserPreference).where(UserPreference.key == key))
        pref = res.scalar_one_or_none()
        if pref:
            pref.value = parsed_val
            if category:
                pref.category = category
        else:
            pref = UserPreference(key=key, value=parsed_val, category=category)
            db.add(pref)
            
        await db.commit()
        res = Response(status_code=204)
        res.headers["HX-Trigger"] = "refreshPrefs"
        return res
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=422, detail=f"Failed to save preference: {str(e)}")


@router.delete("/api/views/preferences/delete")
async def preferences_delete(
    request: Request,
    key: str,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings)
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    try:
        res = await db.execute(select(UserPreference).where(UserPreference.key == key))
        pref = res.scalar_one_or_none()
        if pref:
            await db.delete(pref)
            await db.commit()
            
        res = Response(status_code=204)
        res.headers["HX-Trigger"] = "refreshPrefs"
        return res
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=422, detail=f"Failed to delete preference: {str(e)}")


@router.get("/api/views/calendar-fragment", response_class=HTMLResponse)
async def calendar_fragment_endpoint(
    request: Request,
    settings: Settings = Depends(get_settings)
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    token_path = settings.GOOGLE_CALENDAR_TOKEN_PATH
    connected = os.path.exists(token_path)
    email = None
    
    if connected:
        try:
            with open(token_path, "r") as f:
                token_data = json.load(f)
            email = token_data.get("email") or token_data.get("client_email")
        except Exception:
            connected = False
            
    return templates.TemplateResponse(
        "calendar_fragment.html",
        {"request": request, "connected": connected, "email": email}
    )


@router.delete("/api/views/calendar/disconnect")
async def calendar_disconnect_endpoint(
    request: Request,
    settings: Settings = Depends(get_settings)
):
    auth_state = check_auth(request, settings)
    if auth_state != "authenticated":
        raise HTTPException(status_code=401, detail="Unauthorized")
        
    token_path = settings.GOOGLE_CALENDAR_TOKEN_PATH
    if os.path.exists(token_path):
        os.remove(token_path)
        
    res = Response(status_code=204)
    res.headers["HX-Trigger"] = "refreshCalendar"
    return res
