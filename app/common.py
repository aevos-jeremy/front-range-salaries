"""Shared helpers for the Streamlit pages."""
import getpass

import streamlit as st

from salaries.config import load_settings
from salaries.casfm import SEED_FILE, load_seed
from salaries.db import connect, init_db


# Years of experience each level usually means, shown next to the level to help readers.
# Entry/Mid/Senior follow infer_level's cutoffs; Lead is set by title, and its postings ask 10+.
# Kept here rather than in salaries/ because Streamlit Cloud reloads app/ files on a push
# but not the salaries package.
LEVEL_YEARS = {"Entry": "0 - 3 yrs", "Mid": "3 - 7 yrs", "Senior": "7+ yrs", "Lead": "10+ yrs"}


def level_label(level):
    """'Mid' -> 'Mid (3 - 7 yrs)'. Blank or unknown levels pass through."""
    if not isinstance(level, str) or level not in LEVEL_YEARS:
        return level
    return f"{level} ({LEVEL_YEARS[level]})"


def get_settings():
    return load_settings()


def _seed_version():
    try:
        return SEED_FILE.stat().st_mtime_ns, SEED_FILE.stat().st_size
    except FileNotFoundError:
        return None


@st.cache_resource(show_spinner="Loading postings...")
def _prepare_database(url, seed_version):
    """Create missing tables and load the CASFM postings. Runs once per app start and
    again whenever the seed file changes, since a push doesn't always restart the app."""
    conn = connect(url)
    try:
        init_db(conn)
        load_seed(conn)
    finally:
        conn.close()
    return True


def get_conn():
    """Open a connection to the shared database for this page run."""
    url = get_settings().database_url
    if not url:
        st.error("The database is not configured. Add DATABASE_URL to "
                 "`.streamlit/secrets.toml` (or the hosted app's Secrets).")
        st.stop()
    _prepare_database(url, _seed_version())
    return connect(url)


def signed_in_email():
    """The viewer's email on the hosted app, or None when running locally."""
    try:
        email = st.user.get("email")
    except Exception:
        email = None
    return email if email and email != "test@example.com" else None


def current_user():
    """Who is using the app, for the record of who submitted or approved what."""
    return signed_in_email() or f"{getpass.getuser()} (local)"


def is_admin():
    """Reviewers are signed-in viewers listed in ADMIN_EMAILS, or anyone who enters
    ADMIN_PASSWORD on the review page (useful locally, where nobody is signed in)."""
    settings = get_settings()
    email = signed_in_email()
    if email and email.lower() in settings.admin_emails:
        return True
    return bool(st.session_state.get("admin_unlocked"))
