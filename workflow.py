import os
from typing import List, TypedDict, NotRequired
from dotenv import load_dotenv
from pypdf import PdfReader
from github import Github

from schema import (
    ResumeDetails,
    SkillGapAnalysis,
    LearningRoadmap,
    ProjectAnalysis,
    GithubData,
    RepositoryInfo
)
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import StateGraph, START, END

load_dotenv()

# Initialize clients securely from environment variables
api_k = os.getenv("GROQ_API_KEY")
github_token = os.getenv("GITHUB_TOKEN")

if not api_k:
    raise ValueError("GROQ_API_KEY not found in environment variables.")

llm = ChatGroq(api_key=api_k, model="openai/gpt-oss-20b", max_tokens=4096)
github_client = Github(github_token) if github_token else Github()

class State(TypedDict):
    id: int
    resume: str
    goal: str
    resume_details: NotRequired[ResumeDetails]
    github_data: NotRequired[GithubData]
    github_analysis: NotRequired[str]
    project_analysis: NotRequired[ProjectAnalysis]
    skill_gap_analysis: NotRequired[SkillGapAnalysis]
    learning_roadmap: NotRequired[LearningRoadmap]

def resume_analyzer(state: State):
    pdf_path = state["resume"]
    if not os.path.isfile(pdf_path):
        raise FileNotFoundError(f"Resume PDF not found: {pdf_path}")

    reader = PdfReader(pdf_path)
    resume_text = "\n".join(page.extract_text() or "" for page in reader.pages).strip()

    if not resume_text:
        raise ValueError("No extractable text found in the PDF.")

    prompt = ChatPromptTemplate.from_messages([
        ("system", "Extract candidate information from the resume into the schema. Use only evidence in the resume. Do not invent qualifications, experience, awards, projects, or certifications. Use 0 for experience when no professional experience is stated. Use 'None stated' for missing required text fields."),
        ("human", "Resume text:\n{resume_text}")
    ])
    chain = prompt | llm.with_structured_output(ResumeDetails)
    result = chain.invoke({"resume_text": resume_text})
    return {"resume_details": result}

def fetch_candidate_data(state: State):
    details = state.get("resume_details")
    if not details or not details.github_id:
        return {"github_data": GithubData(candidate_name="Candidate", github_id="Not provided", repos=[])}

    username = details.github_id.strip().rstrip("/").split("/")[-1]
    try:
        user = github_client.get_user(username)
        repositories = []
        for repo in user.get_repos():
            if repo.fork:
                continue
            repositories.append(
                RepositoryInfo(
                    name=repo.name,
                    description=repo.description or "No description provided",
                    language=repo.language or "Not specified",
                    stars=repo.stargazers_count,
                    url=repo.html_url,
                )
            )
        repositories.sort(key=lambda item: item.stars, reverse=True)
        return {
            "github_data": GithubData(
                candidate_name=user.name or username,
                github_id=username,
                repos=repositories[:8],
            )
        }
    except Exception as exc:
        return {
            "github_data": GithubData(
                candidate_name="Candidate",
                github_id=username,
                repos=[]
            )
        }

def analyze_codebase(state: State):
    github_data = state.get("github_data")
    if not github_data or not github_data.repos:
        return {"github_analysis": "GitHub analysis unavailable: no public repositories were retrieved."}

    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are a technical recruiter assessing an entry-level candidate. Assess only repository metadata provided."),
        ("human", "Target role: {goal}\nCandidate: {candidate_name}\nGitHub username: {github_id}\nRepository metadata:\n{repositories}\nAssess technologies, strengths, limitations of metadata, and portfolio improvements.")
    ])
    chain = prompt | llm
    response = chain.invoke({
        "goal": state["goal"],
        "candidate_name": github_data.candidate_name,
        "github_id": github_data.github_id,
        "repositories": github_data.model_dump_json(indent=2),
    })
    return {"github_analysis": response.content}

def analyze_project(state: State):
    details = state.get("resume_details")
    projects = details.projects if details else []
    if not projects:
        return {"project_analysis": ProjectAnalysis(analysis_summary="No projects extracted.", strengths=[], improvement_areas=[])}

    prompt = ChatPromptTemplate.from_messages([
        ("system", "Evaluate supplied projects against the target role. Return analysis_summary, strengths, and improvement_areas."),
        ("human", "Target role: {goal}\nProjects:\n{projects}")
    ])
    chain = prompt | llm.with_structured_output(ProjectAnalysis)
    result = chain.invoke({"goal": state["goal"], "projects": str([p.model_dump() for p in projects])})
    return {"project_analysis": result}

def learning_roadmap_builder(state: State):
    role = state["goal"]
    career_roadmaps = {
        "data_scientist": {
            "Foundations": ["Python", "SQL", "Git", "Statistics"],
            "Data Analysis": ["NumPy", "Pandas", "Data Cleaning"],
            "Visualization": ["Matplotlib", "Seaborn", "Power BI or Tableau"],
            "Machine Learning": ["Scikit-learn", "Regression", "Classification", "Clustering", "Feature Engineering", "Model Evaluation"],
            "Advanced": ["Hypothesis Testing", "A/B Testing", "Time Series Analysis"],
        },
        "gen_ai_engineer": {
            "Foundations": ["Python", "Git", "SQL", "REST APIs"],
            "Machine Learning": ["NumPy", "Pandas", "Scikit-learn", "Statistics"],
            "Deep Learning": ["PyTorch", "Neural Networks", "Transformers"],
            "Generative AI": ["LLMs", "Prompt Engineering", "Embeddings", "Vector Databases", "RAG", "Evaluation"],
            "Agent Systems": ["LangChain", "LangGraph", "Tool Calling", "MCP"],
            "Deployment": ["FastAPI", "Docker", "Testing", "LLM Observability"],
        },
        "hybrid": {
            "Foundations": ["Python", "SQL", "Git", "Statistics"],
            "Data Analysis": ["NumPy", "Pandas", "Data Cleaning", "Visualization"],
            "Machine Learning": ["Scikit-learn", "Feature Engineering", "Regression", "Classification", "Model Evaluation"],
            "Deep Learning": ["PyTorch", "Neural Networks", "Transformers"],
            "Generative AI": ["LLMs", "Prompt Engineering", "Embeddings", "Vector Databases", "RAG", "Evaluation"],
            "Agent Systems and Deployment": ["LangChain", "LangGraph", "Tool Calling", "MCP", "FastAPI", "Docker"],
        },
        "mern": {
            "Foundations": ["HTML", "CSS", "JavaScript", "Git"],
            "Frontend": ["React", "State Management", "Routing"],
            "Backend": ["Node.js", "Express.js", "REST APIs"],
            "Database and Security": ["MongoDB", "Mongoose", "Authentication", "JWT"],
            "Deployment": ["Testing", "Docker", "Cloud Deployment"],
        },
    }

    normalized_role = role.lower()
    if "data scientist" in normalized_role and ("gen ai" in normalized_role or "generative ai" in normalized_role or "llm" in normalized_role):
        roadmap_key = "hybrid"
    elif "data scientist" in normalized_role:
        roadmap_key = "data_scientist"
    elif "mern" in normalized_role:
        roadmap_key = "mern"
    else:
        roadmap_key = "gen_ai_engineer"

    reference = career_roadmaps[roadmap_key]
    prompt = ChatPromptTemplate.from_messages([
        ("system", "Build a practical learning roadmap using reference topics and candidate evidence."),
        ("human", "Target role: {goal}\nReference roadmap:\n{reference}\nResume skills:\n{resume_skills}\nProject assessment:\n{project_analysis}\nGitHub assessment:\n{github_analysis}")
    ])
    chain = prompt | llm.with_structured_output(LearningRoadmap)
    result = chain.invoke({
        "goal": role,
        "reference": str(reference),
        "resume_skills": state["resume_details"].skills if state.get("resume_details") else "Unavailable",
        "project_analysis": state["project_analysis"].model_dump_json() if state.get("project_analysis") else "Unavailable",
        "github_analysis": state.get("github_analysis", "Unavailable"),
    })
    return {"learning_roadmap": result}

def skill_gap_analyzer(state: State):
    details = state.get("resume_details")
    if not details:
        raise ValueError("Resume analysis must run before skill-gap analysis.")

    prompt = ChatPromptTemplate.from_messages([
        ("system", "Identify important skill gaps and assess readiness for the target role."),
        ("human", "Target role: {goal}\nResume skills:\n{skills}\nResume projects:\n{projects}\nProject analysis:\n{project_analysis}\nGitHub assessment:\n{github_analysis}")
    ])
    chain = prompt | llm.with_structured_output(SkillGapAnalysis)
    result = chain.invoke({
        "goal": state["goal"],
        "skills": details.skills,
        "projects": str([p.model_dump() for p in details.projects]),
        "project_analysis": state["project_analysis"].model_dump_json() if state.get("project_analysis") else "Unavailable",
        "github_analysis": state.get("github_analysis", "Unavailable"),
    })
    return {"skill_gap_analysis": result}

# Build and compile graph
workflow = StateGraph(State)
workflow.add_node("resume_analyzer", resume_analyzer)
workflow.add_node("fetch_candidate_data", fetch_candidate_data)
workflow.add_node("analyze_codebase", analyze_codebase)
workflow.add_node("analyze_project", analyze_project)
workflow.add_node("learning_roadmap_builder", learning_roadmap_builder)
workflow.add_node("skill_gap_analyzer", skill_gap_analyzer)

workflow.add_edge(START, "resume_analyzer")
workflow.add_edge("resume_analyzer", "fetch_candidate_data")
workflow.add_edge("fetch_candidate_data", "analyze_codebase")
workflow.add_edge("analyze_codebase", "analyze_project")
workflow.add_edge("analyze_project", "learning_roadmap_builder")
workflow.add_edge("learning_roadmap_builder", "skill_gap_analyzer")
workflow.add_edge("skill_gap_analyzer", END)

app = workflow.compile()

def run_career_analysis(resume_path: str, goal: str, candidate_id: int = 101) -> dict:
    initial_state: State = {
        "id": candidate_id,
        "resume": resume_path,
        "goal": goal,
    }
    return app.invoke(initial_state)