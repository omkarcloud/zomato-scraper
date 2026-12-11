"""Configuration for the Zomato Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT           port the API listens on (default 8000)
    ZOMATO_PROXY   optional proxy URL for every request, e.g. http://user:pass@host:port
                   (default: none). No proxy is needed: Zomato answers your own connection.
    CACHE          0 fetches anew on every call (default 1: an answer is kept in memory for
                   a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

ZOMATO_PROXY = os.environ.get("ZOMATO_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
RETRY_BACKOFF = 2
ZOMATO_COLD_WALK_PAGES = 5
ZOMATO_DELIVERY_MAX_PAGE = 100
ZOMATO_DINE_OUT_MAX_ROWS = 500
ZOMATO_EXIT = ZOMATO_PROXY      # the exit every session leaves through: your proxy, or direct
ZOMATO_TOKEN_MAX_AGE = 3600
