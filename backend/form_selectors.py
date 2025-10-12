"""
Selector heuristics for common job application form elements.
These are used by Playwright to find and interact with application forms.
"""

# Selectors for finding the Apply button on job listing pages
APPLY_BUTTON_SELECTORS = [
    "text=/apply/i",
    "button:has-text('Apply')",
    "a:has-text('Apply')",
    "[data-qa='btn-apply']",
    "[data-qa='apply-button']",
    "button:has-text('Apply Now')",
    "a:has-text('Apply Now')",
    ".apply-button",
    "#apply-button",
    "button[class*='apply']",
    "a[class*='apply']",
]

# Selectors for submit buttons in application forms
SUBMIT_BUTTON_SELECTORS = [
    "button[type='submit']",
    "button:has-text('Submit')",
    "button:has-text('Submit Application')",
    "button:has-text('Apply')",
    "input[type='submit']",
    "[data-qa='submit-button']",
    "button:has-text('Send Application')",
    "button:has-text('Continue')",
    ".submit-button",
    "#submit-button",
]

# Selectors for file upload inputs (resume/CV)
FILE_INPUT_SELECTORS = [
    "input[type='file']",
    "input#resume",
    "input[name*='resume']",
    "input[name*='cv']",
    "input[name*='file']",
    "input[aria-label*='resume']",
    "input[aria-label*='cv']",
    "input[id*='resume']",
    "input[id*='cv']",
]

# Selectors for cover letter text areas
COVER_LETTER_SELECTORS = [
    "textarea[name*='cover']",
    "textarea#cover",
    "textarea[aria-label*='cover']",
    "textarea[placeholder*='cover']",
    "textarea[name*='letter']",
    "textarea[name*='message']",
    "textarea",  # Fallback to any textarea
]

# Field name patterns for form inputs
FIELD_PATTERNS = {
    "first_name": ["firstname", "first_name", "fname", "first-name", "given-name"],
    "last_name": ["lastname", "last_name", "lname", "last-name", "family-name"],
    "email": ["email", "e-mail", "mail"],
    "phone": ["phone", "telephone", "mobile", "tel"],
    "city": ["city", "location"],
    "country": ["country"],
    "linkedin": ["linkedin", "linked-in"],
    "github": ["github", "git-hub"],
    "portfolio": ["portfolio", "website", "url", "personal-website"],
}

# CAPTCHA detection patterns
CAPTCHA_INDICATORS = [
    "iframe[src*='recaptcha']",
    "iframe[src*='captcha']",
    ".g-recaptcha",
    "#recaptcha",
    "[class*='captcha']",
    "iframe[title*='reCAPTCHA']",
]

# 2FA detection patterns
TWO_FA_INDICATORS = [
    "text=/two.factor/i",
    "text=/2fa/i",
    "text=/verification code/i",
    "text=/verify/i",
    "input[name*='code']",
    "input[name*='otp']",
    "input[placeholder*='code']",
]


def get_field_selector(field_name: str) -> list:
    """Generate selectors for a given field name."""
    patterns = FIELD_PATTERNS.get(field_name, [field_name])
    selectors = []
    
    for pattern in patterns:
        selectors.extend([
            f"input[name='{pattern}']",
            f"input[id='{pattern}']",
            f"input[name*='{pattern}']",
            f"input[id*='{pattern}']",
            f"input[aria-label*='{pattern}']",
            f"input[placeholder*='{pattern}']",
        ])
    
    return selectors
