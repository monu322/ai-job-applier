from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime


class CandidateProfile(BaseModel):
    id: Optional[int] = None
    name: Optional[str] = None  # Persona name
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    county: Optional[str] = None
    country: Optional[str] = None
    linkedin: Optional[str] = None
    github: Optional[str] = None
    portfolio: Optional[str] = None
    work_auth: Optional[str] = None
    remote_pct: Optional[int] = None
    preferred_locations: Optional[List[str]] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    notice_period_days: Optional[int] = None
    skills: Optional[List[str]] = None
    titles: Optional[List[str]] = None
    job_search_titles: Optional[List[str]] = None  # Titles to use for job searching
    resume_path: Optional[str] = None
    resume_text: Optional[str] = None  # Store original CV text for re-parsing
    is_active: Optional[bool] = False
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class Job(BaseModel):
    id: str
    title: str
    company: str
    url: str
    description: str
    source: str = "remotive"
    created_at: Optional[datetime] = None


class Application(BaseModel):
    id: str
    job_id: str
    status: str  # "started|submitted|failed|manual"
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ApplyRequest(BaseModel):
    job_id: str
    apply_url: str
    job_text: str
