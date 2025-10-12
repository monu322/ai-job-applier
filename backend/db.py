import aiosqlite
import json
from typing import Optional, List, Dict, Any
from datetime import datetime
from models import CandidateProfile, Job, Application
import os

DB_PATH = "job_applier.db"


async def init_db():
    """Initialize the database schema."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Candidate profile table (multiple personas)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS candidate_profile (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                first_name TEXT,
                last_name TEXT,
                email TEXT,
                phone TEXT,
                city TEXT,
                county TEXT,
                country TEXT,
                linkedin TEXT,
                github TEXT,
                portfolio TEXT,
                work_auth TEXT,
                remote_pct INTEGER,
                preferred_locations TEXT,
                salary_min INTEGER,
                salary_max INTEGER,
                notice_period_days INTEGER,
                skills TEXT,
                titles TEXT,
                job_search_titles TEXT,
                resume_path TEXT,
                resume_text TEXT,
                is_active INTEGER DEFAULT 0,
                created_at TEXT,
                updated_at TEXT
            )
        """)
        
        # Jobs table
        await db.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                company TEXT NOT NULL,
                url TEXT NOT NULL,
                description TEXT,
                source TEXT,
                created_at TEXT
            )
        """)
        
        # Applications table
        await db.execute("""
            CREATE TABLE IF NOT EXISTS applications (
                id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT,
                updated_at TEXT,
                FOREIGN KEY (job_id) REFERENCES jobs(id)
            )
        """)
        
        # Settings table (single row)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                llm_provider TEXT DEFAULT 'openai',
                llm_model TEXT DEFAULT 'gpt-4o-mini',
                api_key TEXT,
                updated_at TEXT
            )
        """)
        
        await db.commit()


async def get_all_profiles() -> List[CandidateProfile]:
    """Get all candidate profiles."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM candidate_profile ORDER BY created_at DESC") as cursor:
            rows = await cursor.fetchall()
            profiles = []
            for row in rows:
                data = dict(row)
                # Parse JSON fields
                if data.get('preferred_locations'):
                    data['preferred_locations'] = json.loads(data['preferred_locations'])
                if data.get('skills'):
                    data['skills'] = json.loads(data['skills'])
                if data.get('titles'):
                    data['titles'] = json.loads(data['titles'])
                if data.get('job_search_titles'):
                    data['job_search_titles'] = json.loads(data['job_search_titles'])
                # Convert is_active to boolean
                if 'is_active' in data:
                    data['is_active'] = bool(data['is_active'])
                profiles.append(CandidateProfile(**data))
            return profiles


async def get_profile(profile_id: Optional[int] = None) -> Optional[CandidateProfile]:
    """Get the active profile or a specific profile by ID."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        
        if profile_id:
            query = "SELECT * FROM candidate_profile WHERE id = ?"
            params = (profile_id,)
        else:
            query = "SELECT * FROM candidate_profile WHERE is_active = 1 LIMIT 1"
            params = ()
        
        async with db.execute(query, params) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            
            data = dict(row)
            # Parse JSON fields
            if data.get('preferred_locations'):
                data['preferred_locations'] = json.loads(data['preferred_locations'])
            if data.get('skills'):
                data['skills'] = json.loads(data['skills'])
            if data.get('titles'):
                data['titles'] = json.loads(data['titles'])
            if data.get('job_search_titles'):
                data['job_search_titles'] = json.loads(data['job_search_titles'])
            # Convert is_active to boolean
            if 'is_active' in data:
                data['is_active'] = bool(data['is_active'])
            
            return CandidateProfile(**data)


async def create_profile(profile: CandidateProfile) -> CandidateProfile:
    """Create a new candidate profile."""
    profile.created_at = datetime.utcnow()
    profile.updated_at = profile.created_at
    
    async with aiosqlite.connect(DB_PATH) as db:
        # Convert lists to JSON
        profile_dict = profile.model_dump(exclude={'id'})
        if profile_dict.get('preferred_locations'):
            profile_dict['preferred_locations'] = json.dumps(profile_dict['preferred_locations'])
        if profile_dict.get('skills'):
            profile_dict['skills'] = json.dumps(profile_dict['skills'])
        if profile_dict.get('titles'):
            profile_dict['titles'] = json.dumps(profile_dict['titles'])
        if profile_dict.get('job_search_titles'):
            profile_dict['job_search_titles'] = json.dumps(profile_dict['job_search_titles'])
        
        # Convert boolean to int
        if 'is_active' in profile_dict:
            profile_dict['is_active'] = 1 if profile_dict['is_active'] else 0
        
        # If this is the first profile or set as active, deactivate others
        if profile_dict.get('is_active'):
            await db.execute("UPDATE candidate_profile SET is_active = 0")
        
        fields = ', '.join(profile_dict.keys())
        placeholders = ', '.join(['?' for _ in profile_dict])
        query = f"INSERT INTO candidate_profile ({fields}) VALUES ({placeholders})"
        cursor = await db.execute(query, list(profile_dict.values()))
        profile_id = cursor.lastrowid
        await db.commit()
    
    return await get_profile(profile_id)


async def update_profile(profile: CandidateProfile) -> CandidateProfile:
    """Update an existing candidate profile."""
    profile.updated_at = datetime.utcnow()
    
    async with aiosqlite.connect(DB_PATH) as db:
        # Convert lists to JSON
        profile_dict = profile.model_dump()
        if profile_dict.get('preferred_locations'):
            profile_dict['preferred_locations'] = json.dumps(profile_dict['preferred_locations'])
        if profile_dict.get('skills'):
            profile_dict['skills'] = json.dumps(profile_dict['skills'])
        if profile_dict.get('titles'):
            profile_dict['titles'] = json.dumps(profile_dict['titles'])
        if profile_dict.get('job_search_titles'):
            profile_dict['job_search_titles'] = json.dumps(profile_dict['job_search_titles'])
        
        # Convert boolean to int
        if 'is_active' in profile_dict:
            profile_dict['is_active'] = 1 if profile_dict['is_active'] else 0
        
        profile_id = profile_dict.pop('id')
        
        # If setting as active, deactivate others
        if profile_dict.get('is_active'):
            await db.execute("UPDATE candidate_profile SET is_active = 0 WHERE id != ?", (profile_id,))
        
        fields = [f"{k} = ?" for k in profile_dict.keys()]
        values = list(profile_dict.values())
        values.append(profile_id)
        query = f"UPDATE candidate_profile SET {', '.join(fields)} WHERE id = ?"
        await db.execute(query, values)
        await db.commit()
    
    return await get_profile(profile_id)


async def set_active_profile(profile_id: int):
    """Set a profile as active."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE candidate_profile SET is_active = 0")
        await db.execute("UPDATE candidate_profile SET is_active = 1 WHERE id = ?", (profile_id,))
        await db.commit()


async def delete_profile(profile_id: int):
    """Delete a profile."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM candidate_profile WHERE id = ?", (profile_id,))
        await db.commit()


async def set_resume_path(path: str, profile_id: Optional[int] = None):
    """Set the resume path for a profile."""
    if not profile_id:
        # Get active profile
        profile = await get_profile()
        if profile:
            profile_id = profile.id
    
    if profile_id:
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "UPDATE candidate_profile SET resume_path = ?, updated_at = ? WHERE id = ?",
                (path, datetime.utcnow().isoformat(), profile_id)
            )
            await db.commit()


async def upsert_jobs(jobs: List[Job]):
    """Insert or update multiple jobs."""
    async with aiosqlite.connect(DB_PATH) as db:
        for job in jobs:
            if not job.created_at:
                job.created_at = datetime.utcnow()
            
            await db.execute("""
                INSERT OR REPLACE INTO jobs (id, title, company, url, description, source, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (job.id, job.title, job.company, job.url, job.description, job.source, 
                  job.created_at.isoformat() if job.created_at else None))
        
        await db.commit()


async def get_jobs(limit: int = 20) -> List[Job]:
    """Get recent jobs."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
        ) as cursor:
            rows = await cursor.fetchall()
            return [Job(**dict(row)) for row in rows]


async def create_application(application: Application) -> Application:
    """Create a new application."""
    if not application.created_at:
        application.created_at = datetime.utcnow()
    application.updated_at = application.created_at
    
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO applications (id, job_id, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
        """, (application.id, application.job_id, application.status,
              application.created_at.isoformat(), application.updated_at.isoformat()))
        await db.commit()
    
    return application


async def update_application_status(app_id: str, status: str):
    """Update application status."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE applications SET status = ?, updated_at = ? WHERE id = ?",
            (status, datetime.utcnow().isoformat(), app_id)
        )
        await db.commit()


async def get_application(app_id: str) -> Optional[Application]:
    """Get an application by ID."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM applications WHERE id = ?", (app_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            return Application(**dict(row))


async def get_settings() -> Optional[Dict[str, Any]]:
    """Get application settings."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM settings WHERE id = 1") as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            return dict(row)


async def update_settings(settings: Dict[str, Any]) -> Dict[str, Any]:
    """Update application settings."""
    settings['updated_at'] = datetime.utcnow().isoformat()
    
    async with aiosqlite.connect(DB_PATH) as db:
        # Check if settings exist
        async with db.execute("SELECT id FROM settings WHERE id = 1") as cursor:
            exists = await cursor.fetchone()
        
        if exists:
            # Update existing settings
            fields = [f"{k} = ?" for k in settings.keys() if k != 'id']
            values = [v for k, v in settings.items() if k != 'id']
            query = f"UPDATE settings SET {', '.join(fields)} WHERE id = 1"
            await db.execute(query, values)
        else:
            # Insert new settings
            settings['id'] = 1
            fields = ', '.join(settings.keys())
            placeholders = ', '.join(['?' for _ in settings])
            query = f"INSERT INTO settings ({fields}) VALUES ({placeholders})"
            await db.execute(query, list(settings.values()))
        
        await db.commit()
    
    return await get_settings()
