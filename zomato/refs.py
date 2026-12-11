"""Reference resolvers, link builders and the choice tables for /zomato/*.

ONE param per input: `restaurant` accepts a restaurant id OR any
zomato.com restaurant link; `city` a Zomato city slug OR a zomato.com list
link; `collection` a zomato.com collection link (or its path). Resolvers
raise ValueError with a user-facing message (RefField turns it into a 400).

Identifier shapes (www.zomato.com, 2026-12-10):
  * restaurant  a number (22036163; 2 to 8 digits seen). Its page is
                /<city>/<slug> (/mumbai/one8-commune-lower-parel-lower-parel)
                with the tabs /info /order /reviews /photos /menu /book
                behind it; a few old restaurants keep a one-segment vanity
                path (/SmokeHouseDeli-Pali). The share link
                zoma.to/r/<id> carries the id. The site answers a
                restaurant by id (fetch.fetch_restaurant_info), and names
                the id of a page (page_info.resId), so either form reaches
                the other.
  * city        the first segment of every city link, Zomato's own word:
                "mumbai", "ncr" (Delhi NCR), "bangalore". "bengaluru" and
                "delhi" are unknown to the site; the two are mapped here.
                A locality page is /<city>/<locality>-restaurants.
  * collection  /<city>/<slug> (/mumbai/insta-worthy). The list of a
                city's collections gives each one's link.
  * language    a link may open with a language segment (/hi/mumbai/...):
                it is cut off, every answer is asked for in English.
"""
import json
import re
from urllib.parse import unquote, urlparse

from zomato.cuisines import CUISINES

SITE = "https://www.zomato.com"
HOSTS = ("zomato.com",)
SHARE_HOSTS = ("zoma.to",)

RESTAURANT_ID_RE = re.compile(r"^[0-9]{1,10}$")
# letters of any alphabet: the site writes a slug as the name is spelt (/mumbai/bağlami-bandra-kurla-complex)
_SLUG_RE = re.compile(r"^[^\W_][\w.%-]{0,159}$")
_CITY_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")

# a language segment a link may open with (the site's own list, footer of every page, 2026-12-10)
LANGUAGE_SEGMENTS = frozenset(("tr", "hi", "pt", "id", "es", "cs", "sk", "pl", "it", "vi", "hi-en", "bn", "gu", "kn",
                               "ml", "mr", "or", "pa", "ta", "te", "pt-br", "en"))
RESTAURANT_TABS = frozenset(("info", "order", "reviews", "photos", "menu", "book"))
# second segments of a city link that are lists, not restaurants or collections
_LIST_SEGMENTS = frozenset(("delivery", "restaurants", "dine-out", "drinks-and-nightlife", "collections",
                            "order-food-online", "nightlife"))
# first segments that are pages of the site itself, never a city or a restaurant
_SITE_SEGMENTS = frozenset(("users", "webroutes", "india", "uae", "delivery-cities", "who-we-are", "careers",
                            "contact", "privacy", "conditions", "security", "business", "partner-with-us",
                            "php", "restaurant", "r", "blog", "gold", "investor-relations", "report-fraud"))

# names people type for a city whose Zomato slug is another word (both slugs answered on 2026-12-10);
# Abu Dhabi's slug is one word (the UAE country page, fixtures/country_uae.json)
CITY_ALIASES = {"bengaluru": "bangalore", "delhi": "ncr", "new-delhi": "ncr", "delhi-ncr": "ncr",
                "abu-dhabi": "abudhabi"}

_RESTAURANT_HELP = ("Must be a Zomato restaurant id (22036163) or a zomato.com restaurant link "
                    "(https://www.zomato.com/mumbai/one8-commune-lower-parel-lower-parel).")
_CITY_HELP = ("Must be a Zomato city slug (mumbai, ncr, bangalore: cities/list has every one) or a zomato.com "
              "list link (https://www.zomato.com/mumbai/bandra-west-restaurants).")
_COLLECTION_HELP = ("Must be a zomato.com collection link (https://www.zomato.com/mumbai/insta-worthy) or its "
                    "path (mumbai/insta-worthy); collections/list has every collection of a city.")

# ---- choice tables (public value -> what the site sends) ------------------------------

# restaurants/search `type`: the site's three lists. context = the body's `context`; page = the
# list page of a city (its location block opens the search); filters = what the list page applies.
SEARCH_TYPES = {
    "delivery": {"context": "delivery", "page": "delivery",
                 "filters": (("category_sheet", "delivery_home", {"category_context": "delivery_home"}),)},
    "dine_out": {"context": "dineout", "page": "restaurants",
                 "filters": (("category_sheet", "go_out_home", {"category_context": "go_out_home"}),
                             ("context", "dineout_home", {"context": "dineout_home"}))},
    "nightlife": {"context": "nightlife", "page": "drinks-and-nightlife",
                  "filters": (("category_sheet", "go_out_home", {"category_context": "go_out_home"}),
                              ("context", "nightlife_home", {"context": "nightlife_home"}))},
}
DEFAULT_SEARCH_TYPE = "dine_out"
DELIVERY = "delivery"

# restaurants/search `sort` (the "Sort by" filter). The delivery list has no distance order.
SORTS = {"popularity": "popularity_desc", "rating": "rating_desc", "cost_low": "cost_asc",
         "cost_high": "cost_desc", "distance": "distance_asc"}
DELIVERY_SORTS = ("popularity", "rating", "cost_low", "cost_high")

# restaurants/search `min_rating`: the site filters by a range up to 5 (a single value is ignored)
MIN_RATINGS = ("3.5", "4.0", "4.5")

# restaurants/search `features`: the dine-out and nightlife filters, as (filterType, filterValue, postKey)
FEATURES = {
    "pure_veg": ("attribute_id", "67", {"attribute_id": [67]}),
    "open_now": ("attribute_id", "307", {"attribute_id": [307]}),
    "serves_alcohol": ("valid_filters", "bar", {"valid_filters": ["bar"]}),
    "table_booking": ("table_booking", "true", {"table_booking": True}),
    "offers": ("dining_payment_enabled_flag", "true", {"dining_payment_enabled_flag": True}),
    "fine_dining": ("establishment_id", "18", {"establishment_id": [18]}),
    "cafes": ("category_id", "6", {"category_id": [6]}),
    "pubs_and_bars": ("category_id", "11", {"category_id": [11]}),
    "outdoor_seating": ("attribute_id", "17", {"attribute_id": [17]}),
    "pet_friendly": ("attribute_id", "45", {"attribute_id": [45]}),
    "wifi": ("attribute_id", "56", {"attribute_id": [56]}),
    "buffet": ("attribute_id", "86", {"attribute_id": [86]}),
    "happy_hours": ("valid_filters", "happyhour", {"valid_filters": ["happyhour"]}),
    "sunday_brunch": ("valid_filters", "sunday-brunch", {"valid_filters": ["sunday-brunch"]}),
    "wheelchair_accessible": ("attribute_id", "55", {"attribute_id": [55]}),
    "credit_card": ("attribute_id", "8", {"attribute_id": [8]}),
    "luxury_dining": ("attribute_id", "44", {"attribute_id": [44]}),
    "desserts_and_bakes": ("attribute_id", "90", {"attribute_id": [90]}),
}
# the delivery list offers one of them, under another token
DELIVERY_FEATURES = {"pure_veg": ("meta_filter", "100354", {"meta_filter": 100354})}
# the hidden mark the dine-out "Offers" filter carries
FEATURE_EXTRAS = {"offers": {"additionalParam": "WALK_IN"}}

# restaurants/reviews
REVIEW_SORTS = {"newest": "dd", "oldest": "da", "highest": "rd", "lowest": "ra"}
REVIEW_TYPES = {"dining": "reviews-dining", "delivery": "reviews-delivery"}
# restaurants/photos `category` (the tabs of the photos page)
PHOTO_CATEGORIES = ("all", "food", "ambience")
# cities/list `country`: the country page of each
COUNTRIES = {"india": "/india", "uae": "/uae"}

# keyed the way resolve_cuisine reads a name: the site writes three with a space after them ("Teppanyaki ")
_CUISINES_BY_NAME = {" ".join(name.split()).casefold(): (" ".join(name.split()), cuisine_id)
                     for name, cuisine_id in CUISINES.items()}


# ---- links ----------------------------------------------------------------------------

def site_link(path):
    """A site path ("/mumbai/x", "mumbai/x") or an absolute link -> the
    absolute https link, tracking params dropped. None for nothing."""
    if not path or not isinstance(path, str):
        return None
    path = path.strip()
    if not path:
        return None
    if path.startswith("//"):
        path = "https:" + path
    if path.startswith("http://"):
        path = "https://" + path[len("http://"):]
    if not path.startswith("https://"):
        path = SITE + "/" + path.lstrip("/")
    head, _, query = path.partition("?")
    kept = "&".join(p for p in query.split("&") if p and not p.startswith(("zrp_", "contextual_menu_params=", "utm_")))
    return head + ("?" + kept if kept else "")


def restaurant_link(path):
    """The restaurant's page for a site path or link, its tab cut off."""
    link = site_link(path)
    if not link:
        return None
    head = link.split("?", 1)[0].rstrip("/")
    last = head.rsplit("/", 1)[-1]
    if last in RESTAURANT_TABS:
        head = head[: -len(last) - 1]
    return head


def link_path(link):
    """The path of a zomato.com link ("/mumbai/x"), '' for nothing."""
    if not link:
        return ""
    return urlparse(link).path.rstrip("/")


def city_of(path):
    """The city segment of a site path: "/mumbai/x" -> "mumbai"; None for
    a one-segment path."""
    parts = [p for p in (path or "").split("/") if p]
    return parts[0] if len(parts) >= 2 else None


# ---- resolvers ------------------------------------------------------------------------

def _host_is(host, names):
    host = (host or "").lower()
    return any(host == name or host.endswith("." + name) for name in names)


def _segments(value, help_text):
    """The path segments of a zomato.com link or of a bare site path, the
    language segment cut off. None when the value is neither; another
    site's link raises ValueError."""
    text = value.strip()
    if text.startswith(("http://", "https://", "//")) or re.match(r"^(www\.)?(zomato\.com|zoma\.to)/", text, re.I):
        url = text if text.startswith(("http", "//")) else "https://" + text
        if url.startswith("//"):
            url = "https:" + url
        parsed = urlparse(url)
        if not _host_is(parsed.hostname, HOSTS + SHARE_HOSTS):
            raise ValueError(help_text)
        path = parsed.path
        if _host_is(parsed.hostname, SHARE_HOSTS):
            return ["zoma.to"] + [unquote(p) for p in path.split("/") if p]
    elif text.startswith("/") or "/" in text:
        path = text.split("?", 1)[0].split("#", 1)[0]
    else:
        return None
    parts = [unquote(p) for p in path.split("/") if p]
    if parts and parts[0].lower() in LANGUAGE_SEGMENTS and len(parts) > 1:
        parts = parts[1:]
    return parts


def resolve_restaurant(value):
    """An id ("22036163") -> "22036163"; a restaurant link -> its site path
    ("/mumbai/one8-commune-lower-parel-lower-parel"), the tab cut off; a
    share link (zoma.to/r/22036163) -> the id."""
    text = (value or "").strip()
    if RESTAURANT_ID_RE.match(text):
        if int(text) == 0:
            raise ValueError(_RESTAURANT_HELP)
        return str(int(text))
    parts = _segments(text, _RESTAURANT_HELP)
    if not parts:
        raise ValueError(_RESTAURANT_HELP)
    if parts[0] == "zoma.to":
        if len(parts) == 3 and parts[1] == "r" and RESTAURANT_ID_RE.match(parts[2]) and int(parts[2]):
            return str(int(parts[2]))
        raise ValueError(_RESTAURANT_HELP)
    if parts[-1].lower() in RESTAURANT_TABS:
        parts = parts[:-1]
    if not 1 <= len(parts) <= 2 or not all(_SLUG_RE.match(p) for p in parts):
        raise ValueError(_RESTAURANT_HELP)
    if parts[0].lower() in _SITE_SEGMENTS or (len(parts) == 2 and parts[1].lower() in _LIST_SEGMENTS):
        raise ValueError(_RESTAURANT_HELP)
    return "/" + "/".join(parts)


def is_restaurant_id(ref):
    return bool(ref) and not ref.startswith("/")


def _city_slug(text):
    slug = re.sub(r"[\s_]+", "-", text.strip().lower())
    slug = CITY_ALIASES.get(slug, slug)
    if not _CITY_RE.match(slug) or slug in _SITE_SEGMENTS:
        raise ValueError(_CITY_HELP)
    return slug


def resolve_city(value):
    """A city slug or name ("mumbai", "Bengaluru") -> the slug ("mumbai",
    "bangalore"); a list link (a city, a locality, a cuisine page of it) ->
    its site path ("/mumbai/bandra-west-restaurants"). A bare city link is
    the slug."""
    text = (value or "").strip()
    parts = _segments(text, _CITY_HELP)
    if parts is None:
        return _city_slug(text)
    if not parts or parts[0] == "zoma.to" or len(parts) > 3:
        raise ValueError(_CITY_HELP)
    city = _city_slug(parts[0])
    if len(parts) == 1 or (len(parts) == 2 and parts[1].lower() in ("restaurants", "delivery", "dine-out",
                                                                     "drinks-and-nightlife", "collections")):
        return city
    if not all(_SLUG_RE.match(p) for p in parts[1:]) or parts[-1].lower() in RESTAURANT_TABS:
        raise ValueError(_CITY_HELP)
    return "/" + "/".join([city] + parts[1:])


def is_city_slug(ref):
    return bool(ref) and not ref.startswith("/")


def city_slug_of(ref):
    """The city of a resolved `city` value: the slug itself, or the first
    segment of a list path."""
    return ref if is_city_slug(ref) else ref.split("/")[1]


def list_path(city, search_type):
    """The list page of a city for a search type: ("mumbai", "delivery") ->
    "/mumbai/delivery"."""
    return f"/{city}/{SEARCH_TYPES[search_type]['page']}"


def resolve_collection(value):
    """A collection link or its path -> the site path ("/mumbai/insta-worthy")."""
    text = (value or "").strip()
    parts = _segments(text, _COLLECTION_HELP)
    if not parts or parts[0] == "zoma.to" or len(parts) != 2:
        raise ValueError(_COLLECTION_HELP)
    city, slug = parts[0].lower(), parts[1]
    if (not _CITY_RE.match(city) or city in _SITE_SEGMENTS or not _SLUG_RE.match(slug)
            or slug.lower() in _LIST_SEGMENTS or slug.lower() in RESTAURANT_TABS):
        raise ValueError(_COLLECTION_HELP)
    return f"/{city}/{slug}"


def resolve_cuisine(value):
    """A cuisine name of the site's filter, any case ("north indian") ->
    its own spelling ("North Indian"). An unknown name raises ValueError."""
    text = re.sub(r"\s+", " ", (value or "").strip())
    found = _CUISINES_BY_NAME.get(text.casefold())
    if not found:
        raise ValueError(f"'{text}' is not a cuisine of Zomato's filter. Use the name as the site writes it "
                         "(North Indian, Chinese, Biryani, Pizza, Cafe, Desserts...).")
    return found[0]


def cuisine_id(name):
    return _CUISINES_BY_NAME[name.casefold()][1]


# ---- the search filters ---------------------------------------------------------------

def applied_filter(filter_type, filter_value, post_key, **extra):
    """One entry of the search body's `appliedFilter`, as the list page
    writes it (postKey is JSON text, without spaces)."""
    return {"filterType": filter_type, "filterValue": filter_value, "isApplied": True,
            "postKey": json.dumps(post_key, separators=(",", ":")), **extra}


def base_filters(search_type):
    """The hidden filters a list page of this type applies by itself."""
    return [applied_filter(kind, value, key, isHidden=True) for kind, value, key in SEARCH_TYPES[search_type]["filters"]]


def number_text(value):
    """4.0 -> "4.0", 4.5 -> "4.5", 500.0 -> "500" (how the site writes a bound)."""
    return str(int(value)) if float(value) == int(value) else str(value)
