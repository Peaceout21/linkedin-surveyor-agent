This `setup.md` is designed as a **"one-click" specification**. You can hand this entire file to a coding agent (like Claude Code, Gemini CLI, or Cursor or codex), and it contains all the instructions, scripts, and architectural logic needed to build the system in your GCP VM.

---

# Project Specification: LinkedIn Stealth Surveyor Agent

## 1. Overview

This project builds a dual-phase agentic scraper on a GCP `e2-standard-2`. It is designed to find 2nd-degree connections at a specific company who have *ever* held a specific designation "K".

### The Architecture

* **Phase 1 (The Scout):** Uses Playwright to navigate LinkedIn search results and collect profile URLs.
* **Phase 2 (The Analyst):** Uses a Vision-based LLM (Gemini 1.5 Flash) to visit each URL, expand the "Experience" section, and reason through the career history.

---

## 2. Directory Structure

The agent should create the following hierarchy in the VM:

```text
linkedin_agent/
├── .env                # API Keys (GOOGLE_API_KEY)
├── session_data/       # Persistent Chrome cookies
├── data/               # Input/Output storage
│   ├── scout_urls.txt  # Phase 1 output
│   └── matches.csv     # Final Phase 2 results
├── scout.py            # URL collection logic
└── analyst.py          # Vision-based history analyzer

```

---

## 3. Environment Setup (VM Bash Script)

The agent should execute these commands to prepare the `e2-standard-2` environment:

```bash
# System Prep
sudo apt-get update && sudo apt-get install -y xvfb libgbm-dev libnss3
python3 -m venv venv
source venv/bin/activate

# Dependencies
pip install browser-use playwright-stealth langchain-google-genai python-dotenv
playwright install chromium

```

---

## 4. Phase 1: The Scout (`scout.py`)

This script handles the search and URL extraction.

```python
import asyncio
from playwright.async_api import async_playwright
from playwright_stealth import stealth_async

async def run_scout(company_id, title_keyword):
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir="./session_data",
            headless=False
        )
        page = await context.new_page()
        await stealth_async(page)
        
        # Build Search URL for 2nd degree connections
        url = f"https://www.linkedin.com/search/results/people/?network=%5B%22S%22%5D&currentCompany=%5B%22{company_id}%22%5D&keywords={title_keyword}"
        await page.goto(url)
        await page.wait_for_selector(".reusable-search__result-container")

        # Extract URLs
        urls = await page.evaluate('''() => {
            return Array.from(document.querySelectorAll('.entity-result__title-text a')).map(el => el.href.split('?')[0]);
        }''')
        
        with open("data/scout_urls.txt", "w") as f:
            f.write("\n".join(set(urls)))
        
        await context.close()

if __name__ == "__main__":
    import sys
    asyncio.run(run_scout(sys.argv[1], sys.argv[2]))

```

---

## 5. Phase 2: The Analyst (`analyst.py`)

This script uses the `browser-use` vision agent to do the "thinking."

```python
import asyncio
from browser_use import Agent
from langchain_google_genai import ChatGoogleGenerativeAI
import os

async def analyze_history(profile_url, target_designation):
    llm = ChatGoogleGenerativeAI(model="gemini-1.5-flash")
    
    # The 'Agentic' instruction for Vision
    task = (
        f"Navigate to {profile_url}. Find the Experience section. "
        f"If there is a 'Show all experiences' button, click it. "
        f"Look through every job title in the history. "
        f"If the person was ever a '{target_designation}', return 'MATCH: [Name]'. "
        f"Otherwise return 'NO MATCH'."
    )
    
    agent = Agent(task=task, llm=llm)
    result = await agent.run()
    return result

if __name__ == "__main__":
    import sys
    asyncio.run(analyze_history(sys.argv[1], sys.argv[2]))

```

---

## 6. The Agentic Instruction (`AGENT_TASK.md`)

Provide this to your CLI tool to run the project:

> **Role**: Recruitment Intelligence Agent.
> **Task**:
> 1. Run `scout.py` with the target Company ID and Title.
> 2. Read `data/scout_urls.txt`.
> 3. For each URL, run `analyst.py`. **Constraint**: Wait 45-60 seconds between calls to remain stealthy.
> 4. If `analyst.py` returns a 'MATCH', log the Name and URL to `data/matches.csv`.
> 5. Report the total count of matches to the user at the end.
> 
> 

---

### Important VM Note for Execution

Since you are in a terminal-only GCP VM, always prefix your execution with **XVFB** so the browser has a "virtual screen" to render the vision screenshots:
`xvfb-run --server-args="-screen 0 1280x720x24" [your_command]`

**Would you like me to help you find the Company IDs for your target "XYZ Company" so you can fill in the search URL?**


Please note :
You need to check if its running properly 
