"""JSON -> clean dicts for every /zomato/* endpoint. Pure functions, no I/O.

Every answer of the site is a tree of page sections (page_data.sections)
next to an `entities` store the sections point into by id (reviews,
images, ratings, review replies, similar restaurants).

Fixtures (zomato/fixtures/, captured 2026-12-10 through an Indian or an
ISP exit, in English):
  restaurant_22036163.json            restaurant/info: a dine-in restaurant with offers
  restaurant_19649639.json            ... one with delivery, a chain, similar restaurants
  restaurant_47978.json               ... known-for text, popular dishes, safety measures
  restaurant_sparse_21803389.json     ... no cuisines, rating, photos or menu
  restaurant_new_22967165.json        ... "NEW": reviews but no rating yet, closed now
  restaurant_delivery_only_20396362.json  ... a delivery kitchen
  restaurant_dubai_21293257.json      getPage /info of a Dubai restaurant (AED, a closed day)
  restaurant_not_found.json           restaurant/info of an unknown id
  page_not_found.json                 getPage of a page the site does not have
  search_dine_out.json                search/home: 12 dine-out rows, promoted ones among them
  search_delivery.json                ... 12 delivery rows (delivery time, offers)
  search_empty.json                   ... a search with no result
  search_past_end.json                ... the page after row 500 of a dine-out list
  reviews_dining_page_60.json         getPage /reviews?page=60&sort=da: 5 dining reviews
  reviews_dining_last_page.json       ... the last page (3 rows)
  reviews_popular.json                reviews/loadMore: reviews with photos and owner replies
  reviews_delivery.json               reviews/loadMore filter=reviews-delivery: 2 rows, a tag
  reviews_none.json                   getPage /reviews of a restaurant without reviews
  menu_22036163.json                  getPage /menu: three menus of page images
  menu_none.json                      getPage /menu of a restaurant without one (its overview)
  order_19649639.json                 getPage /order: an online order menu, 56 items
  order_delivery_only_20396362.json.gz  ... one with sizes and add-on groups
  order_none.json                     getPage /order of a restaurant without online ordering
  photos_page_2.json                  getPage /photos?page=2&category=all: 20 photos of 50
  photos_ambience.json                ... category=ambience
  photos_none.json                    getPage /photos of a restaurant without photos
  suggestions_biryani.json            search/autoSuggest: a dish and restaurants
  suggestions_mcdonalds.json          ... a chain's outlets and similar restaurants
  suggestions_pizza.json              ... a dish, a feature and restaurants
  suggestions_none.json               ... a word nothing matches
  collections_mumbai.json             getPage /mumbai/collections
  collection_insta_worthy.json        getPage /mumbai/insta-worthy: 59 places
  collection_bars.json                ... restaurants and chains
  locations_koramangala.json          location/search
  locations_none.json                 ... a word nothing matches
  location_delhi.json                 location/get of a point in New Delhi
  location_not_served.json            ... of a point in Paris
  country_india.json, country_uae.json   getPage /india, /uae
  delivery_cities.json                getPage /delivery-cities
  list_page_bandra_west.json          getPage of a locality list page (its location block)
"""
import json
import re

from scraper_utils.dates import iso_date
from scraper_utils.text import clean, html_to_text, multiline
from scraper_utils.values import as_dict, as_list, first_float, g, number, to_int
from zomato import refs

# the money sign the site prints -> ISO 4217 (India and the UAE are the countries it serves)
CURRENCIES = {"₹": "INR", "Rs": "INR", "Rs.": "INR", "INR": "INR", "AED": "AED"}
_CURRENCY_RE = re.compile(r"^\s*(₹|Rs\.?|INR|AED)\s*", re.I)
_AMOUNT_RE = re.compile(r"(₹|Rs\.?|INR|AED)\s*([0-9][0-9,]*(?:\.[0-9]+)?)", re.I)
_ABSOLUTE_DATE_RE = re.compile(r"^[A-Z][a-z]{2} \d{1,2}, \d{4}$")
_COUNT_RE = re.compile(r"([0-9][0-9,]*)")
_MINUTES_RE = re.compile(r"(\d+)(?:\s*[–-]\s*(\d+))?\s*min", re.I)
_SHOWING_RE = re.compile(r"of\s+([0-9][0-9,]*)", re.I)
_OUTLETS_RE = re.compile(r"all\s+([0-9][0-9,]*)\s", re.I)
_OFFER_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})$")


# ---- values --------------------------------------------------------------------------

def count_of(value):
    """1364 / "3,209" / "2,960 Reviews" -> the whole number; None for nothing."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    match = _COUNT_RE.search(str(value))
    return int(match.group(1).replace(",", "")) if match else None


def rating_of(value):
    """"4.6" / 4.6 -> 4.6; 0, "", "-", "NEW" -> None (not rated)."""
    try:
        rated = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return round(rated, 2) if rated > 0 else None


def currency_of(text):
    """The ISO code of the money sign a cost text opens with; None when it has none we know."""
    match = _AMOUNT_RE.search(text or "")
    if not match:
        return None
    sign = match.group(1)
    return CURRENCIES.get(sign) or CURRENCIES.get(sign.upper()) or CURRENCIES.get(sign.rstrip(".").title())


def amount_of(text):
    """"₹3,600 for two people (approx.)" -> 3600; "AED 200 for two" -> 200; None without an amount."""
    match = _AMOUNT_RE.search(text or "")
    return number(match.group(2).replace(",", "")) if match else None


def distance_km(text):
    """"557 m" -> 0.557, "2.7 km" -> 2.7; None for anything else."""
    text = (text or "").strip().lower()
    value = first_float(text)
    if value is None:
        return None
    if text.endswith("km"):
        return round(value, 3)
    if text.endswith("m"):
        return round(value / 1000, 3)
    return None


def posted(text):
    """A timestamp of the site -> (ISO date or None, the words or None):
    "Jul 20, 2025" is a date; "6 days ago" / "one month ago" stays as written."""
    text = clean(text)
    if not text:
        return None, None
    if _ABSOLUTE_DATE_RE.match(text):
        return iso_date(text), None
    return None, text


def postcode_of(value):
    """A postcode as written; None for nothing and for the "0" the site
    stores when it has none (Bukhara, the Starbucks at the Taj: 2026-12-11)."""
    text = clean(value)
    return None if not text or not text.strip("0") else text


def coordinates(latitude, longitude):
    """(latitude, longitude) as numbers; (None, None) for a point the site
    stores as 0, 0 (a place without coordinates) or for a missing one."""
    lat, lng = number(latitude), number(longitude)
    if lat is None or lng is None or (lat == 0 and lng == 0):
        return None, None
    return lat, lng


def offer_time(value):
    """"2026-12-10 13:00:00" (the restaurant's local clock) -> "2026-12-10T13:00:00"."""
    match = _OFFER_DATE_RE.match(str(value or ""))
    return f"{match.group(1)}T{match.group(2)}" if match else None


def _lines(text):
    """A text of several lines -> its lines, trimmed, empties dropped."""
    return [line for line in (clean(part) for part in str(text or "").split("\n")) if line]


def _names(text):
    """"Smart Omelette, Sausage Stuffing" -> ["Smart Omelette", "Sausage Stuffing"]."""
    return [name for name in (clean(part) for part in str(text or "").split(",")) if name]


def _image(value):
    """An image link without the site's resize query; None for a placeholder or nothing."""
    link = value.get("url") if isinstance(value, dict) else value
    if not link or not isinstance(link, str) or not link.startswith("http"):
        return None
    if "/images/placeholder" in link or "res_avatar_" in link:
        return None
    return link.split("?", 1)[0]


def _entity_ids(holder, kind):
    """The ids a section (or a review) lists for one kind of entity."""
    ids = []
    for group in as_list(g(holder, "entities")):
        if isinstance(group, dict) and group.get("entity_type") == kind:
            found = group.get("entity_ids")
            ids += found if isinstance(found, list) else ([found] if found else [])
    return ids


def _entity(payload, kind, entity_id):
    store = g(payload, "entities", kind)
    if isinstance(store, dict):
        return store.get(str(entity_id)) or store.get(entity_id)
    return None


def sections_of(payload):
    return as_dict(g(payload, "page_data", "sections"))


# ---- ratings and cuisines (shared by rows and records) --------------------------------

def _rating_kind(block):
    block = as_dict(block)
    rated = rating_of(block.get("rating"))
    return {"rating": rated, "reviews_count": count_of(block.get("reviewCount"))}


def parse_rating(rating, rating_new):
    """The rating block of a restaurant: the overall figure with its votes,
    then the dining and the delivery rating, each with its count."""
    rating = as_dict(rating)
    kinds = as_dict(g(rating_new, "ratings"))
    return {
        "overall": rating_of(rating.get("aggregate_rating")) or rating_of(rating.get("text")),
        "votes_count": count_of(rating.get("votes")),
        "is_new": bool(rating.get("is_new")),
        "has_suspicious_reviews": bool(rating.get("has_fake_reviews")) or bool(g(rating_new, "suspiciousReviewObj")),
        "dining": _rating_kind(kinds.get("DINING")),
        "delivery": _rating_kind(kinds.get("DELIVERY")),
    }


def _cuisine_names(cuisines):
    return [name for name in (clean(g(c, "name")) for c in as_list(cuisines)) if name]


# ---- restaurants/details --------------------------------------------------------------

def _opening_hours(timing):
    timing = as_dict(timing)
    return {
        "today": clean(timing.get("timing_desc")),
        "schedule": [{"days": clean(row.get("days")), "hours": clean(row.get("timing"))}
                     for row in as_list(g(timing, "customised_timings", "opening_hours")) if isinstance(row, dict)],
    }


def _cost(details):
    details = as_dict(details)
    costs = [c for c in as_list(details.get("cfts")) if isinstance(c, dict) and clean(c.get("title"))]
    main = clean(costs[0].get("title")) if costs else clean(details.get("cost_text_min_info"))
    return {
        "for_two": amount_of(main) if main and "for two" in main.lower() else None,
        "currency": currency_of(main),
        "text": main,
        "note": clean(costs[0].get("subtitle")) if costs else None,
        "other": [{"text": clean(c.get("title")), "amount": amount_of(c.get("title"))} for c in costs[1:]],
        "how_computed": clean(details.get("tooltip_text")),
        "payment_methods": _lines(details.get("accepted_payments")),
    }


def _offer(offer):
    details = as_dict(offer.get("offerDetails"))
    assets = as_dict(details.get("assets"))
    value = details.get("offerVal")
    title = _lines(offer.get("title"))
    return {
        "heading": clean(offer.get("heading")),
        "title": " ".join(title) or None,
        "subtitle": " ".join(_lines(offer.get("subtitle"))) or None,
        "type": clean(offer.get("offerType")),
        "value": clean(assets.get("offer_value")) or (clean(value) if isinstance(value, str) else None),
        "discount_percent": number(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None,
        "voucher_code": clean(assets.get("voucher_code")),
        "starts_at": offer_time(offer.get("start_time") or details.get("startTime")),
        "ends_at": offer_time(offer.get("end_time") or details.get("endTime")),
        "terms": [t for t in (clean(t) for t in as_list(assets.get("terms"))) if t],
        "is_highlighted": bool(offer.get("highlighted")),
    }


def _bank_offer(offer):
    return {
        "id": clean(offer.get("offer_id")),
        "title": clean(offer.get("title")),
        "subtitle": clean(offer.get("sub_title")),
        "voucher_code": clean(offer.get("voucher_code")),
        "value": clean(offer.get("offer_value")),
        "terms": [t for t in (clean(t) for t in as_list(offer.get("terms"))) if t],
        "logo": _image(offer.get("offer_logo")),
    }


def _similar(record, restaurant_id):
    location = as_dict(record.get("location"))
    return {
        "id": to_int(restaurant_id),
        "name": clean(record.get("name")),
        "link": refs.restaurant_link(record.get("url") or record.get("resUrl") or record.get("res_url")),
        "image": _image(record.get("thumb") or record.get("res_thumb") or record.get("image")),
        "cuisines": _names(record.get("cuisines")),
        "rating": parse_rating(record.get("rating"), record.get("rating_new")),
        "locality": clean(location.get("locality_verbose")),
        "address": clean(location.get("address")),
        "latitude": number(location.get("latitude")),
        "longitude": number(location.get("longitude")),
    }


def _photo(image):
    """One entity of the IMAGES store."""
    if not isinstance(image, dict):
        return None
    uploaded_at, uploaded_ago = posted(image.get("timestamp"))
    return {
        "id": clean(image.get("photoId")),
        "link": _image(image.get("url")),
        "thumbnail": clean(image.get("thumbUrl")),
        "uploaded_at": uploaded_at,
        "uploaded_ago": uploaded_ago,
        "likes_count": count_of(image.get("likeCount")) or 0,
        "comments_count": count_of(image.get("commentCount")) or 0,
        "uploader": {
            "name": clean(image.get("uploaderName")),
            "link": refs.site_link(image.get("uploaderProfileUrl")),
            "image": _image(image.get("uploaderProfilePic")),
        },
    }


def parse_restaurant_brief(payload):
    """The restaurant a tab page is about: {id, name, link}; None when the
    answer has no basic info (reviews/loadMore carries only the reviews)."""
    basic = as_dict(sections_of(payload).get("SECTION_BASIC_INFO"))
    restaurant_id = to_int(basic.get("res_id")) or to_int(g(payload, "page_info", "resId"))
    if not restaurant_id:
        return None
    return {"id": restaurant_id, "name": clean(basic.get("name")), "link": refs.restaurant_link(basic.get("resUrl"))}


def parse_restaurant(payload):
    """restaurant/info (or getPage <path>/info) -> the restaurant record.
    None when the answer has no basic info."""
    sections = sections_of(payload)
    basic = as_dict(sections.get("SECTION_BASIC_INFO"))
    restaurant_id = to_int(basic.get("res_id"))
    if not restaurant_id:
        return None
    contact = as_dict(sections.get("SECTION_RES_CONTACT"))
    details = as_dict(sections.get("SECTION_RES_DETAILS"))
    header = as_dict(sections.get("SECTION_RES_HEADER_DETAILS"))
    offers = as_dict(sections.get("SECTION_DINING_OFFERS_V2"))
    carousel = as_dict(sections.get("SECTION_IMAGE_CAROUSEL"))
    chain_text = clean(contact.get("res_chain_text"))
    outlets = _OUTLETS_RE.search(chain_text or "")
    photos = [p for p in (_photo(_entity(payload, "IMAGES", i)) for i in _entity_ids(carousel, "IMAGES")) if p]
    similar = [_similar(record, i) for i in _entity_ids(sections.get("SECTION_SIMILAR_RES"), "RESTAURANTS")
               for record in [_entity(payload, "RESTAURANTS", i)] if isinstance(record, dict)]
    latitude, longitude = coordinates(contact.get("latitude"), contact.get("longitude"))
    return {
        "id": restaurant_id,
        "name": clean(basic.get("name")),
        "link": refs.restaurant_link(basic.get("resUrl")),
        "share_link": refs.site_link(g(sections, "SECTION_USER_ACTIONS", "share", "url")),
        "image": _image(basic.get("res_thumb")),
        "status": clean(basic.get("res_status_text")),
        "is_permanently_closed": bool(basic.get("is_perm_closed")),
        "is_temporarily_closed": bool(basic.get("is_temp_closed")),
        "is_opening_soon": bool(basic.get("is_opening_soon")),
        "is_delivery_only": bool(basic.get("is_delivery_only")) or bool(contact.get("is_dark_kitchen")),
        "is_claimed": bool(g(sections, "SECTION_FOOTER", "claim", "isClaimed")),
        "cuisines": _cuisine_names(g(details, "CUISINES", "cuisines")) or _names(basic.get("cuisine_string")),
        "establishment_types": [name for name in (clean(e.get("name") if isinstance(e, dict) else e)
                                                  for e in as_list(header.get("ESTABLISHMENTS"))) if name],
        "known_for": clean(g(details, "KNOWN_FOR", "knownFor")),
        "popular_dishes": _names(g(details, "TOP_DISHES", "description")),
        "people_say": _names(g(details, "PEOPLE_LIKED", "description")),
        "rating": parse_rating(basic.get("rating"), basic.get("rating_new")),
        "bookmarks_count": count_of(g(sections, "SECTION_USER_ACTIONS", "bookmark", "count")),
        "cost": _cost(details.get("CFT_DETAILS")),
        "opening_hours": _opening_hours(basic.get("timing")),
        "location": {
            "address": clean(contact.get("address")),
            "locality": clean(contact.get("locality_verbose")),
            "locality_link": refs.site_link(g(header, "LOCALITY", "url")),
            "city": clean(contact.get("city_name")),
            "country": clean(contact.get("country_name")),
            "postcode": postcode_of(contact.get("zipcode")),
            "latitude": latitude,
            "longitude": longitude,
        },
        "phones": _names(g(contact, "phoneDetails", "phoneStr")) if contact.get("is_phone_available") else [],
        "chain": {
            "outlets_count": count_of(outlets.group(1)) if outlets else None,
            "link": refs.site_link(contact.get("res_chain_url")),
        } if chain_text or contact.get("res_chain_url") else None,
        "features": [{"name": clean(h.get("text")), "is_available": str(h.get("type")).upper() != "UNAVAILABLE"}
                     for h in as_list(g(details, "HIGHLIGHTS", "highlights")) if isinstance(h, dict) and clean(h.get("text"))],
        "safety_measures": [name for name in (clean(g(v, "subtitle"))
                                              for v in as_dict(sections.get("SECTION_FEATURE_RAIL")).values()) if name],
        "menus": [{"name": clean(m.get("label")), "pages_count": count_of(m.get("subtitle")),
                   "thumbnail": clean(m.get("thumb"))}
                  for m in as_list(g(details, "IMAGE_MENUS", "menus")) if isinstance(m, dict)],
        "offers": [_offer(o) for o in as_list(offers.get("offers")) if isinstance(o, dict)],
        "bank_offers": [_bank_offer(o) for o in as_list(offers.get("bank_offers")) if isinstance(o, dict)],
        "photos": photos,
        "has_more_photos": bool(carousel.get("has_more_photo")),
        "breadcrumbs": [{"name": clean(b.get("title")), "link": refs.site_link(b.get("url"))}
                        for b in as_list(sections.get("SECTION_BREADCRUMBS")) if isinstance(b, dict) and clean(b.get("title"))],
        "similar_restaurants": similar,
    }


# ---- restaurants/search ---------------------------------------------------------------

def _delivery(order):
    """A row's `order` block ([] when the restaurant takes no online order)."""
    if not isinstance(order, dict) or not order:
        return None
    text = clean(order.get("deliveryTime"))
    minutes = _MINUTES_RE.search(text or "")
    return {
        "time": text,
        "min_minutes": int(minutes.group(1)) if minutes else None,
        "max_minutes": int(minutes.group(2) or minutes.group(1)) if minutes else None,
        "is_serviceable": bool(order.get("isServiceable")),
        "has_online_ordering": bool(order.get("hasOnlineOrdering")),
        "status": clean(g(order, "actionInfo", "text")),
        "link": refs.site_link(g(order, "actionInfo", "clickUrl")),
    }


def _gold(gold):
    if not isinstance(gold, dict) or not gold:
        return None
    text = " ".join(part for part in (clean(gold.get("text")), clean(gold.get("offerValue"))) if part)
    percent = gold.get("instant")
    return {"text": text or None,
            "discount_percent": number(percent) if isinstance(percent, (int, float)) and not isinstance(percent, bool) and percent else None,
            "is_welcome_offer": bool(gold.get("welcome_offer")), "is_gold_offer": bool(gold.get("gold_offer"))}


def parse_search_row(row):
    """One restaurant row of a list (search/home) or of the search box."""
    info = as_dict(row.get("info"))
    locality = as_dict(info.get("locality"))
    for_two, for_one = clean(g(info, "cft", "text")), clean(g(info, "cfo", "text"))
    return {
        "id": to_int(info.get("resId")),
        "name": clean(info.get("name")),
        "link": refs.restaurant_link(g(row, "cardAction", "clickUrl") or g(row, "actionInfo", "clickUrl")),
        "image": _image(info.get("image")) or _image(info.get("o2FeaturedImage")),
        "cuisines": _cuisine_names(info.get("cuisine")),
        "rating": parse_rating(info.get("rating"), info.get("ratingNew")),
        "cost_for_two": amount_of(for_two),
        "cost_for_one": amount_of(for_one),
        "currency": currency_of(for_two) or currency_of(for_one),
        "locality": clean(locality.get("name")),
        "locality_link": refs.site_link(locality.get("localityUrl")),
        "address": clean(locality.get("address")),
        "distance_km": distance_km(row.get("distance")),
        "opening_hours_today": clean(g(info, "timing", "text")),
        "delivery": _delivery(row.get("order")),
        "offers": [text for text in ([clean(row.get("promoOffer"))]
                                     + [clean(g(o, "text")) for o in as_list(row.get("bulkOffers"))]) if text],
        "dining_offer": _gold(row.get("gold")),
        "is_promoted": bool(row.get("isPromoted")),
        "is_closed_for_orders": bool(row.get("isDisabled")),
    }


def search_metadata(payload):
    """The searchMetaData of a search answer, without the filter lists:
    what the next page of a delivery list opens with."""
    meta = dict(as_dict(g(payload, "sections", "SECTION_SEARCH_META_INFO", "searchMetaData")))
    meta.pop("filterInfo", None)
    return meta


def parse_search(payload):
    """search/home -> {"restaurants", "total_count", "has_more", "metadata"}."""
    meta = search_metadata(payload)
    rows = [parse_search_row(row) for row in as_list(g(payload, "sections", "SECTION_SEARCH_RESULT"))
            if isinstance(row, dict) and row.get("type") == "restaurant"]
    return {"restaurants": [r for r in rows if r["id"]], "total_count": count_of(meta.get("totalResults")) or 0,
            "has_more": bool(meta.get("hasMore")), "metadata": meta}


def parse_place(location):
    """A location block (of a list page or of location/get) -> the place a
    search ran around, for the answer. None for a point Zomato does not serve."""
    location = as_dict(location)
    if not to_int(location.get("entityId")) and not to_int(location.get("cityId")):
        return None
    return {
        "name": clean(location.get("entityName")) or clean(location.get("displayTitle")),
        "type": clean(location.get("entityType")),
        "city": clean(location.get("cityName")),
        "country": clean(location.get("countryName")),
        "latitude": number(location.get("latitude")),
        "longitude": number(location.get("longitude")),
        "has_delivery": bool(location.get("o2Serviceable")),
    }


# ---- restaurants/reviews --------------------------------------------------------------

def _review_tags(tags):
    """{"negative": {"185013": "bad taste"}} -> [{"name", "sentiment"}]."""
    out = []
    for sentiment, group in as_dict(tags).items():
        values = group.values() if isinstance(group, dict) else as_list(group)
        out += [{"name": clean(v), "sentiment": clean(sentiment)} for v in values if clean(v)]
    return out


def _reply(reply):
    posted_at, posted_ago = posted(reply.get("timestamp"))
    return {"id": to_int(reply.get("commentId")), "text": multiline(html_to_text(reply.get("comment"))),
            "author_name": clean(reply.get("userName")), "author_link": refs.site_link(reply.get("userProfileUrl")),
            "posted_at": posted_at, "posted_ago": posted_ago}


def _review(payload, review):
    rating_ids = _entity_ids(review.get("rating"), "RATING")
    rating = as_dict(_entity(payload, "RATING", rating_ids[0])) if rating_ids else {}
    posted_at, posted_ago = posted(review.get("timestamp"))
    experience = clean(review.get("experience")) or clean(rating.get("experience"))
    kind = clean(review.get("ratingV2Text")) or clean(rating.get("ratingV2Text"))
    photos = [p for p in (_photo(_entity(payload, "IMAGES", i)) for i in _entity_ids(review.get("reviewPhotos"), "IMAGES")) if p]
    replies = [_reply(r) for r in (_entity(payload, "REVIEW_REPLIES", i)
                                   for i in _entity_ids(review.get("managementComments"), "REVIEW_REPLIES"))
               if isinstance(r, dict)]
    return {
        "id": to_int(review.get("reviewId")),
        "link": clean(review.get("reviewUrl")),
        "type": kind.lower() if kind else None,
        "experience": experience,
        "rating": rating_of(review.get("ratingV2")) or rating_of(rating.get("rating")),
        "rating_label": clean(rating.get("text")),
        "text": multiline(html_to_text(review.get("reviewText"))),
        "posted_at": posted_at,
        "posted_ago": posted_ago,
        "likes_count": count_of(review.get("likeCount")) or 0,
        "comments_count": count_of(review.get("commentCount")) or 0,
        "tags": _review_tags(review.get("reviewTags")),
        "photos": [{"id": p["id"], "link": p["link"], "thumbnail": p["thumbnail"]} for p in photos],
        "owner_replies": replies,
        "has_more_owner_replies": bool(review.get("moreManagementComments")),
        # The reviewer's review and follower counts are left out: Zomato sends
        # 0 for both to a signed-out visitor (243 of 243 reviews, 2026-12-11).
        "reviewer": {
            "id": to_int(review.get("reviewUserId")),
            "name": clean(review.get("userName")),
            "link": refs.site_link(review.get("userProfileUrl")),
            "image": _image(review.get("userProfilePic")),
        },
    }


def parse_reviews(payload):
    """A reviews page (getPage <path>/reviews or reviews/loadMore) ->
    {"reviews", "page", "total_pages", "total_count"}. `page` is the page
    the site answered, which is the last one when a later one was asked."""
    section = as_dict(sections_of(payload).get("SECTION_REVIEWS"))
    reviews = [_review(payload, r) for r in (_entity(payload, "REVIEWS", i) for i in _entity_ids(section, "REVIEWS"))
               if isinstance(r, dict)]
    total = _SHOWING_RE.search(str(section.get("pageReviewsText") or ""))
    return {
        "reviews": reviews,
        "page": to_int(section.get("currentPage")) or 1,
        "total_pages": to_int(section.get("numberOfPages")) or 0,
        "total_count": count_of(total.group(1)) if total else (len(reviews) if reviews else 0),
    }


# ---- restaurants/menu -----------------------------------------------------------------

def parse_menu(payload):
    """getPage <path>/menu -> the dine-in menus, each a list of page
    images. [] when the restaurant has none (the site answers its overview).
    The "All" menu, which repeats every page of the others, is left out
    unless it is the only one."""
    menus = []
    for menu in as_list(g(sections_of(payload), "SECTION_IMAGE_MENU", "menuItems")):
        if not isinstance(menu, dict):
            continue
        pages = [{"image": _image(p.get("url")), "thumbnail": clean(p.get("thumbUrl"))}
                 for p in as_list(menu.get("pages")) if isinstance(p, dict) and _image(p.get("url"))]
        menus.append({"name": clean(menu.get("label")), "pages_count": count_of(menu.get("subtitle")) or len(pages),
                      "pages": pages})
    named = [m for m in menus if (m["name"] or "").lower() != "all"]
    return named or menus


def _choice(item):
    return {"id": clean(item.get("id")), "name": clean(item.get("name")), "price": number(item.get("price")),
            "is_default": bool(item.get("is_default")),
            "is_available": clean(item.get("item_state")) in (None, "available"),
            "dietary": [d for d in (clean(d) for d in as_list(item.get("dietary_slugs"))) if d]}


def _choice_group(group):
    group = as_dict(group.get("group") if isinstance(group, dict) and "group" in group else group)
    return {
        "id": clean(group.get("id")),
        "name": clean(group.get("name")),
        "min_choices": to_int(group.get("min")),
        "max_choices": to_int(group.get("max")),
        "choices": [_choice(as_dict(c.get("item") if isinstance(c, dict) and "item" in c else c))
                    for c in as_list(group.get("items")) if isinstance(c, dict)],
    }


def _votes(text):
    return count_of(text) if text and "vote" in str(text).lower() else None


def _menu_item(item, groups_by_id):
    dietary = [d for d in (clean(d) for d in as_list(item.get("dietary_slugs"))) if d]
    labels = [text for text in (clean(g(t, "title", "text")) for t in as_list(item.get("tag_objects"))) if text]
    groups = [_choice_group(gr) for gr in as_list(item.get("groups")) if isinstance(gr, dict)]
    groups += [_choice_group(groups_by_id[i]) for i in as_list(item.get("modifier_group_ids")) if i in groups_by_id]
    price = number(item.get("price"))
    if not price:
        price = number(item.get("display_price")) or number(item.get("default_price")) or number(item.get("min_price"))
    return {
        "id": clean(item.get("id")),
        "name": clean(item.get("name")),
        "description": multiline(html_to_text(item.get("desc"))),
        "price": price,
        "min_price": number(item.get("min_price")) or None,
        "max_price": number(item.get("max_price")) or None,
        "is_veg": True if "veg" in dietary else (False if dietary else None),
        "dietary": dietary,
        "labels": labels,
        "image": _image(item.get("item_image_url")),
        "rating": rating_of(g(item, "rating", "value")),
        "votes_count": _votes(g(item, "rating", "total_rating_text")),
        "is_available": clean(item.get("item_state")) in (None, "available"),
        "choice_groups": groups,
    }


def parse_order_menu(payload):
    """getPage <path>/order -> the online order menu: how the restaurant
    takes orders, then every menu with its sections and items. None when
    the restaurant takes no online order (the site answers its overview)."""
    data = as_dict(g(payload, "page_data"))
    menu_list = as_dict(g(data, "order", "menuList"))
    details = as_dict(data.get("orderDetails"))
    if not menu_list and not details:
        return None
    groups_by_id = {key: value for key, value in as_dict(menu_list.get("modifierGroups")).items()}
    currency = as_dict(g(data, "metaData", "currencyDetails"))
    menus = []
    for holder in as_list(menu_list.get("menus")):
        menu = as_dict(g(holder, "menu"))
        if not menu or menu.get("is_hidden"):
            continue
        sections = []
        for category in as_list(menu.get("categories")):
            category = as_dict(g(category, "category"))
            items = [_menu_item(as_dict(i.get("item")), groups_by_id) for i in as_list(category.get("items"))
                     if isinstance(i, dict) and isinstance(i.get("item"), dict)]
            if items:
                sections.append({"name": clean(category.get("name")), "items": items})
        menus.append({"id": clean(menu.get("id")), "name": clean(menu.get("name")),
                      "items_count": sum(len(s["items"]) for s in sections), "sections": sections})
    minimum = as_dict(details.get("minOrderAmountDetails"))
    return {
        "has_online_ordering": bool(details.get("hasOnlineOrdering")),
        "is_accepting_orders": bool(details.get("isO2Active")) if "isO2Active" in details else None,
        "delivery_time": clean(details.get("deliveryTime")),
        "min_order_amount": number(minimum.get("minOrderAmount")),
        "currency": clean(currency.get("currencyISOCode")) or CURRENCIES.get(clean(currency.get("currency")) or ""),
        "offers": [text for text in ([clean(details.get("promoOffer"))]
                                     + [clean(g(o, "text")) or clean(g(o, "title")) for o in as_list(g(data, "metaData", "offers"))]) if text],
        "fssai_license": clean(g(menu_list, "fssaiInfo", "text")),
        "are_prices_hidden": bool(g(data, "order", "price_login_blocker")),
        "items_count": sum(m["items_count"] for m in menus),
        "menus": menus,
    }


# ---- restaurants/photos ---------------------------------------------------------------

def parse_photos(payload):
    """getPage <path>/photos -> {"photos", "page", "total_pages",
    "total_count", "category", "counts"}. A restaurant without photos (the
    site answers its overview) has none of it: empty."""
    section = as_dict(sections_of(payload).get("SECTION_GALLERY_PHOTOS"))
    photos = [p for p in (_photo(_entity(payload, "IMAGES", i)) for i in _entity_ids(section, "IMAGES")) if p]
    total = _SHOWING_RE.search(str(section.get("pageImagesText") or ""))
    counts = [{"category": clean(key), "count": count_of(str(text).rsplit("(", 1)[-1])}
              for key, text in as_dict(section.get("tabsCount")).items()]
    return {
        "photos": photos,
        "page": to_int(section.get("currentPage")) or 1,
        "total_pages": to_int(section.get("numberOfPages")) or 0,
        "total_count": count_of(total.group(1)) if total else len(photos),
        "category": clean(section.get("selectedTab")),
        "counts": counts,
    }


# ---- restaurants/suggestions ----------------------------------------------------------

_SUGGESTION_TYPES = {"universal_dish": "dish", "attribute": "feature", "restaurant": "restaurant",
                     "cuisine": "cuisine", "chain": "chain", "locality": "locality"}
_QUERY_ID_RE = re.compile(r"[?&](dishv2_id|attribute|chain|cuisine)=([0-9]+)")


def _suggested_restaurant(row, group=None):
    parsed = parse_search_row(row)
    chain = _QUERY_ID_RE.search(str(g(row, "viewAllInfo", "clickUrl") or ""))
    table = as_dict(row.get("table"))
    parsed["chain_id"] = to_int(chain.group(2)) if chain else None
    parsed["has_table_booking"] = bool(table.get("isBookingAvailable")) if table else None
    for key in ("dining_offer", "offers"):  # the search box's rows carry neither (order.promoOffers was "" in every row seen)
        parsed.pop(key, None)
    return {"type": "restaurant", "id": parsed["id"], "name": parsed["name"], "link": parsed["link"],
            "group": group, "image": parsed["image"], "restaurant": parsed}


def parse_suggestions(rows):
    """search/autoSuggest -> a flat list: dishes (their id is `dish_id`
    of restaurants/search), features, restaurants, and the outlets of a
    chain and its look-alikes as restaurants of a named group."""
    out, seen = [], set()

    def add(entry):
        key = (entry["type"], entry["id"], entry.get("group"))
        if key not in seen:
            seen.add(key)
            out.append(entry)

    for row in as_list(rows):
        if not isinstance(row, dict):
            continue
        kind = clean(row.get("entityType"))
        if isinstance(row.get("items"), list):          # chain_outlets / similar: a titled group of restaurants
            group = "chain_outlets" if kind == "chain_outlets" else (kind or "similar")
            chain = _QUERY_ID_RE.search(str(g(row, "actionInfo", "clickUrl") or ""))
            items = [item for item in row["items"] if isinstance(item, dict) and to_int(g(item, "info", "resId"))]
            if kind == "chain_outlets" and chain:
                add({"type": "chain", "id": to_int(chain.group(2)),
                     "name": clean(g(items[0], "info", "name")) if items else clean(row.get("title")),
                     "link": None, "group": None, "image": None, "restaurant": None})
            for item in items:
                add(_suggested_restaurant(item, group=group))
            continue
        if kind == "restaurant":
            add(_suggested_restaurant(row))
            continue
        add({"type": _SUGGESTION_TYPES.get(kind, kind), "id": to_int(row.get("entityId")),
             "name": clean(g(row, "info", "name")) or clean(row.get("name")), "link": None, "group": None,
             "image": _image(g(row, "info", "image")), "restaurant": None})
    return out


# ---- collections ----------------------------------------------------------------------

def _collection_row(row):
    return {"id": to_int(row.get("id")), "name": clean(row.get("name")),
            "places_count": count_of(row.get("num_places")), "link": refs.site_link(row.get("url")),
            "image": _image(row.get("image"))}


def parse_collections(payload):
    """getPage /<city>/collections -> the city's collections."""
    section = as_dict(sections_of(payload).get("SECTION_COLLECTIONS"))
    return [_collection_row(row) for row in as_list(section.get("collections")) if isinstance(row, dict)]


def _collection_place(row):
    subtitle = as_dict(row.get("subtitleData"))
    kind = clean(row.get("type"))
    link = refs.site_link(row.get("url"))
    return {
        "id": to_int(row.get("id")),
        "type": kind,
        "name": clean(row.get("name")),
        "link": refs.restaurant_link(link) if kind == "restaurant" else link,
        "image": _image(row.get("imageUrl")),
        "cuisines": _cuisine_names(subtitle.get("cuisines")),
        "locality": clean(g(subtitle, "locality", "text")),
        "locality_link": refs.site_link(g(subtitle, "locality", "url")),
        "rating": parse_rating(row.get("rating"), row.get("rating_new")),
        "offer": clean(row.get("proOfferText")),
        "dining_offer": _gold(row.get("gold")),
    }


def parse_collection(payload, path=None):
    """getPage /<city>/<collection> -> the collection with every place in
    it. None when the page is not a collection."""
    sections = sections_of(payload)
    header = as_dict(sections.get("SECTION_HEADER_DATA"))
    if not header and "SECTION_ENTITIES_DATA" not in sections:
        return None
    others = [_collection_row(row) for row in as_list(g(sections, "SECTION_MORE_COLLECTIONS", "collections"))
              if isinstance(row, dict)]
    own_path = path or clean(g(payload, "page_info", "pageUrl")) or ""
    own = next((c for c in others if refs.link_path(c["link"]) == own_path.rstrip("/")), None)
    places = [_collection_place(row) for row in as_list(sections.get("SECTION_ENTITIES_DATA")) if isinstance(row, dict)]
    return {
        "id": own["id"] if own else None,
        "name": clean(header.get("collectionName")),
        "link": refs.site_link(own_path) if own_path else None,
        "share_link": refs.site_link(header.get("url")),
        "description": clean(header.get("description")),
        "long_description": multiline(html_to_text(header.get("longDescription"))),
        "tags": _names(header.get("tags")),
        "image": _image(header.get("image")),
        "places_count": count_of(header.get("numPlaces")) or len(places),
        "places": places,
        "more_collections": [c for c in others if c is not own],
    }


# ---- locations and cities -------------------------------------------------------------

def parse_locations(rows):
    """location/search -> the suggested places with their coordinates."""
    out = []
    for row in as_list(rows):
        if not isinstance(row, dict):
            continue
        latitude, longitude = coordinates(row.get("entity_latitude"), row.get("entity_longitude"))
        out.append({
            "name": clean(row.get("entity_title")) or clean(row.get("display_title")),
            "description": clean(row.get("entity_subtitle")) or clean(row.get("display_subtitle")),
            "full_name": clean(row.get("entity_name")),
            "type": clean(row.get("location_type")) or clean(row.get("entity_type")),
            "latitude": latitude,
            "longitude": longitude,
            "zomato_id": to_int(row.get("entity_id")) or None,
            "google_place_id": clean(g(row, "place", "place_id")) if g(row, "place", "place_type") == "GOOGLE_PLACE" else None,
            "has_delivery": bool(row.get("is_order_location")),
        })
    return out


def _city_slug(link):
    parts = [p for p in refs.link_path(link).split("/") if p]
    return parts[0] if parts else None


def parse_country(payload):
    """getPage /india -> {"name", "cities": [{name, slug, link}]}."""
    data = as_dict(g(payload, "page_data"))
    cities, seen = [], set()
    for rows in as_dict(data.get("states")).values():
        for row in as_list(rows):
            slug = _city_slug(g(row, "url"))
            if slug and slug not in seen:
                seen.add(slug)
                cities.append({"name": clean(row.get("name")), "slug": slug, "link": refs.site_link(row.get("url"))})
    return {"name": clean(data.get("name")), "cities": cities}


def parse_delivery_cities(payload):
    """getPage /delivery-cities -> [{name, slug, link}]: every city Zomato delivers in."""
    cities, seen = [], set()
    for row in as_list(g(payload, "page_data", "allO2Cities")):
        slug = _city_slug(g(row, "url"))
        if slug and slug not in seen:
            seen.add(slug)
            cities.append({"name": clean(row.get("name")), "slug": slug, "link": refs.site_link(f"/{slug}")})
    return cities


def location_block(payload):
    """The location block a list page carries (what a search around it sends)."""
    block = g(payload, "location")
    return block if isinstance(block, dict) and block else None


def dumps(value):
    """JSON text as the site's own script writes it (no spaces)."""
    return json.dumps(value, separators=(",", ":"))
