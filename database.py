# database.py
import os
from datetime import datetime
from pymongo import MongoClient
from dotenv import load_dotenv
from passlib.context import CryptContext

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI")
DB_NAME = "retailops"

client = MongoClient(MONGO_URI)
db = client[DB_NAME]
reports_collection = db["candidate_reports"]
users_collection = db["users"]
assessments_collection = db["skill_assessments"]
results_collection = db["assessment_results"]
attempts_collection = db["assessment_attempts"]

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Assessment helpers 
def get_assessment_quiz(skill: str):
    return assessments_collection.find_one({"skill": skill.lower()}, {"_id": 0})

def save_assessment_result(user_email: str, skill: str, score: int, total: int,
                           normalized: float = 0.0, passed: bool = False, breakdown: dict = None):
    results_collection.insert_one({
        "user_email": user_email.lower(),
        "skill": skill,
        "score": score,
        "total": total,
        "normalized": normalized,
        "passed": passed,
        "breakdown": breakdown or {},
        "created_at": datetime.utcnow()
    })


def create_attempt(attempt_id: str, user_email: str, skill: str, questions: list):
    attempts_collection.insert_one({
        "attempt_id": attempt_id,
        "user_email": user_email.lower(),
        "skill": skill,
        "questions": questions,
        "submitted": False,
        "created_at": datetime.utcnow()
    })

def get_attempt(attempt_id: str, user_email: str):
    return attempts_collection.find_one(
        {"attempt_id": attempt_id, "user_email": user_email.lower()},
        {"_id": 0}
    )

def mark_attempt_submitted(attempt_id: str):
    attempts_collection.update_one({"attempt_id": attempt_id}, {"$set": {"submitted": True}})

def get_assessment_results(user_email: str, limit: int = 20):
    return list(results_collection.find(
        {"user_email": user_email.lower()},
        {"_id": 0}
    ).sort("created_at", -1).limit(limit))

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def serialize_for_mongo(obj):
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    elif isinstance(obj, dict):
        return {k: serialize_for_mongo(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [serialize_for_mongo(item) for item in obj]
    return obj








def create_user(name: str, email: str, password: str):
    if users_collection.find_one({"email": email.lower()}):
        return None
    user_doc = {
        "name": name,
        "email": email.lower(),
        "password_hash": hash_password(password),
        "created_at": datetime.utcnow()
    }
    users_collection.insert_one(user_doc)
    return user_doc

def get_user_by_email(email: str):
    return users_collection.find_one({"email": email.lower()})


def save_candidate_state(state: dict, user_email: str):
    payload = serialize_for_mongo(state)
    payload["user_email"] = user_email.lower()
    payload["created_at"] = datetime.utcnow()
    
    reports_collection.update_one(
        {"id": payload["id"]},
        {"$set": payload},
        upsert=True
    )

def get_latest_report_by_user(user_email: str):
    return reports_collection.find_one(
        {"user_email": user_email.lower()},
        {"_id": 0},
        sort=[("created_at", -1)]
    )

def get_all_reports_by_user(user_email: str):
    return list(reports_collection.find(
        {"user_email": user_email.lower()},
        {"_id": 0}
    ).sort("created_at", -1))


def save_assessment_quiz(quiz_data: dict):
    assessments_collection.update_one(
        {"skill": quiz_data["skill"].lower()},
        {"$set": quiz_data},
        upsert=True
    )


