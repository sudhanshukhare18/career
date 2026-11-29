from fastmcp import FastMCP
import os
from datetime import datetime
from pymongo import MongoClient
from dotenv import load_dotenv
from typing import Any, Dict, List
mcp = FastMCP("C_R")

MONGO_URI = os.getenv("MONGO_URI")
DB_NAME = "retailops"

client = MongoClient(MONGO_URI)
db = client[DB_NAME]
reports_collection = db["candidate_reports"]
users_collection = db["users"]


@mcp.tool()
def get_skills_to_complete(usermail:str) -> List[Dict[str,Any]] :
    """Fetches the pending/uncompleted skills from the candidate's learning roadmap.

    Args:
        usermail: The email address of the user.

    Returns:
        A list of skill objects that have not yet been completed.
    """

    user = users_collection.find_one({"email":usermail})

    if not user:
        return[]

    report =reports_collection.find_one(
        {"$or":[{"user_id":user["_id"]},{"id":user.get("id")}]}
    )
    if not report:
        report = reports_collection.find_one({"email":usermail})

    if not report:
        return []


    roadmap=report.get("learning_roadmap",{})
    skills=roadmap.get("skills",[])
    skills_to_complete = [
        skill
        for skill in skills
        ifstr(skill.get("completion","")).strip().lower()
        not in {"completed","done","100%","true"}
    ]

    return skills_to_complete