"""
finder.py — Agentic LinkedIn 2nd-degree connection finder.

The agent receives plain-language criteria and autonomously decides the best
LinkedIn search strategy. No company IDs or hardcoded URLs required.

Usage examples:
  python finder.py --designation "VP Sales" --company "Google"
  python finder.py --name "Rahul Sharma" --designation "Product Manager"
  python finder.py --source https://www.linkedin.com/in/someone --company "Stripe"
  python finder.py --company "OpenAI" --designation "Research Scientist" --name "John"
"""

import argparse
import asyncio
import re
import sys
from dataclasses import dataclass

from browser_use import Agent, BrowserSession

from analyst import run_analyst
from config import (
    DATA_DIR,
    PROGRESS_FILE,
    SCOUT_URLS_FILE,
    create_browser_profile,
    create_llm,
    create_tools,
)

LINKEDIN_PROFILE_RE = re.compile(r"https?://(?:www\.)?linkedin\.com/in/[A-Za-z0-9\-_%]+")


@dataclass
class SearchCriteria:
    company: str | None = None
    designation: str | None = None
    name: str | None = None
    source_url: str | None = None  # profile URL for "connection of" context

    def describe(self) -> str:
        parts = []
        if self.designation:
            parts.append(f'Designation / job title: "{self.designation}"')
        if self.company:
            parts.append(f'Company: "{self.company}"')
        if self.name:
            parts.append(f'Person name contains: "{self.name}"')
        if self.source_url:
            parts.append(f"Source profile (for connection context): {self.source_url}")
        return "\n".join(parts) if parts else "No criteria specified."

    def is_empty(self) -> bool:
        return not any([self.company, self.designation, self.name, self.source_url])


def _build_scout_task(criteria: SearchCriteria) -> str:
    return f"""You are an expert LinkedIn people-search agent. Your goal is to find all
2nd-degree connections on LinkedIn that match the criteria below, then save their profile URLs.

=== SEARCH CRITERIA ===
{criteria.describe()}

=== YOUR STRATEGY (decide the best approach) ===

**Step 1 — Understand what you have:**
- You have some combination of: company name, job title/designation, person name, or a source profile URL.
- Your goal is always 2nd-degree connections (people two hops away from the logged-in account).

**Step 2 — Build the best LinkedIn search:**

Option A — If a COMPANY NAME is given:
  1. Go to https://www.linkedin.com/search/results/people/ and open "All filters".
  2. In the "Current company" filter, type the company name and select the matching suggestion.
  3. This will fill in the correct company ID automatically — no manual ID lookup needed.
  4. Also apply the "2nd-degree connections" network filter.
  5. If a designation is given, add it to the "Title" filter or the keyword search bar.
  6. If a name is given, add it to the search bar (first/last name).

Option B — If ONLY a designation / title is given:
  1. Go to https://www.linkedin.com/search/results/people/
  2. Type the designation in the search bar.
  3. Apply the "2nd-degree connections" network filter.
  4. Use the "Title" filter if available.

Option C — If ONLY a name is given:
  1. Go to https://www.linkedin.com/search/results/people/
  2. Type the name in the search bar.
  3. Apply the "2nd-degree connections" network filter.

Option D — If a SOURCE PROFILE URL is given:
  1. Navigate to that profile.
  2. Click "See connections" or the connections count to view their connections.
  3. Apply any extra filters (company, designation) from there.
  4. Alternatively, use LinkedIn search with those filters plus the 2nd-degree network filter.

**ALWAYS apply the 2nd-degree connections filter** unless you have a specific reason not to.

**Step 3 — Extract profile URLs:**
- Collect every profile link (linkedin.com/in/*) from the search results.
- If the result shows a CAPTCHA or rate-limit warning, call stealth_wait with
  min_seconds=90, max_seconds=150, then retry.

**Step 4 — Paginate:**
- After collecting URLs from the current page, look for a "Next" button.
- Call stealth_wait before clicking Next.
- Repeat until no more pages or 150 URLs collected.

**Step 5 — Save results:**
- Write all collected URLs (one per line) to "scout_urls.txt" using the write_file action.
- Call done with the total count.

=== IMPORTANT NOTES ===
- Use vision to read the page — do not guess selectors.
- If a filter UI element is not found, try an alternative approach.
- Quality over quantity: only collect profiles that seem to match the criteria based on
  the visible snippet (name, title, company shown in search results).
- Think before each action. Be methodical.
"""


def _extract_urls_from_text(text: str) -> set[str]:
    urls = set()
    for match in LINKEDIN_PROFILE_RE.finditer(text):
        url = match.group(0).split("?")[0].rstrip("/")
        urls.add(url)
    return urls


async def run_finder(criteria: SearchCriteria) -> dict:
    """Full pipeline: agentic scout → analyst. Returns summary dict."""

    if criteria.is_empty():
        print("[Finder] No search criteria provided. Aborting.")
        return {}

    print("\n" + "=" * 60)
    print("  LinkedIn Finder — Agentic Search")
    print("=" * 60)
    print(criteria.describe())
    print("=" * 60)

    # Clear previous progress for a fresh run
    if PROGRESS_FILE.exists():
        PROGRESS_FILE.unlink()
    if SCOUT_URLS_FILE.exists():
        SCOUT_URLS_FILE.unlink()

    browser_session = BrowserSession(browser_profile=create_browser_profile())

    try:
        # ── Phase 1: Agentic Scout ─────────────────────────────────────────
        print("\n[Phase 1] Scout agent searching LinkedIn...")

        agent = Agent(
            task=_build_scout_task(criteria),
            llm=create_llm(),
            browser_session=browser_session,
            tools=create_tools(),
            use_vision=True,
            max_failures=5,
            file_system_path=str(DATA_DIR),
            extend_system_message=(
                "You are operating on LinkedIn. Be patient, methodical, and stealthy. "
                "Always wait for pages to fully load before reading content. "
                "When in doubt about a UI element, use vision to inspect it."
            ),
        )

        history = await agent.run(max_steps=200)

        # Collect URLs from file + agent extracted_content fallback
        collected: set[str] = set()
        if SCOUT_URLS_FILE.exists():
            with open(SCOUT_URLS_FILE) as f:
                for line in f:
                    collected.update(_extract_urls_from_text(line.strip()))

        for item in history.history:
            for result in item.result:
                if result.extracted_content:
                    collected.update(_extract_urls_from_text(result.extracted_content))

        urls = sorted(collected)
        with open(SCOUT_URLS_FILE, "w") as f:
            f.write("\n".join(urls))

        print(f"[Phase 1] Complete — {len(urls)} profile URLs found.\n")

        if not urls:
            print("[Phase 1] No URLs found. Try different criteria.")
            return {"matches": 0, "errors": 0, "total": 0}

        # ── Phase 2: Analyst ───────────────────────────────────────────────
        # The designation is the primary match criterion for analyst.
        # If no designation, use company or name as the verification signal.
        analyst_designation = (
            criteria.designation
            or (f"someone who works at {criteria.company}" if criteria.company else None)
            or (f"a person named {criteria.name}" if criteria.name else "any relevant professional")
        )

        print(f"[Phase 2] Analyst verifying profiles for: {analyst_designation!r}")
        summary = await run_analyst(analyst_designation, urls, browser_session)

        # ── Final Report ───────────────────────────────────────────────────
        from config import MATCHES_FILE
        print("\n" + "=" * 60)
        print("  FINAL REPORT")
        print("=" * 60)
        print(f"  Criteria:               {criteria.describe().replace(chr(10), ' | ')}")
        print(f"  Profiles scanned:       {summary['total']}")
        print(f"  Matches found:          {summary['matches']}")
        print(f"  Errors:                 {summary['errors']}")
        print(f"  Results file:           {MATCHES_FILE}")
        print("=" * 60)

        return summary

    finally:
        await browser_session.close()
        print("\n[Done] Browser session closed.")


def parse_args() -> SearchCriteria:
    parser = argparse.ArgumentParser(
        description="Agentic LinkedIn 2nd-degree connection finder",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--source", metavar="URL",
                        help="LinkedIn profile URL to find connections of")
    parser.add_argument("--company", metavar="NAME",
                        help="Company name (agent will find its LinkedIn ID)")
    parser.add_argument("--designation", metavar="TITLE",
                        help="Job title / designation to match")
    parser.add_argument("--name", metavar="NAME",
                        help="Person name to search for")

    args = parser.parse_args()

    if not any([args.source, args.company, args.designation, args.name]):
        parser.print_help()
        sys.exit(1)

    return SearchCriteria(
        company=args.company,
        designation=args.designation,
        name=args.name,
        source_url=args.source,
    )


if __name__ == "__main__":
    criteria = parse_args()
    asyncio.run(run_finder(criteria))
