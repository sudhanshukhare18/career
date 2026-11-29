# main.py
import os
import random
import requests
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import List

from fastapi import FastAPI, UploadFile, File, Form, Request, HTTPException, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage



from workflow import run_career_analysis, llm
from schema import AssessmentQuiz, SubmissionItem
from database import (
    create_user,
    get_user_by_email,
    verify_password,
    save_candidate_state,
    get_latest_report_by_user,
    get_all_reports_by_user,
    save_assessment_result,
    get_assessment_results,
    create_attempt,
    get_attempt,
    mark_attempt_submitted,
)
from auth import create_access_token, get_current_user_email
from levels import compute_levels, PASS_MARK
from admin import router as admin_router


N8N_ASSESSMENT_WEBHOOK_URL ="http://localhost:5678/webhook-test/assessment-completed"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = FastAPI(title="Career & Skill Gap Analysis")
app.include_router(admin_router)   # admin role is stored on the user document in MongoDB (see seed_admin.py)

app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


DIFFICULTY_WEIGHTS = {"easy": 1, "medium": 2, "hard": 3}
QUESTIONS_PER_DIFFICULTY = 10

MIN_QUESTIONS = 20 

#  Auth Routes 

@app.get("/signup", response_class=HTMLResponse)
async def signup_page(request: Request):
    return templates.TemplateResponse(request=request, name="signup.html")

@app.post("/signup")
async def handle_signup(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...)
):
    user = create_user(name, email, password)
    if not user:
        return templates.TemplateResponse(
            request=request,
            name="signup.html",
            context={"error": "An account with this email already exists."}
        )
    token = create_access_token(data={"sub": user["email"]})
    response = RedirectResponse(url="/onboarding", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(key="access_token", value=token, httponly=True)
    return response

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="login.html")

@app.post("/login")
async def handle_login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...)
):
    user = get_user_by_email(email)
    if not user or not verify_password(password, user["password_hash"]):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "Invalid email or password."}
        )
    token = create_access_token(data={"sub": user["email"]})
    dest = "/admin" if user.get("role") == "admin" else "/dashboard"
    response = RedirectResponse(url=dest, status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(key="access_token", value=token, httponly=True)
    return response

@app.get("/logout")
async def logout():
    response = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie("access_token")
    return response

# Onboarding & Root

@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    token = request.cookies.get("access_token")
    if token:
        return RedirectResponse(url="/dashboard")
    return RedirectResponse(url="/login")

@app.get("/onboarding", response_class=HTMLResponse)
async def onboarding_page(request: Request):
    get_current_user_email(request)
    return templates.TemplateResponse(request=request, name="onboarding.html")

@app.post("/analyze")
async def analyze_and_onboard(
    request: Request,
    resume: UploadFile = File(...),
    goal: str = Form(...)
):
    user_email = get_current_user_email(request)

    if not resume.filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF format resumes are accepted.")

    request_id = uuid.uuid4().int % 100000
    temp_filename = f"{uuid.uuid4()}_{resume.filename}"
    temp_pdf_path = os.path.join(UPLOAD_DIR, temp_filename)

    try:
        with open(temp_pdf_path, "wb") as buffer:
            shutil.copyfileobj(resume.file, buffer)

        
        final_state = run_career_analysis(resume_path=temp_pdf_path, goal=goal, candidate_id=request_id)

        
        save_candidate_state(final_state, user_email=user_email)

        
        return RedirectResponse(url="/dashboard", status_code=status.HTTP_303_SEE_OTHER)

    finally:
        if os.path.exists(temp_pdf_path):
            os.remove(temp_pdf_path)

#

# ----------------- Dashboard & Module pages -----------------

def enrich_gaps(gaps: list, levels: list) -> list:
    """
    Links each skill gap to the roadmap level that teaches it. When that level is passed the
    gap counts as cleared and its proficiency rises to the level's best score, so overall
    readiness grows as the learner moves up the levels.
    """
    enriched = []
    for g in gaps:
        g = dict(g)
        name = (g.get("skill") or "").lower()
        match = None
        for lv in levels:
            ln = lv["name"].lower()
            if ln and name and (ln in name or name in ln):
                match = lv
                break
        base = g.get("completion_percentage", 0) or 0
        cleared = bool(match and match["status"] == "passed")
        g["level"] = match["number"] if match else None
        g["level_name"] = match["name"] if match else None
        g["cleared"] = cleared
        g["current_pct"] = max(base, round(match["best"])) if cleared and match["best"] is not None else base
        enriched.append(g)
    return enriched

def build_context(user_email: str):
    """Collects everything the dashboard and module pages need. Returns None if no report yet."""
    report = get_latest_report_by_user(user_email)
    if not report:
        return None

    user = get_user_by_email(user_email)
    gaps = (report.get("skill_gap_analysis") or {}).get("gaps") or []
    roadmap = (report.get("learning_roadmap") or {}).get("skills") or []
    details = report.get("resume_details") or {}
    projects = details.get("projects") or []
    github = report.get("github_data") or {}
    repos = github.get("repos") or []
    results = get_assessment_results(user_email, limit=500)
    levels = compute_levels(roadmap, results)

    gaps = enrich_gaps(gaps, levels)
    readiness = round(sum(g["current_pct"] for g in gaps) / len(gaps)) if gaps else 0
    resource_count = sum(len(s.get("learning_resource_recommendation") or []) for s in roadmap)
    levels_passed = sum(1 for lv in levels if lv["status"] == "passed")
    current = next((lv for lv in levels if lv["status"] == "current"), None)
    next_level = levels[current["number"]] if current and current["number"] < len(levels) else None
    best_scores = [lv["best"] for lv in levels if lv["best"] is not None]
    avg_best = round(sum(best_scores) / len(best_scores)) if best_scores else None
    gaps_cleared = sum(1 for g in gaps if g["cleared"])
    journey_percent = round(levels_passed / len(levels) * 100) if levels else 0

    return {
        "user": user,
        "report": report,
        "details": details,
        "gaps": gaps,
        "roadmap": roadmap,
        "projects": projects,
        "github": github,
        "repos": repos,
        "results": results,
        "levels": levels,
        "current_level": current,
        "next_level": next_level,
        "pass_mark": PASS_MARK,
        "stats": {
            "readiness": readiness,
            "gap_count": len(gaps),
            "roadmap_count": len(roadmap),
            "resource_count": resource_count,
            "project_count": len(projects),
            "repo_count": len(repos),
            "assess_count": len(results),
            "levels_total": len(levels),
            "levels_passed": levels_passed,
            "journey_percent": journey_percent,
            "avg_best": avg_best,
            "gaps_cleared": gaps_cleared,
        },
    }

def module_page(request: Request, template: str, active: str):
    user_email = get_current_user_email(request)
    ctx = build_context(user_email)
    if ctx is None:
        return RedirectResponse(url="/onboarding")
    ctx["active"] = active
    return templates.TemplateResponse(request=request, name=template, context=ctx)

@app.get("/dashboard", response_class=HTMLResponse)
async def personal_dashboard(request: Request):
    return module_page(request, "dashboard.html", "dashboard")

@app.get("/skill-gaps", response_class=HTMLResponse)
async def skill_gaps_page(request: Request):
    return module_page(request, "skill_gaps.html", "skill-gaps")

@app.get("/roadmap", response_class=HTMLResponse)
async def roadmap_page(request: Request):
    return module_page(request, "roadmap.html", "roadmap")

@app.get("/resources", response_class=HTMLResponse)
async def resources_page(request: Request):
    return module_page(request, "resources.html", "resources")

@app.get("/level/{number}", response_class=HTMLResponse)
async def level_page(request: Request, number: int):
    user_email = get_current_user_email(request)
    ctx = build_context(user_email)
    if ctx is None:
        return RedirectResponse(url="/onboarding")
    levels = ctx["levels"]
    if not (1 <= number <= len(levels)):
        return RedirectResponse(url="/roadmap")
    ctx.update(
        active="roadmap",
        lv=levels[number - 1],
        prev_lv=levels[number - 2] if number > 1 else None,
        next_lv=levels[number] if number < len(levels) else None,
    )
    return templates.TemplateResponse(request=request, name="level.html", context=ctx)

@app.get("/profile", response_class=HTMLResponse)
async def profile_page(request: Request):
    return module_page(request, "profile.html", "profile")

@app.get("/projects", response_class=HTMLResponse)
async def projects_page(request: Request):
    return module_page(request, "projects.html", "projects")

@app.get("/assessment", response_class=HTMLResponse)
async def assessment_page(request: Request):
    return module_page(request, "assessment.html", "assessment")

@app.get("/chat", response_class=HTMLResponse)
async def chat_page(request: Request):
    return module_page(request, "chat.html", "chat")

@app.get("/report/full", response_class=HTMLResponse)
async def full_report_view(request: Request):
    return module_page(request, "report.html", "report")

# ----------------- Assessment API -----------------

DIFFICULTY_GUIDE = {
    "easy": "EASY: definitions, terminology and basic syntax a beginner should know.",
    "medium": "MEDIUM: applying concepts, reading short code or scenarios, choosing the right approach.",
    "hard": "HARD: edge cases, debugging, performance and design trade-offs that need real experience.",
}

QUIZ_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "You write practical multiple-choice quizzes for job candidates. Create exactly {count} questions "
     "at this difficulty level -> {guide} "
     "Cover varied sub-topics of the skill; do not repeat the same idea. "
     "Each question has exactly 4 options and exactly one correct option. correct_option is the 0-based "
     "index of the correct option. Do not number or letter the options. Keep each explanation to one short sentence. "
     "Use ids 0 to {last_id}."),
    ("human", "Skill: {skill}\nTarget role: {goal}")
])

def generate_difficulty_questions(skill: str, goal: str, difficulty: str) -> list:
    """One LLM call -> up to 10 validated questions for a single difficulty."""
    try:
        quiz = (QUIZ_PROMPT | llm.with_structured_output(AssessmentQuiz)).invoke({
            "count": QUESTIONS_PER_DIFFICULTY,
            "last_id": QUESTIONS_PER_DIFFICULTY - 1,
            "guide": DIFFICULTY_GUIDE[difficulty],
            "skill": skill,
            "goal": goal,
        })
    except Exception:
        return []

    questions = []
    for q in quiz.model_dump()["questions"]:
        options = q.get("options") or []
        if len(options) < 2 or not (0 <= q["correct_option"] < len(options)):
            continue
        # Shuffle options so the correct answer isn't biased toward one position.
        correct_text = options[q["correct_option"]]
        shuffled = options[:]
        random.shuffle(shuffled)
        questions.append({
            "difficulty": difficulty,
            "question": q["question"],
            "options": shuffled,
            "correct_option": shuffled.index(correct_text),
            "explanation": q.get("explanation", ""),
        })
    return questions[:QUESTIONS_PER_DIFFICULTY]

class StartRequest(BaseModel):
    skill: str

@app.post("/api/assessment/start")
def start_assessment(request: Request, payload: StartRequest):
    user_email = get_current_user_email(request)
    ctx = build_context(user_email)
    if ctx is None:
        raise HTTPException(status_code=400, detail="Upload your resume first.")

    wanted = payload.skill.strip().lower()
    level = next((lv for lv in ctx["levels"] if lv["name"].lower() == wanted), None)
    if level is None:
        raise HTTPException(status_code=400, detail="Choose a level from your roadmap.")
    if level["status"] == "locked":
        raise HTTPException(status_code=403, detail="This level is locked. Pass the previous level first.")

    goal = ctx["report"].get("goal", "")
    difficulties = list(DIFFICULTY_WEIGHTS.keys())
    with ThreadPoolExecutor(max_workers=3) as pool:
        batches = list(pool.map(lambda d: generate_difficulty_questions(level["name"], goal, d), difficulties))

    # Merge, drop duplicate questions, keep difficulty order (easy -> medium -> hard).
    seen, questions = set(), []
    for batch in batches:
        for q in batch:
            key = q["question"].strip().lower()
            if key in seen:
                continue
            seen.add(key)
            questions.append(q)

    if len(questions) < MIN_QUESTIONS:
        raise HTTPException(status_code=502, detail="Could not generate the assessment. Please try again.")

    for i, q in enumerate(questions):
        q["id"] = i

    attempt_id = uuid.uuid4().hex
    create_attempt(attempt_id, user_email, level["name"], questions)

    return {
        "attempt_id": attempt_id,
        "skill": level["name"],
        "level": level["number"],
        "pass_mark": PASS_MARK,
        "questions": [
            {"id": q["id"], "difficulty": q["difficulty"], "question": q["question"], "options": q["options"]}
            for q in questions
        ],
    }

class SubmitRequest(BaseModel):
    attempt_id: str
    answers: List[SubmissionItem]

@app.post("/api/assessment/submit")
def submit_assessment(request: Request, payload: SubmitRequest):
    user_email = get_current_user_email(request)
    attempt = get_attempt(payload.attempt_id, user_email)
    if not attempt:
        raise HTTPException(status_code=404, detail="Assessment not found. Please start it again.")
    if attempt.get("submitted"):
        raise HTTPException(status_code=400, detail="This assessment was already submitted.")

    chosen = {a.question_id: a.selected_option for a in payload.answers}
    earned = possible = correct_count = 0
    breakdown = {d: {"correct": 0, "total": 0} for d in DIFFICULTY_WEIGHTS}
    review = []

    for q in attempt["questions"]:
        weight = DIFFICULTY_WEIGHTS[q["difficulty"]]
        selected = chosen.get(q["id"])
        is_correct = selected == q["correct_option"]
        possible += weight
        breakdown[q["difficulty"]]["total"] += 1
        if is_correct:
            earned += weight
            correct_count += 1
            breakdown[q["difficulty"]]["correct"] += 1
        review.append({
            "difficulty": q["difficulty"],
            "question": q["question"],
            "options": q["options"],
            "selected": selected,
            "correct": q["correct_option"],
            "is_correct": is_correct,
            "explanation": q.get("explanation", ""),
        })

    normalized = round(earned / possible * 100, 1) if possible else 0.0
    passed = normalized >= PASS_MARK
    total = len(attempt["questions"])

    mark_attempt_submitted(payload.attempt_id)
    save_assessment_result(user_email, attempt["skill"], correct_count, total,
                           normalized=normalized, passed=passed, breakdown=breakdown)

    # Work out what unlocks next
    next_level = None
    all_done = False
    ctx = build_context(user_email)
    if ctx:
        if passed:
            current = ctx["current_level"]
            if current:
                next_level = current["name"]
            else:
                all_done = True

    if N8N_ASSESSMENT_WEBHOOK_URL:
        email_payload = {
            "email": user_email,
            "skill": attempt["skill"],
            "correct": correct_count,
            "total": total,
            "normalized": normalized,
            "pass_mark": PASS_MARK,
            "passed": passed,
            "breakdown": breakdown,
            "next_level": next_level,
            "all_done": all_done,
        }

        try:
            response = requests.post(
                N8N_ASSESSMENT_WEBHOOK_URL,
                json=email_payload,
                
                timeout=5,
            )
            response.raise_for_status()

        except requests.RequestException as exc:
            
            print(f"Assessment email workflow failed: {exc}")

    return {
        "skill": attempt["skill"],
        "correct": correct_count,
        "total": total,
        "normalized": normalized,
        "pass_mark": PASS_MARK,
        "passed": passed,
        "breakdown": breakdown,
        "next_level": next_level,
        "all_done": all_done,
        "review": review,
    }

# ----------------- Chatbot API -----------------

class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    message: str
    history: List[ChatMessage] = []

def build_chat_context(report: dict, levels: list) -> str:
    details = report.get("resume_details") or {}
    gaps = (report.get("skill_gap_analysis") or {}).get("gaps") or []
    roadmap = (report.get("learning_roadmap") or {}).get("skills") or []
    projects = details.get("projects") or []

    gap_lines = "\n".join(
        f"- {g.get('skill')}: {g.get('completion_percentage')}% ({g.get('comment')})" for g in gaps
    ) or "None identified"
    roadmap_lines = "\n".join(
        f"- {s.get('skill_to_learn')} ({s.get('time_expected')})" for s in roadmap
    ) or "None"
    project_lines = "\n".join(f"- {p.get('name')}: {p.get('technologies')}" for p in projects) or "None"
    level_lines = "\n".join(
        f"- Level {lv['number']} {lv['name']}: {lv['status']}"
        + (f" (best score {lv['best']})" if lv["best"] is not None else "")
        for lv in levels
    ) or "None"

    return (
        "You are a friendly, practical level tutor inside a career readiness app. When asked, teach the topics of the "
        "candidate's CURRENT level step by step, give short practice questions (never the real assessment questions) "
        "and explain mistakes clearly. "
        "Learning is incremental: the candidate passes a 30-question assessment (normalized score "
        f"{PASS_MARK}+ to pass) to unlock the next level. "
        "Answer using the candidate data below. Keep answers concise and actionable, using short paragraphs "
        "or short bullet lists. If something is not in the data, say so instead of guessing.\n\n"
        f"Target role: {report.get('goal')}\n"
        f"Education: {details.get('education')}\n"
        f"Skills: {details.get('skills')}\n"
        f"Certifications: {details.get('certifications')}\n"
        f"Projects:\n{project_lines}\n"
        f"Skill gaps (current proficiency):\n{gap_lines}\n"
        f"Learning roadmap:\n{roadmap_lines}\n"
        f"Level progress (the first level not yet passed is the CURRENT level):\n{level_lines}\n"
        f"Skill gap summary: {(report.get('skill_gap_analysis') or {}).get('analysis_summary')}\n"
    )

@app.post("/api/chat")
def chat(request: Request, payload: ChatRequest):
    user_email = get_current_user_email(request)
    ctx = build_context(user_email)
    if ctx is None:
        raise HTTPException(status_code=400, detail="Upload your resume first.")

    message = payload.message.strip()[:2000]
    if not message:
        raise HTTPException(status_code=400, detail="Message is empty.")

    messages = [SystemMessage(content=build_chat_context(ctx["report"], ctx["levels"]))]
    for m in payload.history[-10:]:
        content = m.content[:2000]
        messages.append(AIMessage(content=content) if m.role == "assistant" else HumanMessage(content=content))
    messages.append(HumanMessage(content=message))

    try:
        reply = llm.invoke(messages).content
    except Exception:
        raise HTTPException(status_code=502, detail="The assistant is unavailable right now. Please try again.")
    return {"reply": reply}
