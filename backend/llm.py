import os
from openai import OpenAI
from anthropic import Anthropic
from typing import Dict, Any, Optional
import json
import db

openai_client = None
anthropic_client = None
current_provider = "openai"
current_model = "gpt-4o-mini"


async def init_llm():
    """Initialize LLM clients based on settings."""
    global openai_client, anthropic_client, current_provider, current_model
    
    # Try to load settings from database
    settings = await db.get_settings()
    if settings:
        current_provider = settings.get('llm_provider', 'openai')
        current_model = settings.get('llm_model', 'gpt-4o-mini')
        api_key = settings.get('api_key')
        
        if api_key:
            if current_provider == 'openai':
                openai_client = OpenAI(api_key=api_key)
            elif current_provider == 'anthropic':
                anthropic_client = Anthropic(api_key=api_key)
            return
    
    # Fall back to environment variables
    openai_key = os.getenv("OPENAI_API_KEY")
    anthropic_key = os.getenv("ANTHROPIC_API_KEY")
    
    if openai_key:
        openai_client = OpenAI(api_key=openai_key)
        current_provider = "openai"
    elif anthropic_key:
        anthropic_client = Anthropic(api_key=anthropic_key)
        current_provider = "anthropic"
        current_model = "claude-3-5-sonnet-20241022"
    else:
        print("Warning: No API keys set. LLM features will be stubbed.")


def call_llm(system_prompt: str, user_prompt: str, response_format: Optional[str] = None) -> str:
    """Call the configured LLM provider."""
    if current_provider == "openai" and openai_client:
        try:
            kwargs = {
                "model": current_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                "temperature": 0.3
            }
            if response_format == "json":
                kwargs["response_format"] = {"type": "json_object"}
            
            response = openai_client.chat.completions.create(**kwargs)
            return response.choices[0].message.content
        except Exception as e:
            print(f"OpenAI API error: {e}")
            return None
    
    elif current_provider == "anthropic" and anthropic_client:
        try:
            response = anthropic_client.messages.create(
                model=current_model,
                max_tokens=1024,
                system=system_prompt,
                messages=[
                    {"role": "user", "content": user_prompt}
                ]
            )
            return response.content[0].text
        except Exception as e:
            print(f"Anthropic API error: {e}")
            return None
    
    return None


def cv_to_profile(cv_text: str) -> Dict[str, Any]:
    """
    Parse CV text and extract comprehensive structured profile data.
    Returns: All profile fields including personal info, skills, experience, etc.
    """
    if not openai_client and not anthropic_client:
        # Stub response if no API key
        return {
            "first_name": "John",
            "last_name": "Doe",
            "email": "john@example.com",
            "phone": "+1234567890",
            "city": "San Francisco",
            "country": "USA",
            "linkedin": "https://linkedin.com/in/johndoe",
            "github": "https://github.com/johndoe",
            "skills": ["Python", "JavaScript", "React", "FastAPI"],
            "titles": ["Software Engineer", "Full Stack Developer"],
            "job_search_titles": ["Software Engineer", "Backend Developer", "Full Stack Engineer"]
        }
    
    system_prompt = """You are an expert CV parser. Extract ALL available information from the CV.
Return JSON with the following fields (use null if not found):
- first_name: First name
- last_name: Last name
- email: Email address
- phone: Phone number
- city: Current city (e.g., "London", "Manchester", "Ilford")
- county: County/region/state if mentioned (e.g., "Essex", "Greater London", "Yorkshire")
- country: Current country (e.g., "United Kingdom", "USA", "Canada")
- linkedin: LinkedIn profile URL
- github: GitHub profile URL
- portfolio: Portfolio/website URL
- skills: Array of technical skills
- titles: Array of job titles/roles from work history
- job_search_titles: Array of 3-5 job titles this person should search for based on their experience and skills

IMPORTANT for location fields:
- Extract city, county, and country separately if available in the CV
- For UK addresses, try to identify the county (e.g., Essex, Kent, Surrey)
- Be specific about the location to help with job searches

Be thorough and extract everything you can find. Only use information explicitly stated in the CV."""
    
    user_prompt = f"Extract ALL information from this CV and return complete JSON:\n\n{cv_text[:6000]}"
    
    result_text = call_llm(system_prompt, user_prompt, "json")
    
    if result_text:
        try:
            data = json.loads(result_text)
            # Ensure job_search_titles is set from titles if not provided
            if not data.get('job_search_titles') and data.get('titles'):
                data['job_search_titles'] = data['titles'][:3]
            return data
        except Exception as e:
            print(f"Error parsing CV JSON: {e}")
    
    return {
        "skills": [],
        "titles": [],
        "job_search_titles": []
    }


def extract_requirements(jd_text: str) -> Dict[str, Any]:
    """
    Extract job requirements from job description.
    Returns: { must_haves: [...], nice_to_haves: [...], keywords: [...] }
    """
    if not openai_client and not anthropic_client:
        # Stub response
        return {
            "must_haves": ["Programming experience", "Problem solving"],
            "nice_to_haves": ["Open source contributions"],
            "keywords": ["software", "development", "engineering"]
        }
    
    system_prompt = """You are a job requirements analyzer. Extract key requirements from the job description.
Return JSON with: must_haves (required qualifications), nice_to_haves (preferred qualifications), 
keywords (important technical terms and concepts).
Focus on skills, experience, and qualifications."""
    
    user_prompt = f"Analyze this job description and return JSON:\n\n{jd_text[:3000]}"
    
    result_text = call_llm(system_prompt, user_prompt, "json")
    
    if result_text:
        try:
            return json.loads(result_text)
        except:
            pass
    
    return {
        "must_haves": [],
        "nice_to_haves": [],
        "keywords": []
    }


def tailor_materials(requirements: Dict[str, Any], profile: Dict[str, Any]) -> Dict[str, str]:
    """
    Tailor CV and cover letter based on job requirements and candidate profile.
    Returns: { cv_md: "...", cover_letter_txt: "..." }
    """
    if not openai_client and not anthropic_client:
        # Stub response
        return {
            "cv_md": f"""# {profile.get('first_name', 'Candidate')} {profile.get('last_name', '')}

## Skills
{', '.join(profile.get('skills', [])[:10])}

## Experience
{', '.join(profile.get('titles', [])[:3])}

Tailored for the position based on requirements.""",
            "cover_letter_txt": f"""Dear Hiring Manager,

I am excited to apply for this position. My background in {', '.join(profile.get('skills', [])[:3])} aligns well with your requirements.

I look forward to discussing how I can contribute to your team.

Best regards,
{profile.get('first_name', 'Candidate')}"""
        }
    
    # Prepare profile summary
    profile_summary = f"""
Name: {profile.get('first_name', '')} {profile.get('last_name', '')}
Skills: {', '.join(profile.get('skills', [])[:15])}
Titles: {', '.join(profile.get('titles', [])[:5])}
"""
    
    # Generate tailored CV
    cv_system = """You are a professional CV writer. Create a concise, tailored CV in Markdown format.
Rules:
- Only use information from the provided profile - do NOT invent experience, dates, or skills
- Emphasize skills and experiences that match the job requirements
- Keep it factual and concise (max 400 words)
- Format: # Name, ## Skills (bullet list), ## Experience (bullet list of titles)
- Reorder bullets to highlight most relevant items first"""
    
    cv_user = f"""Profile:
{profile_summary}

Job Requirements:
Must-haves: {', '.join(requirements.get('must_haves', [])[:5])}
Nice-to-haves: {', '.join(requirements.get('nice_to_haves', [])[:5])}

Create a tailored CV emphasizing relevant skills and experience."""
    
    cv_md = call_llm(cv_system, cv_user)
    
    # Generate cover letter
    letter_system = """You are a professional cover letter writer. Write a concise, compelling cover letter.
Rules:
- Maximum 100 words
- Reference 2 specific overlaps between candidate profile and job requirements
- Be genuine and professional, not generic
- Only use facts from the provided profile
- Format: brief introduction, 2 concrete matching points, closing"""
    
    letter_user = f"""Profile:
{profile_summary}

Job Requirements:
Must-haves: {', '.join(requirements.get('must_haves', [])[:5])}
Keywords: {', '.join(requirements.get('keywords', [])[:5])}

Write a tailored cover letter (max 100 words)."""
    
    cover_letter = call_llm(letter_system, letter_user)
    
    if not cv_md or not cover_letter:
        # Fallback
        return {
            "cv_md": f"# {profile.get('first_name', '')} {profile.get('last_name', '')}\n\n## Skills\n{', '.join(profile.get('skills', []))}",
            "cover_letter_txt": f"Dear Hiring Manager,\n\nI am interested in this position.\n\nBest regards,\n{profile.get('first_name', '')}"
        }
    
    return {
        "cv_md": cv_md,
        "cover_letter_txt": cover_letter
    }
