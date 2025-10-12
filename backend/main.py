import os
import asyncio
import uuid
from contextlib import asynccontextmanager
from typing import Dict, Optional
from fastapi import FastAPI, UploadFile, File, Form, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import httpx
from dotenv import load_dotenv
import io

# Import local modules
import db
import llm
from models import CandidateProfile, Job, Application, ApplyRequest
from apply_runner import run_apply

# Load environment variables
load_dotenv()

# WebSocket connection manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
    
    async def connect(self, tracking_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[tracking_id] = websocket
    
    def disconnect(self, tracking_id: str):
        if tracking_id in self.active_connections:
            del self.active_connections[tracking_id]
    
    async def send_progress(self, tracking_id: str, data: dict):
        if tracking_id in self.active_connections:
            try:
                await self.active_connections[tracking_id].send_json(data)
            except Exception as e:
                print(f"Error sending progress: {e}")


manager = ConnectionManager()


# Lifespan context manager for startup/shutdown
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await db.init_db()
    await llm.init_llm()
    print("Database and LLM initialized")
    yield
    # Shutdown
    print("Shutting down...")


# Create FastAPI app
app = FastAPI(title="AI Job Applier", lifespan=lifespan)

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Helper function to extract text from PDF
def extract_pdf_text(file_content: bytes) -> str:
    """Extract text from PDF file."""
    try:
        from pdfminer.high_level import extract_text
        return extract_text(io.BytesIO(file_content))
    except Exception as e:
        print(f"Error extracting PDF text: {e}")
        return ""


# Helper function to extract text from DOCX
def extract_docx_text(file_content: bytes) -> str:
    """Extract text from DOCX file."""
    try:
        from docx import Document
        doc = Document(io.BytesIO(file_content))
        return "\n".join([para.text for para in doc.paragraphs])
    except Exception as e:
        print(f"Error extracting DOCX text: {e}")
        return ""


@app.post("/upload_cv")
async def upload_cv(
    file: Optional[UploadFile] = File(None),
    text: Optional[str] = Form(None),
    persona_name: Optional[str] = Form(None)
):
    """
    Upload and parse a CV (PDF, DOCX, or plain text).
    Creates a new persona from the CV data.
    """
    cv_text = ""
    
    if file:
        # Read file content
        content = await file.read()
        filename = file.filename.lower()
        
        if filename.endswith('.pdf'):
            cv_text = extract_pdf_text(content)
        elif filename.endswith('.docx'):
            cv_text = extract_docx_text(content)
        else:
            # Assume text file
            cv_text = content.decode('utf-8', errors='ignore')
    elif text:
        cv_text = text
    else:
        raise HTTPException(status_code=400, detail="Please provide either a file or text")
    
    if not cv_text.strip():
        raise HTTPException(status_code=400, detail="Could not extract text from CV")
    
    # Parse CV using LLM
    parsed_data = llm.cv_to_profile(cv_text)
    
    # Create new persona name
    if not persona_name:
        # Generate name from titles or use default
        if parsed_data.get('titles'):
            persona_name = parsed_data['titles'][0]
        else:
            persona_name = f"Persona {len(await db.get_all_profiles()) + 1}"
    
    # Check if this is the first profile
    all_profiles = await db.get_all_profiles()
    is_first = len(all_profiles) == 0
    
    # Create new profile with ALL parsed data
    profile_dict = {
        'name': persona_name,
        'first_name': parsed_data.get('first_name'),
        'last_name': parsed_data.get('last_name'),
        'email': parsed_data.get('email'),
        'phone': parsed_data.get('phone'),
        'city': parsed_data.get('city'),
        'county': parsed_data.get('county'),
        'country': parsed_data.get('country'),
        'linkedin': parsed_data.get('linkedin'),
        'github': parsed_data.get('github'),
        'portfolio': parsed_data.get('portfolio'),
        'skills': parsed_data.get('skills', []),
        'titles': parsed_data.get('titles', []),
        'job_search_titles': parsed_data.get('job_search_titles', []),
        'resume_text': cv_text,  # Store original CV text
        'is_active': is_first  # First profile is active by default
    }
    
    new_profile = CandidateProfile(**profile_dict)
    created_profile = await db.create_profile(new_profile)
    
    return {
        "message": "CV uploaded and persona created successfully",
        "parsed_data": parsed_data,
        "profile": created_profile.model_dump()
    }


@app.get("/profiles")
async def get_all_profiles():
    """Get all candidate profiles/personas."""
    profiles = await db.get_all_profiles()
    return [p.model_dump() for p in profiles]


@app.get("/profile")
async def get_profile():
    """Get the active candidate profile."""
    profile = await db.get_profile()
    if not profile:
        return None
    return profile.model_dump()


@app.get("/profile/{profile_id}")
async def get_profile_by_id(profile_id: int):
    """Get a specific profile by ID."""
    profile = await db.get_profile(profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile.model_dump()


@app.post("/profile")
async def create_new_profile(profile: CandidateProfile):
    """Create a new candidate profile/persona."""
    created = await db.create_profile(profile)
    return created.model_dump()


@app.patch("/profile")
async def update_profile(profile: CandidateProfile):
    """Update an existing candidate profile."""
    if not profile.id:
        raise HTTPException(status_code=400, detail="Profile ID is required for update")
    updated = await db.update_profile(profile)
    return updated.model_dump()


@app.post("/profile/{profile_id}/activate")
async def activate_profile(profile_id: int):
    """Set a profile as the active persona."""
    await db.set_active_profile(profile_id)
    return {"message": "Profile activated successfully"}


@app.post("/profile/{profile_id}/reparse")
async def reparse_profile(profile_id: int):
    """Re-parse the CV for an existing profile."""
    profile = await db.get_profile(profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    
    if not profile.resume_text:
        raise HTTPException(status_code=400, detail="No CV text stored for this profile")
    
    # Re-parse CV using LLM
    parsed_data = llm.cv_to_profile(profile.resume_text)
    
    # Update profile with new parsed data
    profile.first_name = parsed_data.get('first_name') or profile.first_name
    profile.last_name = parsed_data.get('last_name') or profile.last_name
    profile.email = parsed_data.get('email') or profile.email
    profile.phone = parsed_data.get('phone') or profile.phone
    profile.city = parsed_data.get('city') or profile.city
    profile.county = parsed_data.get('county') or profile.county
    profile.country = parsed_data.get('country') or profile.country
    profile.linkedin = parsed_data.get('linkedin') or profile.linkedin
    profile.github = parsed_data.get('github') or profile.github
    profile.portfolio = parsed_data.get('portfolio') or profile.portfolio
    profile.skills = parsed_data.get('skills', []) or profile.skills
    profile.titles = parsed_data.get('titles', []) or profile.titles
    profile.job_search_titles = parsed_data.get('job_search_titles', []) or profile.job_search_titles
    
    updated_profile = await db.update_profile(profile)
    
    return {
        "message": "Profile re-parsed successfully",
        "parsed_data": parsed_data,
        "profile": updated_profile.model_dump()
    }


@app.delete("/profile/{profile_id}")
async def delete_profile_endpoint(profile_id: int):
    """Delete a profile/persona."""
    await db.delete_profile(profile_id)
    return {"message": "Profile deleted successfully"}


@app.post("/profile/docs")
async def upload_profile_document(
    file: UploadFile = File(...),
    type: str = "resume"
):
    """
    Upload a profile document (resume PDF).
    Saves the file and stores the path in the profile.
    """
    if type != "resume":
        raise HTTPException(status_code=400, detail="Only 'resume' type is supported")
    
    # Save file to disk
    upload_dir = "uploads"
    os.makedirs(upload_dir, exist_ok=True)
    
    file_path = os.path.join(upload_dir, f"resume_{uuid.uuid4()}_{file.filename}")
    content = await file.read()
    
    with open(file_path, "wb") as f:
        f.write(content)
    
    # Get absolute path
    abs_path = os.path.abspath(file_path)
    
    # Update profile with resume path
    profile = await db.get_profile()
    if profile:
        profile.resume_path = abs_path
        await db.update_profile(profile)
    else:
        # Create new profile with just resume path
        new_profile = CandidateProfile(resume_path=abs_path)
        await db.update_profile(new_profile)
    
    return {
        "message": "Resume uploaded successfully",
        "path": abs_path
    }


@app.get("/jobs")
async def get_jobs(profile_id: Optional[int] = None):
    """
    Fetch jobs from Adzuna API using persona's job search titles and location.
    Returns list of matching jobs with search metadata.
    """
    # Adzuna API credentials
    adzuna_app_id = os.getenv("ADZUNA_APP_ID")
    adzuna_app_key = os.getenv("ADZUNA_APP_KEY")
    adzuna_country = os.getenv("ADZUNA_COUNTRY", "gb")  # Default to UK
    
    if not adzuna_app_id or not adzuna_app_key:
        raise HTTPException(
            status_code=500,
            detail="Adzuna API credentials not configured. Please set ADZUNA_APP_ID and ADZUNA_APP_KEY in .env file. Get free API keys at https://developer.adzuna.com/"
        )
    
    # Get profile to get search titles and location
    profile = None
    if profile_id:
        profile = await db.get_profile(profile_id)
    else:
        profile = await db.get_profile()  # Get active profile
    
    all_filtered_jobs = []
    search_results = []  # Track search details
    jobs_by_search = {}  # Track which search found which jobs
    
    try:
        async with httpx.AsyncClient() as client:
            # If profile has job_search_titles, search for each one
            if profile and profile.job_search_titles:
                # Build location string - prioritize city + county over country
                location = None
                if profile.city and profile.county:
                    # Best format: "City, County" (e.g., "Ilford, Essex")
                    location = f"{profile.city}, {profile.county}"
                elif profile.city:
                    # Just city if no county (e.g., "London")
                    location = profile.city
                elif profile.county:
                    # County only if no city
                    location = profile.county
                elif profile.country:
                    # Fallback to country
                    location = profile.country
                else:
                    # Final fallback
                    location = "UK"
                
                for search_title in profile.job_search_titles:
                    # Adzuna API format: https://api.adzuna.com/v1/api/jobs/{country}/search/{page}
                    search_url = f"https://api.adzuna.com/v1/api/jobs/{adzuna_country}/search/1"
                    
                    params = {
                        "app_id": adzuna_app_id,
                        "app_key": adzuna_app_key,
                        "what": search_title,
                        "where": location,
                        "results_per_page": 10,
                        "content-type": "application/json"
                    }
                    
                    print(f"Searching Adzuna API: '{search_title}' in '{location}'")
                    
                    try:
                        response = await client.get(search_url, params=params, timeout=10.0)
                        response.raise_for_status()
                        data = response.json()
                        
                        jobs_found = data.get("count", 0)
                        results = data.get("results", [])
                        
                        # Parse Adzuna API format and group by search
                        search_jobs = []
                        for job_data in results:
                            job = Job(
                                id=str(job_data.get("id", uuid.uuid4())),
                                title=job_data.get("title", "Unknown"),
                                company=job_data.get("company", {}).get("display_name", "Unknown"),
                                url=job_data.get("redirect_url", ""),
                                description=job_data.get("description", ""),
                                source="adzuna"
                            )
                            # Avoid duplicates in all_filtered_jobs
                            if not any(j.id == job.id for j in all_filtered_jobs):
                                all_filtered_jobs.append(job)
                                search_jobs.append(job.model_dump())
                        
                        # Store jobs for this search
                        if search_jobs:
                            jobs_by_search[search_title] = search_jobs
                        
                        search_results.append({
                            "title": search_title,
                            "location": location,
                            "found": jobs_found,
                            "status": "success"
                        })
                        print(f"  → Found {jobs_found} jobs")
                        
                    except Exception as e:
                        print(f"Error searching for '{search_title}': {e}")
                        search_results.append({
                            "title": search_title,
                            "location": location,
                            "found": 0,
                            "status": f"error: {str(e)}"
                        })
                        continue
            else:
                # No search titles, fetch general jobs
                search_url = f"https://api.adzuna.com/v1/api/jobs/{adzuna_country}/search/1"
                params = {
                    "app_id": adzuna_app_id,
                    "app_key": adzuna_app_key,
                    "results_per_page": 20,
                    "content-type": "application/json"
                }
                
                response = await client.get(search_url, params=params, timeout=10.0)
                response.raise_for_status()
                data = response.json()
                
                for job_data in data.get("results", []):
                    job = Job(
                        id=str(job_data.get("id", uuid.uuid4())),
                        title=job_data.get("title", "Unknown"),
                        company=job_data.get("company", {}).get("display_name", "Unknown"),
                        url=job_data.get("redirect_url", ""),
                        description=job_data.get("description", ""),
                        source="adzuna"
                    )
                    all_filtered_jobs.append(job)
        
        # Store jobs in database
        if all_filtered_jobs:
            await db.upsert_jobs(all_filtered_jobs)
        
        # Return jobs with search metadata and grouping
        return {
            "jobs": [job.model_dump() for job in all_filtered_jobs[:20]],
            "jobs_by_search": jobs_by_search,
            "search_results": search_results,
            "total_found": len(all_filtered_jobs)
        }
    
    except Exception as e:
        print(f"Error fetching jobs: {e}")
        # Return cached jobs from database
        db_jobs = await db.get_jobs(limit=20)
        return {
            "jobs": [job.model_dump() for job in db_jobs],
            "search_results": [],
            "total_found": len(db_jobs)
        }


@app.post("/apply")
async def start_apply(request: ApplyRequest):
    """
    Start an application process.
    Returns a tracking_id for WebSocket connection.
    """
    tracking_id = str(uuid.uuid4())
    
    # Create application record
    application = Application(
        id=tracking_id,
        job_id=request.job_id,
        status="started"
    )
    await db.create_application(application)
    
    # Start apply process in background
    async def emit_fn(tid: str, data: dict):
        """Callback to emit progress via WebSocket."""
        await manager.send_progress(tid, data)
    
    # Run in background
    asyncio.create_task(
        run_apply(
            tracking_id,
            request.model_dump(),
            emit_fn
        )
    )
    
    return {"tracking_id": tracking_id}


@app.websocket("/ws/{tracking_id}")
async def websocket_endpoint(websocket: WebSocket, tracking_id: str):
    """
    WebSocket endpoint for receiving progress updates.
    Client connects with tracking_id from /apply response.
    """
    await manager.connect(tracking_id, websocket)
    
    try:
        # Keep connection alive and wait for messages
        while True:
            # Wait for any message (just to keep connection alive)
            try:
                await websocket.receive_text()
            except WebSocketDisconnect:
                break
    except Exception as e:
        print(f"WebSocket error: {e}")
    finally:
        manager.disconnect(tracking_id)


@app.get("/settings")
async def get_settings():
    """Get application settings."""
    settings = await db.get_settings()
    if not settings:
        return {
            "llm_provider": "openai",
            "llm_model": "gpt-4o-mini",
            "api_key": None
        }
    # Don't expose full API key
    if settings.get('api_key'):
        settings['api_key'] = settings['api_key'][:8] + "..." if len(settings['api_key']) > 8 else "***"
    return settings


@app.post("/settings")
async def update_settings(settings: dict):
    """Update application settings and reinitialize LLM."""
    try:
        updated = await db.update_settings(settings)
        # Reinitialize LLM with new settings
        await llm.init_llm()
        return {"message": "Settings updated successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save settings: {str(e)}")


@app.get("/")
async def root():
    """Health check endpoint."""
    return {
        "status": "ok",
        "message": "AI Job Applier API is running"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
