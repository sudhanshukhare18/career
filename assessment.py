import os
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from schema import AssessmentQuiz
from dotenv import load_dotenv

load_dotenv()

api_k = os.getenv("GROQ_API_KEY")
llm = ChatGroq(api_key=api_k, model="openai/gpt-oss-20b", max_tokens=2048)

def genrate_custom_quiz(target_role:str,skill_gaps:list)->dict:
    """Generates a 5-question targeted diagnostic quiz based on the candidate's gaps."""

    top_gaps