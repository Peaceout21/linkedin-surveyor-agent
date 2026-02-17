import asyncio
import json
import sys

from browser_use import Agent, BrowserSession

from config import (
    MATCHES_FILE,
    PROGRESS_FILE,
    SCOUT_URLS_FILE,
    create_browser_profile,
    create_llm,
    create_tools,
)


def _load_progress() -> dict:
    """Load checkpoint of already-processed URLs."""
    if PROGRESS_FILE.exists():
        with open(PROGRESS_FILE) as f:
            return json.load(f)
    return {"completed": [], "errors": []}


def _save_progress(progress: dict) -> None:
    with open(PROGRESS_FILE, "w") as f:
        json.dump(progress, f, indent=2)


def _build_profile_task(profile_url: str, target_designation: str) -> str:
    return f"""You are a LinkedIn profile analyst.

1. First, call stealth_wait to pause before navigating.

2. Navigate to this profile: {profile_url}

3. Find the Experience section on the profile page.

4. If there is a "Show all experiences" or "Show all N experiences" button, click it
   to expand the full experience list.

5. Read through EVERY job title in their career history.

6. Determine if this person was EVER a "{target_designation}" (or a very close variant
   of that title) at any point in their career.

7. If they match: call save_match with the person's full name and the URL "{profile_url}",
   then call done with "MATCH: [their full name]".

8. If they do NOT match: call done with "NO MATCH".

9. If the profile is unavailable or you encounter an error, call done with
   "ERROR: [brief reason]".
"""


async def run_analyst(
    target_designation: str,
    urls: list[str] | None = None,
    browser_session: BrowserSession | None = None,
) -> dict:
    """Analyze profiles for the target designation. Returns a summary dict."""
    # Load URLs from file if not provided
    if urls is None:
        if not SCOUT_URLS_FILE.exists():
            print(f"[Analyst] {SCOUT_URLS_FILE} not found. Run scout.py first.")
            return {"matches": 0, "errors": 0, "total": 0}
        with open(SCOUT_URLS_FILE) as f:
            urls = [line.strip() for line in f if line.strip()]

    progress = _load_progress()
    completed_set = set(progress["completed"])

    # Filter out already-processed URLs for crash recovery
    pending_urls = [u for u in urls if u not in completed_set]
    total = len(urls)
    already_done = len(urls) - len(pending_urls)

    if already_done > 0:
        print(f"[Analyst] Resuming — {already_done}/{total} already processed.")

    if not pending_urls:
        print("[Analyst] All profiles already processed.")
        return {
            "matches": len(progress.get("matches", [])),
            "errors": len(progress["errors"]),
            "total": total,
        }

    print(f"[Analyst] Processing {len(pending_urls)} profiles...")

    owns_session = browser_session is None
    if owns_session:
        browser_session = BrowserSession(browser_profile=create_browser_profile())

    llm = create_llm()
    tools = create_tools()
    match_count = already_done and sum(
        1 for u in progress["completed"] if u in set(progress.get("matches", []))
    )
    error_count = len(progress["errors"])

    agent = None

    for i, url in enumerate(pending_urls, 1):
        idx = already_done + i
        print(f"[Analyst] ({idx}/{total}) Checking: {url}")

        task_prompt = _build_profile_task(url, target_designation)

        try:
            if agent is None:
                # First URL: create the agent
                agent = Agent(
                    task=task_prompt,
                    llm=llm,
                    browser_session=browser_session,
                    tools=tools,
                    use_vision=True,
                    max_failures=3,
                )
                history = await agent.run(max_steps=50)
            else:
                # Subsequent URLs: reuse agent with add_new_task
                agent.add_new_task(task_prompt)
                history = await agent.run(max_steps=50)

            # Check result
            result_text = ""
            if history.final_result():
                result_text = str(history.final_result())

            if "MATCH:" in result_text:
                name = result_text.split("MATCH:")[1].strip().strip("'\"")
                match_count += 1
                progress.setdefault("matches", []).append(url)
                print(f"  -> MATCH: {name}")
            elif "ERROR:" in result_text:
                error_count += 1
                progress["errors"].append(url)
                print(f"  -> Error: {result_text}")
            else:
                print(f"  -> No match")

        except Exception as e:
            error_count += 1
            progress["errors"].append(url)
            print(f"  -> Exception: {e}")

        # Checkpoint progress after each profile
        progress["completed"].append(url)
        _save_progress(progress)

    summary = {"matches": match_count, "errors": error_count, "total": total}
    print(f"\n[Analyst] Done. Matches: {match_count}, Errors: {error_count}, Total: {total}")
    print(f"[Analyst] Results saved to {MATCHES_FILE}")

    if owns_session:
        await browser_session.close()

    return summary


if __name__ == "__main__":
    if len(sys.argv) == 3:
        # Single profile mode
        from config import create_browser_profile

        async def _single():
            session = BrowserSession(browser_profile=create_browser_profile())
            task = _build_profile_task(sys.argv[1], sys.argv[2])
            agent = Agent(
                task=task,
                llm=create_llm(),
                browser_session=session,
                tools=create_tools(),
                use_vision=True,
                max_failures=3,
            )
            history = await agent.run(max_steps=50)
            print(history.final_result())
            await session.close()

        asyncio.run(_single())
    elif len(sys.argv) == 2:
        # Batch mode
        asyncio.run(run_analyst(sys.argv[1]))
    else:
        print("Usage:")
        print("  Single:  python analyst.py <profile_url> <designation>")
        print("  Batch:   python analyst.py <designation>")
        sys.exit(1)
