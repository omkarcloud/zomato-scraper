"""Zomato transport: plain curl_cffi with chrome TLS on the JSON calls
www.zomato.com's own pages make. No browser and no login. One session per
request thread on the exit config.ZOMATO_EXIT names (the server's own IP
in production); a retryable failure drops the session, so the retry rides
a fresh connection.

Every surface is under https://www.zomato.com/webroutes (each answered
200 from the server's own IP on 2026-12-10):

  getPage?page_url=<path>&location=&isMobile=0
        any page of the site as JSON, the call the site's own client-side
        navigation makes: a restaurant's tabs (/info /reviews /menu
        /photos /order), a list page (/mumbai/delivery,
        /mumbai/bandra-west-restaurants), a city's collections, one
        collection, a country page (/india), /delivery-cities. The path
        may carry the page's own query (/reviews?page=6&sort=dd). A page
        that does not exist answers HTTP 200 with page_info.name "404"; a
        page that moved answers 301 with the new path.
  restaurant/info?res_id=<id>
        the overview of a restaurant by id (the same sections as getPage
        <path>/info). Unknown id: 200 {"message": "error"}.
  reviews/loadMore?sort&filter&res_id&page
        a page of reviews of one kind (filter reviews-delivery /
        reviews-dining), five rows. Signed-out visitors get pages 1 to 5;
        page 6 answers 401 {"message": "Please login"}.
  location/get?lat&lon
        the place at a point as the search wants it (the "location block":
        entity, city, cell, delivery zone). A point Zomato does not serve
        answers a block with entityId 0.
  location/search?q&lat&lon
        the suggestions of the location box.
  search/autoSuggest?<location>&q&context
        the suggestions of the search box around a place.
  auth/csrf
        hands out a token together with the PHPSESSID and csrf cookies.
  POST search/home
        one page (12 rows) of a list: body = the location block + context
        + filters. It is the one call that needs the token: header
        x-zomato-csrft plus the two cookies of the same auth/csrf answer.
        Without them: 401 "Unauthorized request! Please refresh the page."

The token is not tied to an address or a session (one earned on a laptop
answered from the pod, and was still alive after 2 hours), so one pair
serves every thread: it lives in an identity_pool.Pool and is earned again
when the site refuses it or config.ZOMATO_TOKEN_MAX_AGE passes.

The text of an answer follows the Accept-Language (an Italian exit got
"Aperto ora"); the site's own language cookie `zl=en` pins it to English,
so every request sends that cookie and nothing else the site set before.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  ZomatoUpstreamError   transport failure / 5xx / unexpected body      retryable
  ZomatoBlocked         403 / 429 / a challenge page where JSON was due  retryable
  ZomatoBadRequest      the site rejected the call (400)                 never retried
  ZomatoLoginRequired   a page the site keeps for signed-in visitors     never retried (a BadRequest)
  ZomatoNotFound        unknown restaurant / page / city                 never retried
"""
import json
import threading
import time

import config
import egress
import identity_pool
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import retry, sessions
from zomato.refs import SITE

IMPERSONATE = "chrome"
TIMEOUT = 30
TOKEN_TIMEOUT = 20
MAX_REDIRECTS = 2           # a moved page: /mumbai/dine-out -> /mumbai/restaurants (one hop seen)

WEBROUTES = SITE + "/webroutes"
LANGUAGE_COOKIE = "zl=en"   # the site's own language cookie: English whatever the exit's Accept-Language says
# The site's own city cookie, set to Mumbai (3). /delivery-cities lists the cities of the country the visitor
# is in: from a US address (the server's own) its list is empty, with this cookie it is India's 1,146 (2026-12-11)
INDIA_CITY_COOKIE = "fbcity=3"

SEARCH_PAGE_SIZE = 12       # search/home: fixed by the site
REVIEWS_PAGE_SIZE = 5       # the reviews page and reviews/loadMore: fixed by the site
PHOTOS_PAGE_SIZE = 30       # the photos page: fixed by the site
SIGNED_OUT_REVIEW_PAGES = 5     # reviews/loadMore answers 401 "Please login" from page 6 on (2026-12-10)

# The headers the site's own script sends with a data call (samples/calls/p3-03-www_webroutes_ads.request.json,
# 2026-12-10). user-agent, the sec-ch-ua hints, accept-language and accept-encoding are the session's own.
GET_HEADERS = {
    "accept": "*/*",
    "content-type": "application/json",
    "priority": "u=1, i",
    "referer": SITE + "/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
}
# ... and with the search call (samples/calls/p1-03-www_search_home.request.json); x-zomato-csrft is added per call
POST_HEADERS = {
    "accept": "*/*",
    "content-type": "application/json",
    "origin": SITE,
    "priority": "u=1, i",
    "referer": SITE + "/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
}
# the keys of a location block the search body leaves out (the page's own body has neither)
_NOT_IN_BODY = ("locationPrompt", "addressBlocker")


class ZomatoUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class ZomatoBlocked(ZomatoUpstreamError, Blocked):
    """403 / 429, or a page where JSON was expected — retryable."""


class ZomatoBadRequest(BadRequest):
    """The site rejected the call (HTTP 400) — never retried."""


class ZomatoLoginRequired(ZomatoBadRequest):
    """The site keeps this page for signed-in visitors — never retried."""


class ZomatoNotFound(NotFound):
    """No such restaurant, page or city — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread (a curl handle must not be shared
# across threads). It carries nothing between calls: the cookies the site
# sets are cleared before every request.
_local = threading.local()


def _session():
    return sessions.thread_session(_local, lambda: egress.exit_session(config.ZOMATO_EXIT, impersonate=IMPERSONATE))


def _drop_session():
    """Close the thread's session so the retry rides a fresh connection / exit."""
    sessions.drop(_local)


def _retrying(fn):
    """fn() under the shared retry policy: only ZomatoUpstreamError (Blocked
    included) is retried; NotFound and BadRequest surface at once."""
    return retry.run(fn, config, ZomatoUpstreamError, lambda e: _drop_session())


def _clean(sess):
    """Forget the cookies the site set on this session: each call sends its own."""
    try:
        sess.cookies.clear()
    except Exception:
        pass


# ---- the token pool ------------------------------------------------------------------

class Token(identity_pool.Identity):
    """One csrf token (`value`) with the PHPSESSID it was handed out with."""

    def __init__(self, token, session_id, exit=None):
        super().__init__(token, exit=exit)
        self.session_id = session_id

    @property
    def cookie(self):
        return f"{LANGUAGE_COOKIE}; PHPSESSID={self.session_id}; csrf={self.value}"


def _mint(key, hint):
    """The pool's mint function: one GET of auth/csrf on a session of its
    own -> Token. A refusal or an answer without the pair raises."""
    started = time.monotonic()
    sess = egress.exit_session(config.ZOMATO_EXIT, impersonate=IMPERSONATE)
    try:
        try:
            resp = sess.get(WEBROUTES + "/auth/csrf", headers={**GET_HEADERS, "cookie": LANGUAGE_COOKIE},
                            timeout=TOKEN_TIMEOUT)
        except Exception as e:
            raise ZomatoUpstreamError(f"token call failed: {type(e).__name__}: {e}")
        if resp.status_code in (401, 403, 429):
            raise ZomatoBlocked(f"HTTP {resp.status_code} on the token call")
        if resp.status_code != 200:
            raise ZomatoUpstreamError(f"HTTP {resp.status_code} on the token call")
        try:
            token = resp.json().get("csrf")
        except Exception:
            raise ZomatoBlocked(f"non-JSON answer on the token call: {(resp.text or '')[:120]!r}")
        session_id = resp.cookies.get("PHPSESSID") or sess.cookies.get("PHPSESSID")
        if not token or not session_id:
            raise ZomatoBlocked("the token call came without a token or its session cookie")
        print(f"zomato: search token earned in {time.monotonic() - started:.1f}s")
        return Token(str(token), str(session_id))
    finally:
        sessions.close_quietly(sess)


_tokens = identity_pool.Pool("zomato", _mint, max_age=lambda: config.ZOMATO_TOKEN_MAX_AGE,
                             mint_wait=TOKEN_TIMEOUT * 2)


def _token():
    return _tokens.get()


def _refused(token):
    """The site answered "Unauthorized request" for this pair: one new pair for every thread."""
    _tokens.retire(token)


# ---- one request ---------------------------------------------------------------------

def _message(resp):
    """The site's {"message": ...} of a refusal, '' when there is none."""
    try:
        return str(resp.json().get("message") or "")[:200]
    except Exception:
        return ""


def _json(resp, label):
    try:
        payload = resp.json()
    except Exception:
        raise ZomatoBlocked(f"non-JSON answer for {label}: {(resp.text or '')[:120]!r}")
    if not isinstance(payload, (dict, list)):
        raise ZomatoUpstreamError(f"unexpected payload for {label}: {(resp.text or '')[:120]!r}")
    return payload


def _classify(resp, label):
    """A 200 passes. 400 -> BadRequest; 403 / 429 -> Blocked; 404 ->
    NotFound; anything else -> upstream error. 401 is read by the caller:
    it means "log in" on one call and "new token" on another."""
    status = resp.status_code
    if status == 200:
        return
    if status == 400:
        raise ZomatoBadRequest(_message(resp) or f"the site rejected {label}")
    if status == 404:
        raise ZomatoNotFound(f"{label} not found")
    if status in (403, 429):
        raise ZomatoBlocked(f"HTTP {status} for {label}")
    raise ZomatoUpstreamError(f"HTTP {status} for {label}")


def _send(method, url, label, params=None, headers=None, body=None, timeout=TIMEOUT):
    """One request on the thread's session, the transport failure mapped."""
    sess = _session()
    _clean(sess)
    try:
        if method == "POST":
            return sess.post(url, params=params, headers=headers, data=body, timeout=timeout, allow_redirects=False)
        return sess.get(url, params=params, headers=headers, timeout=timeout, allow_redirects=False)
    except Exception as e:
        raise ZomatoUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")


def _get(path, params, label, referer=None):
    """GET /webroutes<path> -> the decoded JSON."""
    headers = {**GET_HEADERS, "cookie": LANGUAGE_COOKIE}
    if referer:
        headers["referer"] = referer

    def once():
        resp = _send("GET", WEBROUTES + path, label, params=params, headers=headers)
        if resp.status_code == 401:
            raise ZomatoLoginRequired(_message(resp) or f"the site asks for a login on {label}")
        _classify(resp, label)
        return _json(resp, label)
    return _retrying(once)


# ---- pages ---------------------------------------------------------------------------

def fetch_page(path, query=None, cookie=None):
    """Any page of the site as JSON: `path` is the page's own site path
    ("/mumbai/delivery"), `query` its own query ("page=2&sort=dd"), `cookie`
    one more cookie of the site's own for a page that answers by the
    visitor's city (INDIA_CITY_COOKIE). A page that moved is followed; a
    page the site does not have -> NotFound."""
    label = f"page {path}"

    def once():
        page_url = path + ("?" + query if query else "")
        for _ in range(MAX_REDIRECTS + 1):
            resp = _send("GET", WEBROUTES + "/getPage", label,
                         params={"page_url": page_url, "location": "", "isMobile": "0"},
                         headers={**GET_HEADERS, "cookie": LANGUAGE_COOKIE + ("; " + cookie if cookie else "")})
            if resp.status_code in (301, 302, 303, 307, 308):
                moved = (resp.headers.get("location") or "").strip()
                if moved.startswith(SITE):
                    moved = moved[len(SITE):]
                if not moved.startswith("/") or moved.startswith("//"):
                    raise ZomatoNotFound(f"{label} not found")
                page_url = moved
                continue
            if resp.status_code == 401:
                raise ZomatoUpstreamError(f"HTTP 401 for {label}")
            _classify(resp, label)
            payload = _json(resp, label)
            info = payload.get("page_info") if isinstance(payload, dict) else None
            if not isinstance(info, dict):
                raise ZomatoUpstreamError(f"{label} answered no page_info: {str(payload)[:120]!r}")
            if str(info.get("name")) == "404":
                raise ZomatoNotFound(f"{label} not found")
            return payload
        raise ZomatoUpstreamError(f"{label} kept redirecting")
    return _retrying(once)


def fetch_restaurant_info(restaurant_id):
    """The overview of a restaurant by id. Unknown id -> NotFound."""
    label = f"restaurant {restaurant_id}"
    payload = _get("/restaurant/info", {"res_id": str(restaurant_id)}, label)
    if not isinstance(payload, dict) or not isinstance(payload.get("page_data"), dict):
        if isinstance(payload, dict) and payload.get("message") == "error":
            raise ZomatoNotFound(f"{label} not found")
        raise ZomatoUpstreamError(f"{label} answered no page_data: {str(payload)[:120]!r}")
    return payload


def fetch_reviews_page(restaurant_id, review_filter, sort, page):
    """One page of a restaurant's reviews of one kind (reviews/loadMore).
    Past the pages a signed-out visitor gets -> ZomatoLoginRequired."""
    label = f"reviews of restaurant {restaurant_id}"
    payload = _get("/reviews/loadMore", {"sort": sort, "filter": review_filter, "res_id": str(restaurant_id),
                                         "page": str(page)}, label)
    if not isinstance(payload, dict) or not isinstance(payload.get("page_data"), dict):
        raise ZomatoUpstreamError(f"{label} answered no page_data: {str(payload)[:120]!r}")
    return payload


# ---- places --------------------------------------------------------------------------

def fetch_location(latitude, longitude):
    """The location block of a point (location/get). A point Zomato does
    not serve answers a block whose entityId is 0."""
    label = f"location {latitude},{longitude}"
    payload = _get("/location/get", {"lat": str(latitude), "lon": str(longitude)}, label)
    block = payload.get("locationDetails") if isinstance(payload, dict) else None
    if not isinstance(block, dict):
        raise ZomatoUpstreamError(f"{label} answered no locationDetails: {str(payload)[:120]!r}")
    return block


def fetch_location_suggestions(query, latitude=None, longitude=None):
    """The suggestions of the location box; an answer without the list (a
    word nothing matches answers {}) is an empty list."""
    params = {"q": query}
    if latitude is not None and longitude is not None:
        params.update({"lat": str(latitude), "lon": str(longitude)})
    payload = _get("/location/search", params, f"locations {query!r}")
    rows = payload.get("locationSuggestions") if isinstance(payload, dict) else None
    return rows if isinstance(rows, list) else []


def location_params(location):
    """A location block as query params, the way the page's own script sends
    it: every key but the two the search body leaves out too, a boolean as
    true / false and an empty list as an empty value."""
    params = {}
    for key, value in (location or {}).items():
        if key in _NOT_IN_BODY:
            continue
        if isinstance(value, bool):
            value = "true" if value else "false"
        elif isinstance(value, (list, dict)):
            value = json.dumps(value, separators=(",", ":")) if value else ""
        params[key] = "" if value is None else value
    return params


def fetch_suggestions(location, query, context):
    """The suggestions of the search box around a place (search/autoSuggest).
    The whole location block goes out, as the page sends it: with only the
    city and its point the site leaves out the dish and feature rows (a
    "Biryani - Delivery" dish row came back only with the whole block,
    2026-12-11)."""
    params = {**location_params(location), "q": query, "context": context, "searchMetadata": "{}"}
    payload = _get("/search/autoSuggest", params, f"suggestions {query!r}")
    rows = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ZomatoUpstreamError(f"suggestions {query!r} answered no results: {str(payload)[:120]!r}")
    return rows


# ---- the search ----------------------------------------------------------------------

def search_body(location, context, applied, metadata):
    """The body of search/home, as the list page builds it: context, the
    filters as JSON text, then the location block."""
    filters = {"searchMetadata": metadata or {}, "dineoutAdsMetaData": {}, "appliedFilter": applied,
               "urlParamsForAds": {}}
    body = {"context": context, "filters": json.dumps(filters, separators=(",", ":"))}
    body.update({k: v for k, v in location.items() if k not in _NOT_IN_BODY})
    return json.dumps(body, separators=(",", ":"))


def fetch_search(location, context, applied, metadata=None, referer=None):
    """One page of a list (search/home) -> the raw answer. `metadata` is
    the searchMetaData that opens the page: nothing for the first one, the
    previous answer's (or an offset) for the next."""
    label = f"{context} search"
    body = search_body(location, context, applied, metadata)

    def once():
        token = _token()
        headers = {**POST_HEADERS, "x-zomato-csrft": token.value, "cookie": token.cookie}
        if referer:
            headers["referer"] = referer
        resp = _send("POST", WEBROUTES + "/search/home", label, headers=headers, body=body)
        if resp.status_code == 401:
            _refused(token)
            raise ZomatoUpstreamError(f"search token refused on {label} ({_message(resp)})")
        _classify(resp, label)
        payload = _json(resp, label)
        sections = payload.get("sections") if isinstance(payload, dict) else None
        if not isinstance(sections, dict) or "SECTION_SEARCH_META_INFO" not in sections:
            raise ZomatoUpstreamError(f"{label} answered no sections: {str(payload)[:120]!r}")
        return payload
    return _retrying(once)
