"""The /zomato/* endpoint functions (route_glue's route_table calls them
with the schema's loaded kwargs).

Caching (cache.cached_call) sits here, on the upstream pieces as well as
on the answers, so endpoints that read the same thing pay one fetch:

  zomato.restaurant   a restaurant's record: restaurants/details answers
                      it, and reviews / menu / photos read the id and the
                      link from it when the caller gave the other form
  zomato.place        the location block of a city or locality list page
  zomato.point        the location block of a point (latitude, longitude)

How a list is paged (restaurants/search):
  dine_out, nightlife   the site takes an offset, so any page costs one
                        call. It serves rows 1 to 500 of a list and empty
                        pages after them, whatever total it prints.
  delivery              a cursor: page N opens with what page N-1
                        answered. Each page is cached with the cursor of
                        the next, so a walk in order costs one call a
                        page; a cold jump of more than
                        config.ZOMATO_COLD_WALK_PAGES pages answers 400.
"""
import math
import threading
import time
from collections import OrderedDict
from urllib.parse import quote

import config
from cache import cached_call
from scraper_utils import fanout
from zomato import cache_config as ttl
from zomato import parsers, refs
from zomato.fetch import (INDIA_CITY_COOKIE, PHOTOS_PAGE_SIZE, REVIEWS_PAGE_SIZE, SEARCH_PAGE_SIZE,
                          SIGNED_OUT_REVIEW_PAGES, ZomatoNotFound, ZomatoUpstreamError, fetch_location,
                          fetch_location_suggestions, fetch_page, fetch_restaurant_info, fetch_reviews_page,
                          fetch_search, fetch_suggestions)

COST_CEILING = 500000       # the upper bound sent when only min_cost is given (the site's own highest step: AED 500,000)
CURSOR_MEMO_CAP = 5000
_SORT_NAMES = {token: name for name, token in refs.SORTS.items()}


# ---- places (shared) -----------------------------------------------------------------

def _fetch_place(path):
    payload = fetch_page(path)
    block = parsers.location_block(payload)
    if not block or "SECTION_SEARCH_META_INFO" not in parsers.sections_of(payload):
        raise ZomatoNotFound(f"{refs.SITE}{path} is not a list page of a city")
    return block


def _fetch_point(latitude, longitude):
    return fetch_location(latitude, longitude)


def _location(data, search_type):
    """(the location block a search sends, the list page it belongs to)
    for the place of a request: its city / list link, or its point."""
    if data.get("latitude") is not None:
        point = {"latitude": round(data["latitude"], 5), "longitude": round(data["longitude"], 5)}
        block = cached_call("zomato.point", point, _fetch_point, ttl.PLACE_CACHE)
        if not parsers.parse_place(block):
            raise ZomatoNotFound(f"Zomato does not serve the point {point['latitude']}, {point['longitude']}")
        return block, None
    ref = data["city"]
    path = refs.list_path(ref, search_type) if refs.is_city_slug(ref) else ref
    try:
        block = cached_call("zomato.place", {"path": path}, _fetch_place, ttl.PLACE_CACHE)
    except ZomatoNotFound:
        if refs.is_city_slug(ref):
            raise ZomatoNotFound(f"city '{ref}' not found on Zomato (cities/list has every city's slug)")
        raise ZomatoNotFound(f"{refs.SITE}{ref} is not a list page of a Zomato city")
    return block, path


# ---- restaurants/search --------------------------------------------------------------

def _applied_filters(data):
    """The appliedFilter list of a search, from the validated params."""
    search_type = data["type"]
    delivery = search_type == refs.DELIVERY
    applied = refs.base_filters(search_type)
    sort = refs.SORTS[data.get("sort") or "popularity"]
    if sort != refs.SORTS["popularity"]:
        applied.append(refs.applied_filter("sort", sort, {"sort": sort}))
    rating = data.get("min_rating")
    if rating:
        bound = float(rating)
        bound = int(bound) if bound == int(bound) else bound
        applied.append(refs.applied_filter("rating", rating, {"rating": [bound, 5]}) if delivery
                       else refs.applied_filter("rating_range", f"{rating}-5.0", {"rating": [bound, 5]}))
    low, high = data.get("min_cost"), data.get("max_cost")
    if low is not None or high is not None:
        low = 0 if low is None else low
        high = COST_CEILING if high is None else high
        low, high = (int(v) if float(v) == int(v) else v for v in (low, high))
        applied.append(refs.applied_filter("cft", f"{refs.number_text(low)}-{refs.number_text(high)}", {"cft": [low, high]}))
    if data.get("cuisine"):
        cuisine_id = refs.cuisine_id(data["cuisine"])
        applied.append(refs.applied_filter("cuisine_id", str(cuisine_id), {"cuisine_id": [cuisine_id]}))
    if data.get("dish_id"):
        dish = str(data["dish_id"])
        applied.append(refs.applied_filter("universal_dish_id", dish, {"universal_dish_ids": [dish]}))
    table = refs.DELIVERY_FEATURES if delivery else refs.FEATURES
    for feature in data.get("features") or []:
        kind, value, key = table[feature]
        applied.append(refs.applied_filter(kind, value, key, **refs.FEATURE_EXTRAS.get(feature, {})))
    return applied


def _offset_metadata(offset, page):
    """The searchMetaData that opens a dine-out / nightlife list at a row."""
    postback = {"solr_offset": offset, "page": page - 1, "total_restaurants_shown": offset, "total_results_shown": offset}
    return {"postbackParams": parsers.dumps(postback), "hasMore": True, "getInactive": False}


def _search_page(location, context, applied, metadata, referer):
    """One search/home page, parsed. The site now and then answers a page
    with no row and a total of 0 although its list has rows (Shimla's first
    page answered 0 once on 2026-12-11, its next call 510): such an answer
    is asked once more before it is believed."""
    result = parsers.parse_search(fetch_search(location, context, applied, metadata, referer))
    if not result["restaurants"] and not result["total_count"]:
        result = parsers.parse_search(fetch_search(location, context, applied, metadata, referer))
    return result


def _search_ttl(data, result):
    """An answer without a restaurant is kept for minutes only: it may be one of the site's mistakes."""
    return ttl.SEARCH_CACHE if result.get("restaurants") or result.get("rows") else ttl.EMPTY_SEARCH_CACHE


def _offset_page(location, referer, search_type, applied, page):
    """One page of a list the site pages by offset."""
    offset = (page - 1) * SEARCH_PAGE_SIZE
    reach = int(config.ZOMATO_DINE_OUT_MAX_ROWS)
    context = refs.SEARCH_TYPES[search_type]["context"]
    if offset >= reach:
        # past what the site serves: the first page still names the total
        first = _search_page(location, context, applied, None, referer)
        return {"rows": [], "total": first["total_count"]}
    result = _search_page(location, context, applied, _offset_metadata(offset, page) if page > 1 else None, referer)
    return {"rows": result["restaurants"], "total": result["total_count"]}


# (frozen params of a delivery list, page) -> (the metadata that opens the page, or False = no such page; when kept)
_cursors = OrderedDict()
_cursors_lock = threading.Lock()


def _list_key(params):
    return tuple(sorted((key, str(value)) for key, value in params.items() if value is not None))


def _known_cursor(key, page):
    """(True, metadata or False) when this process knows what opens `page`, else (False, None)."""
    with _cursors_lock:
        if (key, page) in _cursors:
            cursor, kept_at = _cursors[(key, page)]
            if time.monotonic() - kept_at < ttl.CURSOR_CACHE.total_seconds():
                _cursors.move_to_end((key, page))
                return True, cursor
            del _cursors[(key, page)]       # too old to trust: the site may have dropped the search
    return False, None


def _remember_cursor(key, page, cursor):
    with _cursors_lock:
        _cursors[(key, page)] = (cursor or False, time.monotonic())
        _cursors.move_to_end((key, page))
        while len(_cursors) > CURSOR_MEMO_CAP:
            _cursors.popitem(last=False)


def _cursor_page(params, location, referer, applied, page, depth=0):
    """Page `page` of a delivery list -> {"rows", "total", "next": the
    metadata that opens the page after it, or None}. `params` identify the
    list (the cache key with the page)."""
    key = _list_key(params)

    def build(**_):
        if depth > int(config.ZOMATO_COLD_WALK_PAGES):
            raise ValueError("page: the delivery list is read page after page; ask for the pages in order "
                             f"(a jump of more than {config.ZOMATO_COLD_WALK_PAGES} pages ahead is not served).")
        cursor = None
        if page > 1:
            known, cursor = _known_cursor(key, page)
            if not known:
                before = _cursor_page(params, location, referer, applied, page - 1, depth + 1)
                cursor = before["next"] or False
            if cursor is False:
                return {"rows": [], "total": 0, "next": None}      # a page past the end is an empty page
        result = _search_page(location, refs.SEARCH_TYPES[refs.DELIVERY]["context"], applied, cursor, referer)
        following = result["metadata"] if result["restaurants"] and result["has_more"] else None
        return {"rows": result["restaurants"], "total": result["total_count"], "next": following}

    result = cached_call("zomato.delivery_page", {**params, "page": page}, build,
                         lambda data, answer: ttl.CURSOR_CACHE if answer.get("rows") else ttl.EMPTY_SEARCH_CACHE)
    _remember_cursor(key, page + 1, result.get("next"))
    return result


def _restaurants_search(**data):
    search_type, page = data["type"], data["page"]
    location, path = _location(data, search_type)
    referer = refs.SITE + quote(path) if path else None      # a slug may carry letters past ASCII: sent as a browser writes them
    applied = _applied_filters(data)
    if search_type == refs.DELIVERY:
        if page > int(config.ZOMATO_DELIVERY_MAX_PAGE):
            result = {"rows": [], "total": 0, "next": None}
        else:
            params = {k: v for k, v in data.items() if k != "page"}
            params["features"] = ",".join(data.get("features") or []) or None
            result = _cursor_page(params, location, referer, applied, page)
        pagination = {"page": page, "items_per_page": SEARCH_PAGE_SIZE, "total_pages": None,
                      "total_count": result["total"] or None,
                      "has_next": bool(result.get("next")) and page < int(config.ZOMATO_DELIVERY_MAX_PAGE)}
    else:
        result = _offset_page(location, referer, search_type, applied, page)
        reachable = min(result["total"], int(config.ZOMATO_DINE_OUT_MAX_ROWS))
        pagination = {"page": page, "items_per_page": SEARCH_PAGE_SIZE,
                      "total_pages": math.ceil(reachable / SEARCH_PAGE_SIZE), "total_count": result["total"]}
    return {
        "type": search_type,
        "place": parsers.parse_place(location),
        "sort": data.get("sort") or "popularity",
        "filters": {"min_rating": float(data["min_rating"]) if data.get("min_rating") else None,
                    "min_cost": data.get("min_cost"), "max_cost": data.get("max_cost"),
                    "cuisine": data.get("cuisine"), "dish_id": data.get("dish_id"),
                    "features": data.get("features") or []},
        "restaurants": result["rows"],
        "pagination": pagination,
    }


def restaurants_search(**data):
    if data["type"] == refs.DELIVERY:
        return _restaurants_search(**data)      # its pages are cached one by one, with their cursors
    return cached_call("zomato.search", data, _restaurants_search, _search_ttl)


# ---- restaurants/details -------------------------------------------------------------

def _fetch_restaurant(restaurant):
    if refs.is_restaurant_id(restaurant):
        payload = fetch_restaurant_info(restaurant)
    else:
        payload = fetch_page(restaurant + "/info")
    record = parsers.parse_restaurant(payload)
    if not record:
        raise ZomatoNotFound("not a restaurant page")
    return record


def _restaurant(ref):
    """A restaurant's record by id or site path (cached). Unknown -> NotFound."""
    try:
        return cached_call("zomato.restaurant", {"restaurant": ref}, _fetch_restaurant, ttl.RESTAURANT_CACHE)
    except ZomatoNotFound:
        what = f"restaurant {ref}" if refs.is_restaurant_id(ref) else f"restaurant {refs.SITE}{ref}"
        raise ZomatoNotFound(f"{what} not found on Zomato")


def restaurants_details(restaurant):
    return _restaurant(restaurant)


def _path_of(ref):
    """The restaurant's site path: the ref itself when it is one, else from its record."""
    if not refs.is_restaurant_id(ref):
        return ref
    path = refs.link_path(_restaurant(ref)["link"])
    if not path:
        raise ZomatoNotFound(f"restaurant {ref} has no page on Zomato")
    return path


def _brief(record):
    return {"id": record["id"], "name": record["name"], "link": record["link"]} if record else None


def _tab(ref, tab, query=None):
    """One tab page of a restaurant -> its raw answer. A path that is not
    a restaurant's answers another kind of page: NotFound."""
    path = _path_of(ref)
    try:
        payload = fetch_page(f"{path}/{tab}", query)
    except ZomatoNotFound:
        raise ZomatoNotFound(f"restaurant {refs.SITE}{path} not found on Zomato")
    if not parsers.parse_restaurant_brief(payload):
        raise ZomatoNotFound(f"{refs.SITE}{path} is not a restaurant page")
    return payload


# ---- restaurants/reviews -------------------------------------------------------------

def _restaurants_reviews(restaurant, type, sort, page):
    sort_token = refs.REVIEW_SORTS[sort]
    if type == "delivery":
        if page > SIGNED_OUT_REVIEW_PAGES:
            raise ValueError(f"page: Zomato shows delivery reviews to signed-out visitors up to page "
                             f"{SIGNED_OUT_REVIEW_PAGES} ({SIGNED_OUT_REVIEW_PAGES * REVIEWS_PAGE_SIZE} reviews per "
                             "sort order); the other sort orders reach other reviews.")
        record = _restaurant(restaurant)
        parsed = parsers.parse_reviews(fetch_reviews_page(record["id"], refs.REVIEW_TYPES[type], sort_token, page))
        parsed["total_pages"] = min(parsed["total_pages"], SIGNED_OUT_REVIEW_PAGES)
        brief = _brief(record)
    else:
        payload = _tab(restaurant, "reviews", f"page={page}&sort={sort_token}&filter={refs.REVIEW_TYPES[type]}")
        parsed = parsers.parse_reviews(payload)
        brief = parsers.parse_restaurant_brief(payload)
    reviews = parsed["reviews"] if parsed["page"] == page else []       # past the end the site repeats its last page
    return {
        "restaurant": brief,
        "type": type,
        "sort": sort,
        "reviews": reviews,
        "pagination": {"page": page, "items_per_page": REVIEWS_PAGE_SIZE, "total_pages": parsed["total_pages"],
                       "total_count": parsed["total_count"]},
    }


def restaurants_reviews(**data):
    return cached_call("zomato.reviews", data, _restaurants_reviews, ttl.REVIEWS_CACHE)


# ---- restaurants/menu ----------------------------------------------------------------

def _restaurants_menu(restaurant):
    path = _path_of(restaurant)
    menu_page, order_page = fanout.per_call([lambda: _tab(path, "menu"), lambda: _tab(path, "order")], 2)
    return {
        "restaurant": parsers.parse_restaurant_brief(menu_page),
        "menus": parsers.parse_menu(menu_page),
        "order_menu": parsers.parse_order_menu(order_page),
    }


def restaurants_menu(**data):
    return cached_call("zomato.menu", data, _restaurants_menu, ttl.MENU_CACHE)


# ---- restaurants/photos --------------------------------------------------------------

def _restaurants_photos(restaurant, category, page):
    payload = _tab(restaurant, "photos", f"page={page}&category={category}")
    parsed = parsers.parse_photos(payload)
    photos = parsed["photos"] if parsed["page"] == page else []         # past the end the site answers page 1 again
    return {
        "restaurant": parsers.parse_restaurant_brief(payload),
        "category": category,
        "category_counts": parsed["counts"],
        "photos": photos,
        "pagination": {"page": page, "items_per_page": PHOTOS_PAGE_SIZE, "total_pages": parsed["total_pages"],
                       "total_count": parsed["total_count"]},
    }


def restaurants_photos(**data):
    return cached_call("zomato.photos", data, _restaurants_photos, ttl.PHOTOS_CACHE)


# ---- restaurants/suggestions ---------------------------------------------------------

def _restaurants_suggestions(**data):
    # the search box of the dining-out page: its rows are the same on the delivery and nightlife pages
    location, _ = _location(data, refs.DEFAULT_SEARCH_TYPE)
    rows = fetch_suggestions(location, data["query"], refs.SEARCH_TYPES[refs.DEFAULT_SEARCH_TYPE]["context"])
    return {"query": data["query"], "place": parsers.parse_place(location), "suggestions": parsers.parse_suggestions(rows)}


def restaurants_suggestions(**data):
    return cached_call("zomato.suggestions", data, _restaurants_suggestions, ttl.SUGGESTIONS_CACHE)


# ---- collections ---------------------------------------------------------------------

def _collections_list(city):
    slug = refs.city_slug_of(city)
    path = f"/{slug}/collections"
    try:
        payload = fetch_page(path)
    except ZomatoNotFound:
        payload = None
    # a city the site does not know is answered with another city's collections: its own path says so
    answered = str((payload or {}).get("page_info", {}).get("pageUrl") or "").rstrip("/")
    if payload is None or answered != path:
        raise ZomatoNotFound(f"city '{slug}' not found on Zomato (cities/list has every city's slug)")
    collections = parsers.parse_collections(payload)
    return {"city": slug, "count": len(collections), "collections": collections}


def collections_list(**data):
    return cached_call("zomato.collections", data, _collections_list, ttl.COLLECTIONS_CACHE)


def _collections_details(collection):
    try:
        record = parsers.parse_collection(fetch_page(collection), collection)
    except ZomatoNotFound:
        record = None
    if not record:
        raise ZomatoNotFound(f"collection {refs.SITE}{collection} not found on Zomato "
                             "(collections/list has every collection of a city)")
    return record


def collections_details(**data):
    return cached_call("zomato.collection", data, _collections_details, ttl.COLLECTIONS_CACHE)


# ---- locations and cities ------------------------------------------------------------

def _locations_suggestions(query, latitude=None, longitude=None):
    rows = fetch_location_suggestions(query, latitude, longitude)
    locations = parsers.parse_locations(rows)
    return {"query": query, "count": len(locations), "locations": locations}


def locations_suggestions(**data):
    return cached_call("zomato.locations", data, _locations_suggestions, ttl.LOCATIONS_CACHE)


def _delivery_cities():
    """Every city Zomato delivers in (India's). An empty list is the answer a
    visitor outside India gets: an error here, never an answer to cache."""
    cities = parsers.parse_delivery_cities(fetch_page("/delivery-cities", cookie=INDIA_CITY_COOKIE))
    if not cities:
        raise ZomatoUpstreamError("the delivery-cities page listed no city")
    return cities


def _cities_list(country):
    record = parsers.parse_country(fetch_page(refs.COUNTRIES[country]))
    delivery = _delivery_cities() if country == "india" else []
    delivery_slugs = {city["slug"] for city in delivery}
    listed = {city["slug"] for city in record["cities"]}
    cities = [{"name": city["name"], "slug": city["slug"], "link": city["link"],
               "is_main_city": True, "has_delivery": city["slug"] in delivery_slugs} for city in record["cities"]]
    cities += [{"name": city["name"], "slug": city["slug"], "link": city["link"],
                "is_main_city": False, "has_delivery": True} for city in delivery if city["slug"] not in listed]
    return {"country": record["name"], "count": len(cities), "cities": cities}


def cities_list(**data):
    return cached_call("zomato.cities", data, _cities_list, ttl.CITIES_CACHE)
