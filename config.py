import asyncio
import csv
import random
from pathlib import Path

from browser_use import ActionResult, BrowserProfile, Tools
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()

# --- Path constants ---
DATA_DIR = Path("data")
SCOUT_URLS_FILE = DATA_DIR / "scout_urls.txt"
MATCHES_FILE = DATA_DIR / "matches.csv"
PROGRESS_FILE = DATA_DIR / "progress.json"

DATA_DIR.mkdir(exist_ok=True)


def create_llm():
    """Return the shared LLM instance."""
    return ChatGoogleGenerativeAI(model="gemini-1.5-flash")


def create_browser_profile():
    """Return a BrowserProfile with persistent session data."""
    return BrowserProfile(
        user_data_dir="./session_data",
        headless=True,
        keep_alive=True,
        args=["--no-sandbox", "--disable-dev-shm-usage"],
    )


def create_tools():
    """Return a Tools instance with custom stealth_wait and save_match actions."""
    tools = Tools()

    @tools.action("Wait a random amount of time to appear human-like and avoid rate limits")
    async def stealth_wait(min_seconds: int = 30, max_seconds: int = 75) -> ActionResult:
        delay = random.uniform(min_seconds, max_seconds)
        await asyncio.sleep(delay)
        return ActionResult(
            extracted_content=f"Waited {delay:.0f}s for stealth.",
            long_term_memory=f"Stealth waited {delay:.0f}s to avoid detection.",
        )

    @tools.action("Save a matched profile to the matches CSV file")
    async def save_match(name: str, url: str) -> ActionResult:
        file_exists = MATCHES_FILE.exists()
        with open(MATCHES_FILE, "a", newline="") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["Name", "URL"])
            writer.writerow([name, url])
        return ActionResult(
            extracted_content=f"Saved match: {name} — {url}",
            long_term_memory=f"Saved match to CSV: {name}",
        )

    return tools
