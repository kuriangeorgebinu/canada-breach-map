"""Settings from environment variables. Defaults suit a local docker-compose run on Kurian's PC."""
import os
from pathlib import Path

from dotenv import load_dotenv

# Load the local .env next to docker-compose.yml when running without Docker. Real environment variables win.
# The file stays on the machine (.gitignore); nothing from it is ever printed or logged.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://cbm:cbm@localhost:5432/cbm")
POLL_HOUR = int(os.environ.get("POLL_HOUR", "6"))                 # daily poll time, America/Toronto
POLL_TZ = os.environ.get("POLL_TZ", "America/Toronto")
POLL_ON_STARTUP = os.environ.get("POLL_ON_STARTUP", "true").lower() == "true"
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")                   # required for /admin/* and /review/*; empty = disabled
# Feeds ask clients to identify themselves. Set CBM_CONTACT to the contact to send (not hard-coded here).
USER_AGENT = "CanadaBreachMap/0.2 (public awareness map, non-commercial" + (
    f"; {os.environ['CBM_CONTACT']}" if os.environ.get("CBM_CONTACT") else "") + ")"
HTTP_TIMEOUT = float(os.environ.get("HTTP_TIMEOUT", "30"))
# Local frontend dev servers (Vite default port 5173). Override with CORS_ORIGINS in .env.
CORS_ORIGINS = [o.strip() for o in (os.environ.get("CORS_ORIGINS")
                                    or "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]

# HIBP has no country field. Only breaches on this hand-picked list are ingested (Nova, Dec 22). A .ca domain or
# "Canada" in the title only puts a breach in the review queue (hibp_candidates) as a hint.
KNOWN_CANADIAN_HIBP = {s.strip() for s in os.environ.get(
    "KNOWN_CANADIAN_HIBP",
    "CanadianTire,Bell2017,CanadaGoose,CanadaLife,Bell,FairVoteCanada,GolfCanada,SchoolDistrict42,ShopperPlus").split(",") if s.strip()}

# Ransomware.live "API PRO" key (free). When set, the PRO API is used with header X-API-KEY. Put it only in the
# local .env on Kurian's PC - never in code, Drive or GitHub.
RANSOMWARE_LIVE_API_KEY = os.environ.get("RANSOMWARE_LIVE_API_KEY", "")

WHO_LOST_MY_DATA_URL = os.environ.get("WHO_LOST_MY_DATA_URL", "https://www.wholostmydata.com/ca/news/")
# Incident Watch Canada: registered as a source but NOT polled - its robots.txt closes /assets/data/ and its feeds.
INCIDENT_WATCH_CANADA_URL = "https://incidents.hack-canada.ca/"

# Never poll a feed more often than this (Ransomware.live caches 30 minutes; its terms forbid faster polling).
MIN_POLL_SECONDS = int(os.environ.get("MIN_POLL_SECONDS", "1800"))
DEDUPE_WINDOW_DAYS = int(os.environ.get("DEDUPE_WINDOW_DAYS", "60"))
