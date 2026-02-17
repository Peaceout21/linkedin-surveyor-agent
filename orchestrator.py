import asyncio
import sys

from browser_use import BrowserSession

from analyst import run_analyst
from config import MATCHES_FILE, PROGRESS_FILE, create_browser_profile
from scout import run_scout


async def main(company_id: str, title_keyword: str, target_designation: str) -> None:
    print("=" * 60)
    print("  LinkedIn Surveyor Agent — Fully Agentic Pipeline")
    print("=" * 60)
    print(f"  Company ID:   {company_id}")
    print(f"  Keyword:      {title_keyword}")
    print(f"  Designation:  {target_designation}")
    print("=" * 60)

    browser_session = BrowserSession(browser_profile=create_browser_profile())

    try:
        # --- Phase 1: Scout ---
        print("\n[Phase 1] Scouting profile URLs...")
        urls = await run_scout(company_id, title_keyword, browser_session)

        if not urls:
            print("[Phase 1] No URLs found. Exiting.")
            return

        print(f"[Phase 1] Complete — {len(urls)} URLs collected.\n")

        # --- Phase 2: Analyst ---
        print("[Phase 2] Analyzing profiles...")
        summary = await run_analyst(target_designation, urls, browser_session)

        # --- Final Report ---
        print("\n" + "=" * 60)
        print("  FINAL REPORT")
        print("=" * 60)
        print(f"  Total profiles scanned:  {summary['total']}")
        print(f"  Matches found:           {summary['matches']}")
        print(f"  Errors:                  {summary['errors']}")
        print(f"  Matches file:            {MATCHES_FILE}")
        print(f"  Progress checkpoint:     {PROGRESS_FILE}")
        print("=" * 60)

    finally:
        await browser_session.close()
        print("\n[Done] Browser session closed.")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Usage: python orchestrator.py <company_id> <title_keyword> <target_designation>")
        print("Example: python orchestrator.py 1234567 'software engineer' 'Senior Engineer'")
        sys.exit(1)

    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3]))
