"""
GitHub profile adapter.

Fetches profile data from the public GitHub REST API.
Handles invalid users, rate limits, and network errors gracefully.
"""

import logging
import re

import requests

logger = logging.getLogger(__name__)

SOURCE_NAME = "github"
API_BASE = "https://api.github.com"
TIMEOUT_SECS = 10

USERNAME_RE = re.compile(r"github.com/([A-Za-z0-9-]+)/?$")


def _extract_username(url_or_username):
    """Extract a GitHub username from a URL or bare username."""
    url_or_username = url_or_username.strip()

    m = USERNAME_RE.search(url_or_username)
    if m:
        return m.group(1)

    # Allow a bare username.
    if re.fullmatch(r"[A-Za-z0-9-]+", url_or_username):
        return url_or_username

    return None


def extract(github_url):
    """Return one raw GitHub record, or [] on failure."""
    username = _extract_username(github_url)

    if not username:
        logger.warning(
            "Could not parse a GitHub username from %r; source contributes nothing",
            github_url,
        )
        return []

    # Fetch profile details.
    try:
        user_resp = requests.get(
            f"{API_BASE}/users/{username}",
            timeout=TIMEOUT_SECS,
        )
    except requests.RequestException as e:
        logger.warning("GitHub API request failed (%s); source contributes nothing", e)
        return []

    # Handle common API responses.
    if user_resp.status_code == 404:
        logger.warning("GitHub user %s not found; source contributes nothing", username)
        return []

    if user_resp.status_code == 403:
        logger.warning("GitHub API rate-limited; source contributes nothing")
        return []

    if user_resp.status_code != 200:
        logger.warning(
            "GitHub API returned %s; source contributes nothing",
            user_resp.status_code,
        )
        return []

    user = user_resp.json()

    # Collect languages from recent repositories.
    languages = set()
    try:
        repos_resp = requests.get(
            f"{API_BASE}/users/{username}/repos",
            params={"per_page": 30, "sort": "updated"},
            timeout=TIMEOUT_SECS,
        )

        if repos_resp.status_code == 200:
            for repo in repos_resp.json():
                lang = repo.get("language")
                if lang:
                    languages.add(lang)

    # Continue even if repo lookup fails.
    except requests.RequestException as e:
        logger.warning(
            "GitHub repos request failed (%s); continuing with profile fields only",
            e,
        )

    record = {
        "source": SOURCE_NAME,
        "full_name": user.get("name"),
        "headline": user.get("bio"),
        "location_raw": user.get("location"),
        "github_url": user.get("html_url"),
        "blog_url": user.get("blog") or None,
        "languages_raw": sorted(languages),
        "company_raw": (user.get("company") or "").lstrip("@").strip() or None,
    }

    return [record]