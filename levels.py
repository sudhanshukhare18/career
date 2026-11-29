# levels.py
# Shared by main.py (learner app) and admin.py. Keep this file free of imports from main.py.

# Normalized score (0-100) needed to pass a level and unlock the next one.
PASS_MARK = 75


def compute_levels(roadmap: list, results: list) -> list:
    """
    Every roadmap skill is a level. Level 1 is open; each next level unlocks only
    after the previous one has been passed (normalized score >= PASS_MARK).
    status: passed | current | locked
    """
    passed_skills = set()
    best = {}
    attempts = {}
    for r in results:
        key = (r.get("skill") or "").lower()
        score = r.get("normalized", 0) or 0
        attempts[key] = attempts.get(key, 0) + 1
        best[key] = max(best.get(key, 0), score)
        if r.get("passed"):
            passed_skills.add(key)

    levels = []
    blocked = False
    for i, step in enumerate(roadmap):
        name = step.get("skill_to_learn") or f"Level {i + 1}"
        key = name.lower()
        if key in passed_skills:
            state = "passed"
        elif not blocked:
            state = "current"
            blocked = True
        else:
            state = "locked"
        history = [r for r in results if (r.get("skill") or "").lower() == key]   # newest first
        levels.append({
            "number": i + 1,
            "name": name,
            "status": state,
            "best": round(best[key], 1) if key in best else None,
            "attempts": attempts.get(key, 0),
            "time_expected": step.get("time_expected"),
            "effect": step.get("effect"),
            "completion": step.get("completion"),
            "prereq": step.get("locked_skill") or [],
            "resources": step.get("learning_resource_recommendation") or [],
            "last": history[0].get("normalized") if history else None,
            "history": history[:5],
        })
    return levels
