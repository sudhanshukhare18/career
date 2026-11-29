from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict

class ProjectDetail(BaseModel):
    name: str = Field(description="Project name")
    details: str = Field(description="What the project does and what the candidate implemented")
    technologies: str = Field(description="Technologies used")

class ResumeDetails(BaseModel):
    experience: int = Field(description="Total years of professional experience as an integer. Use 0 if entry-level or student.")
    education: str = Field(description="Summary of educational background, degrees, and universities attended.")
    skills: str = Field(description="Comma-separated or listed technical and soft skills.")
    projects: List[ProjectDetail] = Field(description="Key projects, their details, and technologies used.")
    achievements: str = Field(description="Notable achievements or milestones mentioned in the resume.")
    awards: str = Field(description="Awards or honors received.")
    certifications: str = Field(description="Professional certifications, licenses, or courses completed.")
    references: str = Field(description="Available references or reference statements.")
    extra: str = Field(description="Extracurricular activities, hobbies, or additional information not covered elsewhere.")
    linkedin_account: Optional[str] = Field(description="Full URL or username for the LinkedIn profile, if available.")
    github_id: Optional[str] = Field(description="Full URL or username for the GitHub account, if available.")

class SkillGap(BaseModel):
    skill: str = Field(description="One specific missing or insufficiently demonstrated skill")
    reason: str = Field(description="Why it matters for the target role")
    completion_percentage: int = Field(ge=0, le=100, description="Estimated current proficiency from resume and available project evidence")
    comment: str = Field(description="One practical next step")

class SkillGapAnalysis(BaseModel):
    analysis_summary: str = Field(description="Overall career coach feedback on the candidate's readiness.")
    gaps: List[SkillGap] = Field(description="The comprehensive list of identified skill gaps and their justifications.")

class SkillLearningInformation(BaseModel):
    skill_to_learn: str = Field(description="Specific skill or tool")
    effect: str = Field(description="How the skill supports the target role")
    time_expected: str = Field(description="Realistic estimated learning duration")
    learning_resource_recommendation: List[str] = Field(description="Specific documentation, courses or practice resources")
    completion: str = Field(description="Estimated current status, such as 30% - Basic exposure")
    locked_skill: List[str] = Field(description="Prerequisite skills; use an empty list if none")

class LearningRoadmap(BaseModel):
    skills: List[SkillLearningInformation] = Field(description="Ordered learning plan from prerequisites to advanced topics")

class ProjectAnalysis(BaseModel):
    model_config = ConfigDict(extra="ignore")
    analysis_summary: str = Field(default="Project assessment unavailable.", description="Concise assessment of projects against the target role.")
    strengths: List[str] = Field(default_factory=list, description="Technical strengths demonstrated by the candidate's projects.")
    improvement_areas: List[str] = Field(default_factory=list, description="Specific, actionable areas for project improvement.")

class RepositoryInfo(BaseModel):
    name: str
    description: str
    language: str
    stars: int
    url: str

class GithubData(BaseModel):
    candidate_name: str
    github_id: str
    repos: List[RepositoryInfo]

from datetime import datetime


class CareerReportDocument(BaseModel):
    request_id: int
    target_role: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    full_state: dict  # Stores the entire final LangGraph state payload


class AssessmentQuestion(BaseModel):
    id: int
    question: str
    options: List[str]
    correct_option: int  # 0-indexed index (0, 1, 2, or 3)
    explanation: str

class AssessmentQuiz(BaseModel):
    skill: str
    questions: List[AssessmentQuestion]

class SubmissionItem(BaseModel):
    question_id: int
    selected_option: int

class AssessmentSubmission(BaseModel):
    skill: str
    answers: List[SubmissionItem]