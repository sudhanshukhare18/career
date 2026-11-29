import os
import re
from datetime import datetime, timedelta
from urllib.parse import urlencode, quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from auth import get_current_user_email
from database import (
    users_collection, reports_collection, results_collection, attempts_collection,
    get_user_by_email, get_latest_report_by_user, get_assessment_results,
)
from levels import compute_levels, PASS_MARK

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates", "admin"))

GRADED = {"normalized": {"$exists": True}}   # skips results from the old 5-question quiz
ROLES = ("learner", "admin")


PATHS = {
    "genai":        {"goal": "Generative AI Engineer", "label": "Generative AI", "blurb": "LLMs, RAG and agents",   "color": "c-indigo"},
    "data-science": {"goal": "Data Scientist",         "label": "Data Science",  "blurb": "ML, statistics, analysis", "color": "c-teal"},
    "mern":         {"goal": "MERN Developer",         "label": "MERN Stack",    "blurb": "Full-stack web apps",     "color": "c-violet"},
    "hybrid":       {"goal": "Hybrid",                 "label": "Hybrid",        "blurb": "Data Science + GenAI",    "color": "c-amber"},
}
GOAL_TO_SLUG = {m["goal"]: s for s, m in PATHS.items()}

def require_admin(request: Request) -> dict:
    email = get_current_user_email(request)          # redirects to /login if not signed in
    user = get_user_by_email(email)
    if not user or user.get("role") != "admin":      # role is read from the DB, never the token
        raise HTTPException(status_code=307, headers={"Location": "/dashboard"})
    return user




router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])

def render(request: Request, name: str, admin: dict, active: str, **ctx):
    ctx.update(
        admin=admin, active=active, pass_mark=PASS_MARK,
        msg=request.query_params.get("msg"),
        kind=request.query_params.get("kind", "ok"),
    )
    return templates.TemplateResponse(request=request, name=name, context=ctx)

def flash(url: str, msg: str, kind: str = "ok") -> RedirectResponse:
    return RedirectResponse(url=f"{url}?{urlencode({'msg': msg, 'kind': kind})}", status_code=303)



def user_progress(email: str) -> dict:
    report = get_latest_report_by_user(email)
    roadmap = ((report or {}).get("learning_roadmap") or {}).get("skills") or []
    results = get_assessment_results(email, limit=500)
    levels = compute_levels(roadmap, results)
    return {
        "report": report,
        "levels": levels,
        "results": results,
        "total": len(levels),
        "passed": sum(1 for lv in levels if lv["status"] == "passed"),
        "current": next((lv for lv in levels if lv["status"] == "current"), None),
        "attempts": sum(1 for r in results if "normalized" in r),
    }

def level_stats() -> list:
    rows = results_collection.aggregate([
        {"$match": GRADED},
        {"$group": {
            "_id": "$skill",
            "attempts": {"$sum": 1},
            "avg": {"$avg": "$normalized"},
            "passes": {"$sum": {"$cond": ["$passed", 1, 0]}},
            "users": {"$addToSet": "$user_email"},
        }},
        {"$sort": {"attempts": -1}},
    ])
    return [{
        "skill": r["_id"],
        "attempts": r["attempts"],
        "avg": round(r["avg"], 1),
        "passes": r["passes"],
        "pass_rate": round(r["passes"] / r["attempts"] * 100),
        "users": len(r["users"]),
    } for r in rows]


def latest_goal_by_user() -> dict:
    """email -> {goal, last_upload}, using each user's most recent report."""
    rows = reports_collection.aggregate([
        {"$sort": {"created_at": -1}},
        {"$group": {"_id": "$user_email", "goal": {"$first": "$goal"}, "last_upload": {"$first": "$created_at"}}},
    ])
    return {r["_id"]: {"goal": r["goal"], "last_upload": r["last_upload"]} for r in rows}


def activity_by_user() -> dict:
    """email -> {attempts, passes, last} over graded assessments."""
    rows = results_collection.aggregate([
        {"$match": GRADED},
        {"$group": {"_id": "$user_email", "attempts": {"$sum": 1},
                    "passes": {"$sum": {"$cond": ["$passed", 1, 0]}}, "last": {"$max": "$created_at"}}},
    ])
    return {r["_id"]: r for r in rows}


def path_summaries(goals: dict, acts: dict) -> list:
    week_ago = datetime.utcnow() - timedelta(days=7)
    cards = []
    for slug, meta in PATHS.items():
        emails = [e for e, g in goals.items() if g["goal"] == meta["goal"]]
        attempts = sum(acts.get(e, {}).get("attempts", 0) for e in emails)
        passes = sum(acts.get(e, {}).get("passes", 0) for e in emails)
        active = sum(1 for e in emails if acts.get(e, {}).get("last", datetime.min) >= week_ago)
        cards.append({**meta, "slug": slug, "learners": len(emails), "active": active,
                      "pass_rate": round(passes / attempts * 100) if attempts else None})
    return cards


def user_activity(email: str, user: dict) -> list:
    """Everything this learner has done, newest first."""
    ev = []
    if user.get("created_at"):
        ev.append({"when": user["created_at"], "type": "account", "title": "Account created", "detail": ""})
    for r in reports_collection.find({"user_email": email}, {"_id": 0, "goal": 1, "created_at": 1}):
        ev.append({"when": r.get("created_at"), "type": "resume", "title": "Resume analysed",
                   "detail": f"Target path: {r.get('goal')}"})
    for r in results_collection.find({"user_email": email, **GRADED}, {"_id": 0}):
        ok = r.get("passed")
        ev.append({"when": r.get("created_at"), "type": "pass" if ok else "fail",
                   "title": f"Assessment: {r['skill']}",
                   "detail": f"{r['normalized']} / 100 · {'Passed' if ok else 'Not passed'}"})
    for a in attempts_collection.find({"user_email": email, "submitted": False}, {"_id": 0, "questions": 0}):
        ev.append({"when": a.get("created_at"), "type": "started", "title": f"Started assessment: {a['skill']}",
                   "detail": "Not submitted"})
    ev = [e for e in ev if e["when"]]
    return sorted(ev, key=lambda e: e["when"], reverse=True)



@router.get("/users", response_class=HTMLResponse)
def users_page(request: Request, q: str = "", admin: dict = Depends(require_admin)):
    query = {}
    if q.strip():
        pat = {"$regex": re.escape(q.strip()), "$options": "i"}
        query = {"$or": [{"name": pat}, {"email": pat}]}

    rows = []
    # One lookup per user is fine for a few hundred learners; switch to an aggregation if it gets slow.
    for u in users_collection.find(query, {"_id": 0, "password_hash": 0}).sort("created_at", -1).limit(200):
        p = user_progress(u["email"])
        rows.append({
            **u,
            "role": u.get("role", "learner"),
            "goal": (p["report"] or {}).get("goal"),
            "passed": p["passed"],
            "total": p["total"],
            "attempts": p["attempts"],
        })
    return render(request, "users.html", admin, "users", rows=rows, q=q)


@router.get("", response_class=HTMLResponse)
def overview(request: Request, admin: dict = Depends(require_admin)):
    stats = level_stats()
    attempts = sum(s["attempts"] for s in stats)
    passes = sum(s["passes"] for s in stats)
    goals, acts = latest_goal_by_user(), activity_by_user()
    totals = {
        "users": users_collection.count_documents({"role": {"$ne": "admin"}}),
        "no_path": users_collection.count_documents({"email": {"$nin": list(goals)}, "role": {"$ne": "admin"}}),
        "attempts": attempts,
        "pass_rate": round(passes / attempts * 100) if attempts else None,
        "avg_score": round(sum(s["avg"] * s["attempts"] for s in stats) / attempts, 1) if attempts else None,
    }
    recent = list(results_collection.find(GRADED, {"_id": 0}).sort("created_at", -1).limit(10))
    return render(request, "overview.html", admin, "overview",
                  paths=path_summaries(goals, acts), totals=totals, recent=recent)


@router.get("/paths/{slug}", response_class=HTMLResponse)
def path_page(request: Request, slug: str, q: str = "", admin: dict = Depends(require_admin)):
    meta = PATHS.get(slug)
    if not meta:
        return flash("/admin", "Unknown path.", "error")
    goals, acts = latest_goal_by_user(), activity_by_user()
    emails = [e for e, g in goals.items() if g["goal"] == meta["goal"]]

    query = {"email": {"$in": emails}}
    if q.strip():
        pat = {"$regex": re.escape(q.strip()), "$options": "i"}
        query["$or"] = [{"name": pat}, {"email": pat}]

    rows = []
    for u in users_collection.find(query, {"_id": 0, "password_hash": 0}):
        p = user_progress(u["email"])          # only runs for this path's learners
        a = acts.get(u["email"], {})
        rows.append({**u, "passed": p["passed"], "total": p["total"],
                     "current": p["current"]["name"] if p["current"] else None,
                     "attempts": a.get("attempts", 0),
                     "last_active": a.get("last") or goals[u["email"]]["last_upload"]})
    rows.sort(key=lambda r: r["last_active"] or datetime.min, reverse=True)
    return render(request, "path.html", admin, "paths", meta=meta, slug=slug, rows=rows, q=q)


@router.get("/users/{email}", response_class=HTMLResponse)
def user_detail(request: Request, email: str, admin: dict = Depends(require_admin)):
    user = get_user_by_email(email)
    if not user:
        return flash("/admin/users", "User not found.", "error")
    user = {k: v for k, v in user.items() if k not in ("_id", "password_hash")}
    user.setdefault("role", "learner")
    p = user_progress(user["email"])
    goal = (p["report"] or {}).get("goal")
    return render(request, "user_detail.html", admin, "users",
                  u=user, progress=p, goal=goal, path_slug=GOAL_TO_SLUG.get(goal),
                  activity=user_activity(user["email"], user), is_self=(user["email"] == admin["email"]))


@router.get("/levels", response_class=HTMLResponse)
def levels_page(request: Request, admin: dict = Depends(require_admin)):
    return render(request, "levels.html", admin, "levels", levels=level_stats())



@router.post("/users/{email}/role")
def set_role(email: str, role: str = Form(...), admin: dict = Depends(require_admin)):
    email = email.lower()
    back = f"/admin/users/{quote(email)}"
    if role not in ROLES:
        return flash(back, "Unknown role.", "error")
    if email == admin["email"]:
        return flash(back, "You can't change your own role.", "error")
    if users_collection.update_one({"email": email}, {"$set": {"role": role}}).matched_count == 0:
        return flash("/admin/users", "User not found.", "error")
    return flash(back, f"Role set to {role}.")


@router.post("/users/{email}/reset")
def reset_progress(email: str, skill: str = Form(""), admin: dict = Depends(require_admin)):
    """Empty skill = reset every level for this user."""
    email = email.lower()
    flt = {"user_email": email}
    if skill:
        flt["skill"] = skill
    removed = results_collection.delete_many(flt).deleted_count
    attempts_collection.delete_many(flt)
    return flash(f"/admin/users/{quote(email)}", f"Reset {skill or 'all levels'}: {removed} result(s) removed.")


@router.post("/users/{email}/delete")
def delete_user(email: str, confirm: str = Form(""), admin: dict = Depends(require_admin)):
    email = email.lower()
    back = f"/admin/users/{quote(email)}"
    if email == admin["email"]:
        return flash(back, "You can't delete your own account.", "error")
    if confirm.strip().lower() != email:
        return flash(back, "Type the user's email to confirm deletion.", "error")
    for col in (results_collection, attempts_collection, reports_collection):
        col.delete_many({"user_email": email})
    users_collection.delete_one({"email": email})
    return flash("/admin/users", f"Deleted {email}.")
