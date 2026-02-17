import asyncio
import re
import sys

from browser_use import Agent, BrowserSession

from config import (
    DATA_DIR,
    SCOUT_URLS_FILE,
    create_browser_profile,
    create_llm,
    create_tools,
)

LINKEDIN_PROFILE_RE = re.compile(r"https?://(?:www\.)?linkedin\.com/in/[A-Za-z0-9\-_%]+")


def _build_search_url(company_id: str, title_keyword: str) -> str:
    return (
        f"https://www.linkedin.com/search/results/people/"
        f"?network=%5B%22S%22%5D"
        f"&currentCompany=%5B%22{company_id}%22%5D"
        f"&keywords={title_keyword}"
    )


def _extract_urls_from_text(text: str) -> set[str]:
    """Pull linkedin.com/in/* URLs from arbitrary text."""
    urls = set()
    for match in LINKEDIN_PROFILE_RE.finditer(text):
        url = match.group(0).split("?")[0].rstrip("/")
        urls.add(url)
    return urls


async def run_scout(
    company_id: str,
    title_keyword: str,
    browser_session: BrowserSession | None = None,
) -> list[str]:
    """Run the scouting agent. Returns a list of profile URLs."""
    search_url = _build_search_url(company_id, title_keyword)

    task = f"""You are a LinkedIn profile URL collector.

1. Navigate to this LinkedIn search URL:
   {search_url}

2. Wait for the search results page to load fully.

3. Extract ALL profile URLs from the search results. Profile URLs look like
   https://www.linkedin.com/in/some-name. Collect the href of every person result link.

4. After extracting URLs from the current page, look for a pagination "Next" button.
   If it exists, call stealth_wait first, then click "Next" and repeat extraction.
   Continue until there are no more pages or you have collected at least 100 URLs.

5. If you see a rate-limit warning or CAPTCHA, call stealth_wait with min_seconds=60
   and max_seconds=120, then try again.

6. When finished, write ALL collected URLs (one per line) to the file "scout_urls.txt"
   using the write_file action.

7. Call done with the total number of URLs collected.
"""

    owns_session = browser_session is None
    if owns_session:
        browser_session = BrowserSession(browser_profile=create_browser_profile())

    agent = Agent(
        task=task,
        llm=create_llm(),
        browser_session=browser_session,
        tools=create_tools(),
        use_vision=True,
        max_failures=5,
        file_system_path=str(DATA_DIR),
    )

    history = await agent.run(max_steps=200)

    # --- Collect URLs: file + extracted_content fallback ---
    collected_urls: set[str] = set()

    # Read from file if agent wrote it
    if SCOUT_URLS_FILE.exists():
        with open(SCOUT_URLS_FILE) as f:
            for line in f:
                line = line.strip()
                if line:
                    collected_urls.update(_extract_urls_from_text(line))

    # Also scan agent's extracted_content for any URLs the agent mentioned
    for item in history.history:
        for result in item.result:
            if result.extracted_content:
                collected_urls.update(_extract_urls_from_text(result.extracted_content))

    # Deduplicate and save final list
    url_list = sorted(collected_urls)
    with open(SCOUT_URLS_FILE, "w") as f:
        f.write("\n".join(url_list))

    print(f"[Scout] Collected {len(url_list)} unique profile URLs.")

    if owns_session:
        await browser_session.close()

    return url_list


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python scout.py <company_id> <title_keyword>")
        sys.exit(1)
    asyncio.run(run_scout(sys.argv[1], sys.argv[2]))
