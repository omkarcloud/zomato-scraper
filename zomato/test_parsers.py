"""Offline tests for zomato/parsers.py against the raw captures in
fixtures/ (taken 2026-12-10, untrimmed), plus the value helpers.

    python -m pytest zomato/test_parsers.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zomato import parsers  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
ONE8 = {"id": 22036163, "name": "One8 Commune - Lower Parel",
        "link": "https://www.zomato.com/mumbai/one8-commune-lower-parel-lower-parel"}


def load(name):
    opener = gzip.open if name.endswith(".gz") else open
    with opener(os.path.join(FIXTURES, name), "rt", encoding="utf-8") as f:
        return json.load(f)


def snake_keys(value, path=""):
    """Every key of an answer is snake_case, none is `url`, no value is ''."""
    if isinstance(value, dict):
        for key, inner in value.items():
            assert key == key.lower() and " " not in key and key != "url", f"{path}.{key}"
            snake_keys(inner, f"{path}.{key}")
    elif isinstance(value, list):
        for inner in value:
            snake_keys(inner, path + "[]")
    else:
        assert value != "", path


# ---- values --------------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    (1364, 1364), ("3,209", 3209), ("2,960 Reviews", 2960), ("59 Places", 59), ("18 pages", 18), ("1 page", 1),
    ("", None), (None, None), (True, None), ("NEW", None),
])
def test_count_of(value, expected):
    assert parsers.count_of(value) == expected


@pytest.mark.parametrize("value, expected", [
    ("4.6", 4.6), (4.0, 4.0), ("5", 5.0), (0, None), ("0", None), ("", None), ("-", None), ("NEW", None), (None, None),
])
def test_rating_of(value, expected):
    assert parsers.rating_of(value) == expected


@pytest.mark.parametrize("text, amount, currency", [
    ("₹3,600 for two people (approx.) Without alcohol", 3600, "INR"),
    ("₹150 for one", 150, "INR"),
    ("AED 200 for two", 200, "AED"),
    ("₹650 for a pint of beer (approx.)", 650, "INR"),
    (" for two", None, None),
    (None, None, None),
])
def test_cost_text(text, amount, currency):
    assert parsers.amount_of(text) == amount
    assert parsers.currency_of(text) == currency


@pytest.mark.parametrize("text, expected", [
    ("557 m", 0.557), ("2.7 km", 2.7), ("16.3 km", 16.3), ("0.9 km", 0.9), ("", None), (None, None), ("near", None),
])
def test_distance_km(text, expected):
    assert parsers.distance_km(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("Jul 20, 2025", ("2025-07-20", None)),
    ("Feb 10, 2024", ("2024-02-10", None)),
    ("6 days ago", (None, "6 days ago")),
    ("one month ago", (None, "one month ago")),
    ("", (None, None)),
    (None, (None, None)),
])
def test_posted(text, expected):
    assert parsers.posted(text) == expected


@pytest.mark.parametrize("value, expected", [
    ("400012", "400012"), (" 400050 ", "400050"), ("0", None), ("000000", None), ("", None), (None, None),
])
def test_postcode_of(value, expected):
    assert parsers.postcode_of(value) == expected


@pytest.mark.parametrize("latitude, longitude, expected", [
    ("19.0070686000", "72.8335439000", (19.0070686, 72.8335439)), (25.14, 55.22, (25.14, 55.22)),
    (0, 0, (None, None)), ("0.0000000000", "0.0000000000", (None, None)), (None, 72.8, (None, None)), ("", "", (None, None)),
])
def test_coordinates(latitude, longitude, expected):
    assert parsers.coordinates(latitude, longitude) == expected


def test_offer_time():
    assert parsers.offer_time("2026-12-10 13:00:00") == "2026-12-10T13:00:00"
    assert parsers.offer_time("") is None
    assert parsers.offer_time(None) is None


# ---- restaurants/details -------------------------------------------------------------

def test_restaurant_dine_in():
    r = parsers.parse_restaurant(load("restaurant_22036163.json"))
    snake_keys(r)
    assert {k: r[k] for k in ONE8} == ONE8
    assert r["share_link"] == "https://zoma.to/r/22036163"
    assert r["status"] == "Open now"
    assert r["cuisines"] == ["Chinese", "Continental", "Italian", "North Indian"]
    assert r["rating"] == {"overall": 4.6, "votes_count": 1364, "is_new": False, "has_suspicious_reviews": False,
                           "dining": {"rating": 4.6, "reviews_count": 1364},
                           "delivery": {"rating": 3.9, "reviews_count": 10}}
    assert r["cost"]["for_two"] == 3600 and r["cost"]["currency"] == "INR"
    assert r["cost"]["text"] == "₹3,600 for two people (approx.) Without alcohol"
    assert r["cost"]["payment_methods"] == ["Digital payments accepted"]
    assert r["opening_hours"] == {"today": "12noon – 12midnight (Today)",
                                  "schedule": [{"days": "Mon-Sun", "hours": "12noon – 12midnight"}]}
    assert r["location"] == {
        "address": "Unit 101, Tower 2A Lobby, One World Centre, Lower Parel, Mumbai",
        "locality": "Lower Parel, Mumbai", "locality_link": "https://www.zomato.com/mumbai/lower-parel-restaurants",
        "city": "Mumbai", "country": "India", "postcode": "400012", "latitude": 19.0070686, "longitude": 72.8335439}
    assert r["phones"] == ["+919702401818", "+919702411818"]
    assert r["chain"] is None
    assert {"name": "Wheelchair accessible", "is_available": True} in r["features"]
    assert [(m["name"], m["pages_count"]) for m in r["menus"]] == [("Bar", 3), ("Food", 18), ("Beverages", 1)]
    assert len(r["photos"]) == 9 and r["photos"][0]["uploaded_at"] == "2025-07-22" and r["has_more_photos"] is True
    assert r["photos"][0]["link"].startswith("https://b.zmtcdn.com/data/pictures/3/22036163/")
    assert [b["name"] for b in r["breadcrumbs"]][:3] == ["Home", "India", "Mumbai"]
    first = r["offers"][0]
    assert first["heading"] and first["title"] and "\n" not in first["title"]
    assert first["discount_percent"] == 20 and first["starts_at"].startswith("2026-12-10T")
    assert len(r["bank_offers"]) == 39 and r["bank_offers"][0]["voucher_code"] and r["bank_offers"][0]["terms"]


def test_restaurant_with_chain_and_similar():
    r = parsers.parse_restaurant(load("restaurant_19649639.json"))
    assert r["id"] == 19649639 and r["name"] == "Martand Misal"
    assert r["chain"] == {"outlets_count": 3, "link": "https://www.zomato.com/mumbai/restaurants/martand-misal"}
    assert r["rating"]["dining"] == {"rating": 4.1, "reviews_count": 45}
    assert r["rating"]["delivery"] == {"rating": 4.2, "reviews_count": 3494}
    assert r["people_say"][:2] == ["Fair Prices", "Awesome Spot to Hangout"]
    assert len(r["opening_hours"]["schedule"]) == 3
    assert len(r["similar_restaurants"]) == 5
    similar = r["similar_restaurants"][0]
    assert similar["id"] and similar["name"] and similar["latitude"] and similar["rating"]["overall"]


def test_restaurant_known_for_and_vanity_path():
    r = parsers.parse_restaurant(load("restaurant_47978.json"))
    assert r["id"] == 47978 and r["link"] == "https://www.zomato.com/SmokeHouseDeli-Pali"
    assert r["known_for"] == "An Exotic Selection Of Meats"
    assert r["popular_dishes"][:2] == ["Smart Omelette", "Sausage Stuffing"]
    assert r["safety_measures"] == ["Well Sanitized Kitchen", "Rider Hand Wash", "Daily Temp. Checks"]
    assert r["is_claimed"] is True
    assert r["cost"]["other"] == [{"text": "₹650 for a pint of beer (approx.)", "amount": 650}]
    assert r["cost"]["payment_methods"] == ["Cash and Cards accepted", "Digital payments accepted"]
    bank = [o for o in r["offers"] if o["type"] == "bank_offer"]
    assert bank and bank[0]["voucher_code"] == "WELCOMENEW250" and bank[0]["value"] == "FLAT ₹250 OFF"


def test_restaurant_sparse():
    r = parsers.parse_restaurant(load("restaurant_sparse_21803389.json"))
    snake_keys(r)
    assert r["id"] == 21803389
    assert r["cuisines"] == [] and r["photos"] == [] and r["menus"] == [] and r["offers"] == []
    assert r["rating"]["overall"] is None and r["rating"]["dining"] == {"rating": None, "reviews_count": 0}
    assert r["location"]["postcode"] is None
    assert r["cost"]["for_two"] == 2200 and r["cost"]["text"].endswith("with alcohol")
    assert r["phones"] == ["+912226400604"]


def test_restaurant_new_has_reviews_but_no_rating():
    r = parsers.parse_restaurant(load("restaurant_new_22967165.json"))
    assert r["rating"]["is_new"] is True and r["rating"]["overall"] is None
    assert r["rating"]["dining"] == {"rating": None, "reviews_count": 58}
    assert r["status"] == "Closed" and r["opening_hours"]["today"] == "Opens at 3pm"


def test_restaurant_delivery_kitchen():
    r = parsers.parse_restaurant(load("restaurant_delivery_only_20396362.json"))
    assert r["rating"]["dining"]["rating"] is None and r["rating"]["delivery"] == {"rating": 4.5, "reviews_count": 1484}
    assert r["chain"]["outlets_count"] == 120
    assert {"name": "No seating available", "is_available": False} in r["features"]


def test_restaurant_dubai():
    r = parsers.parse_restaurant(load("restaurant_dubai_21293257.json"))
    assert r["id"] == 21293257 and r["link"] == "https://www.zomato.com/dubai/lila-molino-al-quoz"
    assert r["cost"]["for_two"] == 200 and r["cost"]["currency"] == "AED"
    assert r["location"]["country"] == "UAE" and r["phones"] == ["+97143885600"]
    assert {"days": "Mon", "hours": "Closed"} in r["opening_hours"]["schedule"]


def test_restaurant_not_found_and_other_pages():
    assert parsers.parse_restaurant(load("restaurant_not_found.json")) is None
    assert parsers.parse_restaurant(load("page_not_found.json")) is None
    assert parsers.parse_restaurant(load("collection_insta_worthy.json")) is None
    assert parsers.parse_restaurant_brief(load("page_not_found.json")) is None
    assert parsers.parse_restaurant({}) is None


# ---- restaurants/search --------------------------------------------------------------

def test_search_dine_out():
    result = parsers.parse_search(load("search_dine_out.json"))
    rows = result["restaurants"]
    snake_keys(rows)
    assert len(rows) == 12 and result["total_count"] == 563 and result["has_more"] is True
    first = rows[0]
    assert first["id"] == 18357374 and first["name"] == "Veranda - Bandra"
    assert first["link"] == "https://www.zomato.com/mumbai/veranda-bandra-pali-hill-bandra-west"
    assert first["cost_for_two"] == 2200 and first["currency"] == "INR" and first["distance_km"] == 0.611
    assert first["rating"]["overall"] == 4.4 and first["rating"]["votes_count"] == 5833
    assert first["is_promoted"] is True and first["delivery"] is None
    assert first["locality"] == "Pali Hill, Bandra West, Mumbai"
    assert first["locality_link"] == "https://www.zomato.com/mumbai/pali-hill-bandra-west-restaurants"
    assert any(r["dining_offer"] and r["dining_offer"]["discount_percent"] for r in rows)
    assert "filterInfo" not in result["metadata"] and "postbackParams" in result["metadata"]


def test_search_delivery():
    result = parsers.parse_search(load("search_delivery.json"))
    rows = result["restaurants"]
    assert len(rows) == 12 and result["total_count"] == 1055
    row = next(r for r in rows if r["id"] == 46736)
    assert row["name"] == "Relax Fast Food" and row["link"] == "https://www.zomato.com/mumbai/relax-fast-food-wadala"
    assert row["cuisines"][:2] == ["Street Food", "Chinese"]
    assert row["cost_for_two"] == 300 and row["cost_for_one"] == 150 and row["distance_km"] == 0.557
    assert row["delivery"] == {"time": "25–30 min", "min_minutes": 25, "max_minutes": 30, "is_serviceable": True,
                               "has_online_ordering": True, "status": "Order Now",
                               "link": "https://www.zomato.com/mumbai/relax-fast-food-wadala/order"}
    assert row["offers"] == ["₹140 OFF"] and row["is_promoted"] is False
    assert row["rating"]["delivery"] == {"rating": 4.3, "reviews_count": 2939}
    assert "processed_chain_ids" in result["metadata"]["postbackParams"]


def test_search_empty_and_past_end():
    empty = parsers.parse_search(load("search_empty.json"))
    assert empty["restaurants"] == [] and empty["total_count"] == 0 and empty["has_more"] is False
    past = parsers.parse_search(load("search_past_end.json"))
    assert past["restaurants"] == [] and past["total_count"] == 562       # the site still says there is more
    assert parsers.parse_search({}) == {"restaurants": [], "total_count": 0, "has_more": False, "metadata": {}}


def test_place():
    block = parsers.location_block(load("list_page_bandra_west.json"))
    assert block["entityType"] == "zone" and block["deliverySubzoneId"] == 3329
    assert parsers.parse_place(block) == {"name": "Bandra West", "type": "zone", "city": "Mumbai", "country": "India",
                                          "latitude": 19.063655, "longitude": 72.83469, "has_delivery": True}
    delhi = parsers.parse_place(load("location_delhi.json")["locationDetails"])
    assert delhi["city"] == "Delhi NCR" and delhi["type"] == "subzone"
    assert parsers.parse_place(load("location_not_served.json")["locationDetails"]) is None
    assert parsers.location_block(load("page_not_found.json")) is not None      # a 404 page still names a place
    assert parsers.location_block({}) is None


# ---- restaurants/reviews -------------------------------------------------------------

def test_reviews_dining_page():
    payload = load("reviews_dining_page_60.json")
    page = parsers.parse_reviews(payload)
    snake_keys(page)
    assert (page["page"], page["total_pages"], page["total_count"]) == (60, 114, 568)
    assert [r["id"] for r in page["reviews"]] == [437598232, 437602201, 437789575, 437871848, 438076956]
    review = page["reviews"][3]
    assert review["rating"] == 2.0 and review["type"] == "dining" and review["experience"] == "dining"
    assert review["posted_ago"] == "8 months ago" and review["posted_at"] is None
    assert len(review["text"]) > 400 and "<br" not in review["text"]
    assert review["reviewer"]["id"] and review["reviewer"]["name"] and review["reviewer"]["link"].startswith("https://www.zomato.com/")
    assert parsers.parse_restaurant_brief(payload) == ONE8


def test_reviews_last_page_and_dates():
    page = parsers.parse_reviews(load("reviews_dining_last_page.json"))
    assert (page["page"], page["total_pages"], len(page["reviews"])) == (114, 114, 3)
    assert [r["posted_at"] for r in page["reviews"]] == ["2025-07-23", "2025-07-21", "2025-07-20"]
    assert all(r["posted_ago"] is None for r in page["reviews"])


def test_reviews_with_photos_and_replies():
    page = parsers.parse_reviews(load("reviews_popular.json"))
    assert (page["page"], page["total_pages"], page["total_count"]) == (1, 3, 13)
    review = page["reviews"][0]
    assert review["id"] == 488018682 and review["rating"] == 5.0 and review["rating_label"] == "Excellent"
    assert review["link"] == "https://www.zoma.to/OlyMZQk"
    assert len(review["photos"]) == 6 and review["photos"][0]["link"].endswith(".jpg")
    assert "\n\n" in review["text"] and "<br" not in review["text"]
    reply = review["owner_replies"][0]
    assert reply["id"] == 28574850 and reply["author_name"] == "One8 Commune - Lower Parel"
    assert reply["text"].startswith("Hello, thank you") and reply["posted_ago"] == "4 months ago"
    assert review["likes_count"] == 1 and review["comments_count"] == 1
    assert review["reviewer"] == {
        "id": 196637104, "name": "Prasad Karambale", "link": "https://www.zomato.com/users/prasad-karambale-196637104",
        "image": "https://b.zmtcdn.com/data/user_profile_pictures/160/03888e4fc564fbd5785ea5f442c4b160.jpg"}


def test_reviews_delivery_with_tag():
    payload = load("reviews_delivery.json")
    page = parsers.parse_reviews(payload)
    assert (page["total_pages"], page["total_count"], len(page["reviews"])) == (1, 2, 2)
    review = page["reviews"][0]
    assert review["type"] == "delivery" and review["rating"] == 1.0 and review["rating_label"] == "Horrible"
    assert review["tags"] == [{"name": "bad taste", "sentiment": "negative"}]
    assert parsers.parse_restaurant_brief(payload) is None      # reviews/loadMore carries the reviews alone


def test_reviews_none():
    page = parsers.parse_reviews(load("reviews_none.json"))
    assert page == {"reviews": [], "page": 1, "total_pages": 0, "total_count": 0}
    assert parsers.parse_reviews(load("page_not_found.json"))["reviews"] == []


# ---- restaurants/menu ----------------------------------------------------------------

def test_menu_images():
    menus = parsers.parse_menu(load("menu_22036163.json"))
    snake_keys(menus)
    assert [(m["name"], m["pages_count"], len(m["pages"])) for m in menus] == [("Bar", 3, 3), ("Food", 18, 18), ("Beverages", 1, 1)]
    page = menus[0]["pages"][0]
    assert page["image"].startswith("https://b.zmtcdn.com/data/menus/") and "?" not in page["image"]
    assert parsers.parse_menu(load("menu_none.json")) == []
    assert parsers.parse_menu({}) == []


def test_order_menu():
    order = parsers.parse_order_menu(load("order_19649639.json"))
    snake_keys(order)
    assert order["has_online_ordering"] is True and order["min_order_amount"] == 50 and order["currency"] == "INR"
    assert order["fssai_license"] == "Lic. No. 21521018000024" and order["are_prices_hidden"] is False
    assert order["items_count"] == 56 and len(order["menus"]) == 11
    assert order["menus"][0]["name"] == "For Fasting (upwas Items)"
    item = order["menus"][1]["sections"][0]["items"][0]
    assert item == {"id": "ctl_754753932", "name": "Caramel Custard", "description": None, "price": 50,
                    "min_price": 50, "max_price": 50, "is_veg": True, "dietary": ["veg"], "labels": [],
                    "image": "https://b.zmtcdn.com/data/dish_photos/ec6/7cc181ee053c9ca4d6162e2ccb41dec6.jpeg",
                    "rating": 3.82, "votes_count": 81, "is_available": True, "choice_groups": []}


def test_order_menu_with_choices():
    order = parsers.parse_order_menu(load("order_delivery_only_20396362.json.gz"))
    assert order["delivery_time"] == "25 min" and order["is_accepting_orders"] is True and order["items_count"] == 62
    items = [i for m in order["menus"] for s in m["sections"] for i in s["items"]]
    wings = next(i for i in items if i["name"] == "Tandoori Chicken Wings")
    assert wings["price"] == 249 and wings["min_price"] == 249 and wings["max_price"] == 449
    assert wings["is_veg"] is False and wings["labels"] == ["SPICY"]
    assert wings["description"].startswith("Tender and juicy chicken wings")
    size = wings["choice_groups"][0]
    assert size["name"] == "Size" and size["min_choices"] == 1 and size["max_choices"] == 1
    assert size["choices"][0]["name"] == "6 Pieces" and size["choices"][0]["price"] == 249 and size["choices"][0]["is_default"]
    assert any(g["name"] == "Make it a FEAST?" for i in items for g in i["choice_groups"])      # an add-on group shared by items


def test_order_menu_none():
    assert parsers.parse_order_menu(load("order_none.json")) is None
    assert parsers.parse_order_menu({}) is None


# ---- restaurants/photos --------------------------------------------------------------

def test_photos():
    payload = load("photos_page_2.json")
    page = parsers.parse_photos(payload)
    snake_keys(page)
    assert (page["page"], page["total_pages"], page["total_count"], len(page["photos"])) == (2, 2, 50, 20)
    assert page["counts"] == [{"category": "all", "count": 50}, {"category": "food", "count": 45},
                              {"category": "ambience", "count": 5}]
    photo = page["photos"][0]
    assert photo["id"] == "u_YqFtccGHXDjaSt" and photo["uploaded_at"] == "2025-10-26"
    assert photo["link"].endswith(".jpg") and "?" in photo["thumbnail"]
    assert photo["uploader"]["name"] and photo["uploader"]["link"].startswith("https://www.zomato.com/")
    assert parsers.parse_restaurant_brief(payload) == ONE8
    ambience = parsers.parse_photos(load("photos_ambience.json"))
    assert ambience["category"] == "ambience" and len(ambience["photos"]) == 5 and ambience["total_count"] == 5
    assert ambience["photos"][0]["uploader"]["link"] is None       # the site's own upload has no profile


def test_photos_none():
    assert parsers.parse_photos(load("photos_none.json")) == {
        "photos": [], "page": 1, "total_pages": 0, "total_count": 0, "category": None, "counts": []}


# ---- restaurants/suggestions ---------------------------------------------------------

def test_suggestions_dish_and_restaurants():
    rows = parsers.parse_suggestions(load("suggestions_biryani.json")["results"])
    snake_keys(rows)
    assert [(r["type"], r["id"]) for r in rows][:3] == [("dish", 30308), ("restaurant", 21308677), ("restaurant", 20396362)]
    assert rows[0]["name"] == "Biryani - Delivery" and rows[0]["restaurant"] is None
    zaza = rows[2]
    assert zaza["link"] == "https://www.zomato.com/mumbai/zaza-mughal-biryani-wadala"
    assert zaza["restaurant"]["chain_id"] == 19823079 and zaza["restaurant"]["rating"]["overall"] == 4.5
    assert zaza["restaurant"]["delivery"]["has_online_ordering"] is True
    assert "dining_offer" not in zaza["restaurant"]


def test_suggestions_chain_and_feature():
    rows = parsers.parse_suggestions(load("suggestions_mcdonalds.json")["results"])
    assert rows[0] == {"type": "chain", "id": 35079, "name": "McDonald's", "link": None, "group": None,
                       "image": None, "restaurant": None}
    assert [r["group"] for r in rows[1:4]] == ["chain_outlets"] * 3
    assert {r["group"] for r in rows[4:]} == {"similar"}
    pizza = parsers.parse_suggestions(load("suggestions_pizza.json")["results"])
    assert [(r["type"], r["id"], r["name"]) for r in pizza][:2] == [("dish", 68987, "Pizza - Delivery"),
                                                                    ("feature", 320, "Unlimited pizza")]
    assert len(pizza) == 7      # the dish is listed twice by the site, once here
    assert parsers.parse_suggestions(load("suggestions_none.json")["results"]) == []
    assert parsers.parse_suggestions(None) == []


# ---- collections ---------------------------------------------------------------------

def test_collections_list():
    rows = parsers.parse_collections(load("collections_mumbai.json"))
    snake_keys(rows)
    assert len(rows) == 22
    assert rows[0] == {"id": 71343, "name": "Insta-worthy spots", "places_count": 59,
                       "link": "https://www.zomato.com/mumbai/insta-worthy",
                       "image": "https://b.zmtcdn.com/data/collections/5cbe9bc87c9da2c6954772540d2e5db5_1730710015.png"}
    assert parsers.parse_collections(load("page_not_found.json")) == []


def test_collection_details():
    record = parsers.parse_collection(load("collection_insta_worthy.json"))
    snake_keys(record)
    assert record["id"] == 71343 and record["name"] == "Insta-worthy spots"
    assert record["link"] == "https://www.zomato.com/mumbai/insta-worthy" and record["share_link"] == "https://zoma.to/uc/3-YKkpe"
    assert record["description"].startswith("We've curated") and record["places_count"] == 59
    assert len(record["places"]) == 59 and {p["type"] for p in record["places"]} == {"restaurant", "chain"}
    place = record["places"][0]
    assert place["id"] == 22234881 and place["name"] == "Harajuku Tokyo Cafe"
    assert place["link"] == "https://www.zomato.com/mumbai/harajuku-tokyo-cafe-bandra-east"      # tracking params cut
    assert place["locality"] == "Bandra East, Mumbai" and place["rating"]["dining"] == {"rating": 4.4, "reviews_count": 2960}
    chain = next(p for p in record["places"] if p["type"] == "chain")
    assert "/restaurants/" in chain["link"]
    assert len(record["more_collections"]) == 21 and all(c["id"] != 71343 for c in record["more_collections"])
    assert parsers.parse_collection(load("restaurant_22036163.json")) is None
    assert parsers.parse_collection(load("page_not_found.json")) is None


# ---- locations and cities ------------------------------------------------------------

def test_locations():
    rows = parsers.parse_locations(load("locations_koramangala.json")["locationSuggestions"])
    snake_keys(rows)
    assert len(rows) == 22
    assert rows[0] == {"name": "Koramangala", "description": "Bangalore, India", "full_name": "Koramangala, Bangalore, India",
                       "type": "subzone", "latitude": 12.929415, "longitude": 77.626613, "zomato_id": 5005,
                       "google_place_id": None, "has_delivery": True}
    assert rows[1]["google_place_id"] == "ChIJdSJV1GMUrjsRU7uD2CJZDyI" and rows[1]["zomato_id"] is None
    assert parsers.parse_locations(load("locations_none.json")) == []
    assert parsers.parse_locations(None) == []


def test_cities():
    india = parsers.parse_country(load("country_india.json"))
    assert india["name"] == "India" and len(india["cities"]) == 85
    assert india["cities"][0] == {"name": "Agra", "slug": "agra", "link": "https://www.zomato.com/agra"}
    assert {"bangalore", "ncr", "mumbai"} <= {c["slug"] for c in india["cities"]}
    uae = parsers.parse_country(load("country_uae.json"))
    assert uae["name"] == "UAE" and [c["slug"] for c in uae["cities"]][:2] == ["abudhabi", "ajman"] and len(uae["cities"]) == 8
    delivery = parsers.parse_delivery_cities(load("delivery_cities.json"))
    assert len(delivery) == 1146 and delivery[0] == {"name": "Delhi NCR", "slug": "ncr", "link": "https://www.zomato.com/ncr"}
    assert parsers.parse_country({}) == {"name": None, "cities": []}
    assert parsers.parse_delivery_cities({}) == []
