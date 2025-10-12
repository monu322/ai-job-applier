import asyncio
import os
import tempfile
from typing import Dict, Any, Callable
from playwright.async_api import async_playwright, Page, Browser
from llm import extract_requirements, tailor_materials
from form_selectors import (
    APPLY_BUTTON_SELECTORS,
    SUBMIT_BUTTON_SELECTORS,
    FILE_INPUT_SELECTORS,
    COVER_LETTER_SELECTORS,
    CAPTCHA_INDICATORS,
    TWO_FA_INDICATORS,
    get_field_selector
)
import db


async def emit_progress(tracking_id: str, step: str, label: str, pct: int, emit_fn: Callable):
    """Emit progress update via callback function."""
    await emit_fn(tracking_id, {
        "step": step,
        "label": label,
        "pct": pct
    })


async def try_fill_field(page: Page, field_name: str, value: str) -> bool:
    """Try to fill a form field using multiple selectors."""
    if not value:
        return False
    
    selectors = get_field_selector(field_name)
    for selector in selectors:
        try:
            element = await page.query_selector(selector)
            if element:
                await element.fill(str(value))
                print(f"Filled {field_name} using {selector}")
                return True
        except Exception as e:
            continue
    
    print(f"Could not find field: {field_name}")
    return False


async def try_click_element(page: Page, selectors: list, timeout: int = 5000) -> bool:
    """Try to click an element using multiple selectors."""
    for selector in selectors:
        try:
            element = await page.query_selector(selector)
            if element and await element.is_visible():
                await element.click(timeout=timeout)
                print(f"Clicked element: {selector}")
                return True
        except Exception as e:
            continue
    
    return False


async def check_for_captcha_or_2fa(page: Page) -> str:
    """Check if CAPTCHA or 2FA is present on the page."""
    # Check for CAPTCHA
    for selector in CAPTCHA_INDICATORS:
        try:
            element = await page.query_selector(selector)
            if element:
                return "captcha"
        except:
            continue
    
    # Check for 2FA
    for selector in TWO_FA_INDICATORS:
        try:
            element = await page.query_selector(selector)
            if element:
                return "2fa"
        except:
            continue
    
    return None


async def run_apply(tracking_id: str, request: Dict[str, Any], emit_fn: Callable):
    """
    Run the complete application pipeline.
    
    Args:
        tracking_id: Unique ID for this application
        request: { job_id, apply_url, job_text }
        emit_fn: Async callback function to emit progress updates
    """
    try:
        # Get candidate profile
        profile = await db.get_profile()
        if not profile:
            await emit_fn(tracking_id, {
                "step": "error",
                "label": "No profile found. Please create a profile first.",
                "pct": 0
            })
            await db.update_application_status(tracking_id, "failed")
            return
        
        profile_dict = profile.model_dump()
        
        # Step 1: Reading description
        await emit_progress(tracking_id, "reading", "Reading job description...", 10, emit_fn)
        requirements = extract_requirements(request["job_text"])
        await asyncio.sleep(0.5)  # Brief pause for visibility
        
        # Step 2: Tailoring materials
        await emit_progress(tracking_id, "tailoring", "Tailoring CV and cover letter...", 35, emit_fn)
        materials = tailor_materials(requirements, profile_dict)
        
        # Save tailored CV to temporary file
        temp_cv = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False, encoding='utf-8') as f:
                f.write(materials["cv_md"])
                temp_cv = f.name
        except Exception as e:
            print(f"Error saving temp CV: {e}")
        
        await asyncio.sleep(0.5)
        
        # Step 3: Open browser and navigate
        await emit_progress(tracking_id, "opening", "Opening application page...", 55, emit_fn)
        
        async with async_playwright() as p:
            # Launch non-headless browser (visible to user)
            browser = await p.chromium.launch(headless=False)
            context = await browser.new_context()
            page = await context.new_page()
            
            try:
                # Navigate to application URL
                await page.goto(request["apply_url"], wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(2)  # Let page load
                
                # Try to find and click Apply button if needed
                apply_clicked = await try_click_element(page, APPLY_BUTTON_SELECTORS)
                if apply_clicked:
                    await asyncio.sleep(2)  # Wait for form to appear
                
                # Step 4: Fill form
                await emit_progress(tracking_id, "filling", "Filling application form...", 70, emit_fn)
                
                # Fill basic fields
                await try_fill_field(page, "first_name", profile_dict.get("first_name"))
                await try_fill_field(page, "last_name", profile_dict.get("last_name"))
                await try_fill_field(page, "email", profile_dict.get("email"))
                await try_fill_field(page, "phone", profile_dict.get("phone"))
                await try_fill_field(page, "city", profile_dict.get("city"))
                await try_fill_field(page, "country", profile_dict.get("country"))
                await try_fill_field(page, "linkedin", profile_dict.get("linkedin"))
                await try_fill_field(page, "github", profile_dict.get("github"))
                await try_fill_field(page, "portfolio", profile_dict.get("portfolio"))
                
                await asyncio.sleep(1)
                
                # Upload resume if field exists
                file_uploaded = False
                resume_path = profile_dict.get("resume_path") or temp_cv
                
                if resume_path and os.path.exists(resume_path):
                    for selector in FILE_INPUT_SELECTORS:
                        try:
                            file_input = await page.query_selector(selector)
                            if file_input:
                                await file_input.set_input_files(resume_path)
                                print(f"Uploaded file: {resume_path}")
                                file_uploaded = True
                                break
                        except Exception as e:
                            continue
                
                await asyncio.sleep(1)
                
                # Fill cover letter if textarea exists
                cover_filled = False
                for selector in COVER_LETTER_SELECTORS:
                    try:
                        textarea = await page.query_selector(selector)
                        if textarea:
                            await textarea.fill(materials["cover_letter_txt"])
                            print(f"Filled cover letter")
                            cover_filled = True
                            break
                    except Exception as e:
                        continue
                
                await asyncio.sleep(1)
                
                # Step 5: Submit
                await emit_progress(tracking_id, "submitting", "Submitting application...", 85, emit_fn)
                
                # Check for CAPTCHA/2FA before submitting
                verification_type = await check_for_captcha_or_2fa(page)
                if verification_type:
                    await emit_progress(
                        tracking_id,
                        "verification",
                        f"Please complete {verification_type.upper()} verification in the browser window...",
                        90,
                        emit_fn
                    )
                    # Wait for user to complete verification
                    await asyncio.sleep(10)
                
                # Try to submit
                submit_clicked = await try_click_element(page, SUBMIT_BUTTON_SELECTORS, timeout=10000)
                
                if submit_clicked:
                    await asyncio.sleep(3)  # Wait for submission to process
                    
                    # Check again for post-submit verification
                    verification_type = await check_for_captcha_or_2fa(page)
                    if verification_type:
                        await emit_progress(
                            tracking_id,
                            "verification",
                            f"Please complete final verification in the browser window...",
                            95,
                            emit_fn
                        )
                        await asyncio.sleep(10)
                    
                    # Step 6: Done
                    await emit_progress(
                        tracking_id,
                        "done",
                        "Application submitted! Please verify confirmation in the browser.",
                        100,
                        emit_fn
                    )
                    await db.update_application_status(tracking_id, "submitted")
                else:
                    # No submit button found
                    await emit_progress(
                        tracking_id,
                        "manual",
                        "Form filled but no submit button found. Please submit manually.",
                        100,
                        emit_fn
                    )
                    await db.update_application_status(tracking_id, "manual")
                
                # Keep browser open for user to verify
                await asyncio.sleep(30)  # Keep open for 30 seconds
                
            except Exception as e:
                print(f"Error during application: {e}")
                await emit_progress(
                    tracking_id,
                    "error",
                    f"Error: {str(e)}",
                    100,
                    emit_fn
                )
                await db.update_application_status(tracking_id, "failed")
            finally:
                # Clean up temp CV file
                if temp_cv and os.path.exists(temp_cv):
                    try:
                        os.unlink(temp_cv)
                    except:
                        pass
                
                # Browser will close automatically
                await browser.close()
    
    except Exception as e:
        print(f"Fatal error in run_apply: {e}")
        await emit_progress(
            tracking_id,
            "error",
            f"Fatal error: {str(e)}",
            0,
            emit_fn
        )
        await db.update_application_status(tracking_id, "failed")
