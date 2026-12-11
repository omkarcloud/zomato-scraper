"""Offline tests for the /zomato/* request schemas, the reference
resolvers and the search filters built from the validated params.

    python -m pytest zomato/test_schemas.py -q
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schema_fields import load_query  # noqa: E402
from zomato import api, refs, schemas  # noqa: E402

LINK = "https://www.zomato.com/mumbai/one8-commune-lower-parel-lower-parel"
PATH = "/mumbai/one8-commune-lower-parel-lower-parel"


def ok(schema, **query):
    data, error = load_query(schema, {k: str(v) for k, v in query.items()})
    assert error is None, error
    return data


def bad(schema, field, **query):
    data, error = load_query(schema, {k: str(v) for k, v in query.items()})
    assert data is None and field in error["errors"], error
    return " ".join(error["errors"][field])


# ---- refs --------------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("22036163", "22036163"),
    (" 22036163 ", "22036163"),
    ("0047978", "47978"),
    (LINK, PATH),
    (LINK + "/", PATH),
    (LINK + "/info", PATH),
    (LINK + "/reviews?page=2&sort=dd", PATH),
    (LINK + "/order#menu", PATH),
    ("http://zomato.com/mumbai/martand-misal-dadar-west/menu", "/mumbai/martand-misal-dadar-west"),
    ("www.zomato.com/mumbai/martand-misal-dadar-west/photos", "/mumbai/martand-misal-dadar-west"),
    ("//www.zomato.com/dubai/lila-molino-al-quoz", "/dubai/lila-molino-al-quoz"),
    ("https://www.zomato.com/hi/mumbai/martand-misal-dadar-west", "/mumbai/martand-misal-dadar-west"),
    ("https://www.zomato.com/SmokeHouseDeli-Pali/info", "/SmokeHouseDeli-Pali"),
    ("/mumbai/martand-misal-dadar-west/book", "/mumbai/martand-misal-dadar-west"),
    ("https://zoma.to/r/47978", "47978"),
    ("http://zoma.to/r/47978", "47978"),
    # a slug with a letter past ASCII (a place of collection_insta_worthy.json), as the site writes it and as a browser copies it
    ("https://www.zomato.com/mumbai/bağlami-bandra-kurla-complex", "/mumbai/bağlami-bandra-kurla-complex"),
    ("https://www.zomato.com/mumbai/ba%C4%9Flami-bandra-kurla-complex/info", "/mumbai/bağlami-bandra-kurla-complex"),
])
def test_resolve_restaurant(value, expected):
    assert refs.resolve_restaurant(value) == expected


@pytest.mark.parametrize("value", [
    "", "abc def", "one8 commune", "0", "https://www.swiggy.com/restaurants/x", "https://www.zomato.com/",
    "https://www.zomato.com/mumbai/delivery", "https://www.zomato.com/mumbai/restaurants",
    "https://www.zomato.com/users/priyanka-32673954", "https://www.zomato.com/a/b/c/d",
    "https://zoma.to/uc/3-YKkpe", "https://zoma.to/r/abc", "https://notzomato.com/mumbai/x",
])
def test_resolve_restaurant_rejects(value):
    with pytest.raises(ValueError, match="restaurant id"):
        refs.resolve_restaurant(value)


@pytest.mark.parametrize("value, expected", [
    ("mumbai", "mumbai"), (" Mumbai ", "mumbai"), ("ncr", "ncr"), ("Bengaluru", "bangalore"), ("delhi", "ncr"),
    ("New Delhi", "ncr"), ("abu dhabi", "abudhabi"), ("Ras Al Khaimah", "ras-al-khaimah"),
    ("https://www.zomato.com/mumbai", "mumbai"),
    ("https://www.zomato.com/mumbai/delivery", "mumbai"),
    ("https://www.zomato.com/mumbai/restaurants", "mumbai"),
    ("https://www.zomato.com/hi/mumbai/drinks-and-nightlife", "mumbai"),
    ("https://www.zomato.com/mumbai/bandra-west-restaurants", "/mumbai/bandra-west-restaurants"),
    ("zomato.com/mumbai/bandra-west-restaurants?category=1", "/mumbai/bandra-west-restaurants"),
    ("https://www.zomato.com/mumbai/restaurants/chinese", "/mumbai/restaurants/chinese"),
    ("/ncr/connaught-place-delhi-restaurants", "/ncr/connaught-place-delhi-restaurants"),
])
def test_resolve_city(value, expected):
    assert refs.resolve_city(value) == expected


@pytest.mark.parametrize("value", [
    "", "mum bai!", "https://www.yelp.com/mumbai", "users", "https://www.zomato.com/webroutes/getPage",
    "https://www.zomato.com/mumbai/one8-commune-lower-parel-lower-parel/info", "https://www.zomato.com/a/b/c/d",
    "https://zoma.to/r/47978",
])
def test_resolve_city_rejects(value):
    with pytest.raises(ValueError, match="city slug"):
        refs.resolve_city(value)


def test_city_helpers():
    assert refs.is_city_slug("mumbai") and not refs.is_city_slug("/mumbai/bandra-west-restaurants")
    assert refs.city_slug_of("/mumbai/bandra-west-restaurants") == "mumbai" and refs.city_slug_of("ncr") == "ncr"
    assert refs.list_path("mumbai", "delivery") == "/mumbai/delivery"
    assert refs.list_path("mumbai", "dine_out") == "/mumbai/restaurants"
    assert refs.list_path("ncr", "nightlife") == "/ncr/drinks-and-nightlife"


@pytest.mark.parametrize("value, expected", [
    ("https://www.zomato.com/mumbai/insta-worthy", "/mumbai/insta-worthy"),
    ("https://www.zomato.com/mumbai/insta-worthy?zrp_bid=0", "/mumbai/insta-worthy"),
    ("mumbai/best-bars-and-pubs", "/mumbai/best-bars-and-pubs"),
    ("/dubai/pizza-time/", "/dubai/pizza-time"),
    ("https://www.zomato.com/hi/mumbai/insta-worthy", "/mumbai/insta-worthy"),
])
def test_resolve_collection(value, expected):
    assert refs.resolve_collection(value) == expected


@pytest.mark.parametrize("value", [
    "", "insta-worthy", "https://www.zomato.com/mumbai", "https://www.zomato.com/mumbai/collections",
    "https://www.zomato.com/mumbai/delivery", "https://zoma.to/uc/3-YKkpe", "https://example.com/mumbai/insta-worthy",
    "https://www.zomato.com/mumbai/x/y",
])
def test_resolve_collection_rejects(value):
    with pytest.raises(ValueError, match="collection link"):
        refs.resolve_collection(value)


def test_resolve_cuisine():
    assert refs.resolve_cuisine("north indian") == "North Indian"
    assert refs.resolve_cuisine("  CHINESE ") == "Chinese"
    assert refs.resolve_cuisine("bánh mì") == "Bánh mì"
    assert refs.cuisine_id("Chinese") == 25 and refs.cuisine_id("Thai") == 95
    # the site writes three names with a space after them: they resolve like the rest
    assert refs.resolve_cuisine("teppanyaki") == "Teppanyaki" and refs.cuisine_id("Teppanyaki") == 981
    assert all(refs.cuisine_id(refs.resolve_cuisine(name)) == number for name, number in refs.CUISINES.items())
    assert len(refs.CUISINES) == 440
    with pytest.raises(ValueError, match="not a cuisine"):
        refs.resolve_cuisine("klingon")


def test_links():
    assert refs.site_link("/mumbai/x") == "https://www.zomato.com/mumbai/x"
    assert refs.site_link("mumbai/wadala-restaurants") == "https://www.zomato.com/mumbai/wadala-restaurants"
    assert refs.site_link("http://zoma.to/r/47978") == "https://zoma.to/r/47978"
    assert refs.site_link("https://www.zomato.com/mumbai/x?zrp_bid=0&zrp_pid=14") == "https://www.zomato.com/mumbai/x"
    assert refs.site_link("") is None and refs.site_link(None) is None
    assert refs.restaurant_link("/mumbai/x/order?contextual_menu_params=abc") == "https://www.zomato.com/mumbai/x"
    assert refs.restaurant_link("/mumbai/x/info") == "https://www.zomato.com/mumbai/x"
    assert refs.restaurant_link("/SmokeHouseDeli-Pali") == "https://www.zomato.com/SmokeHouseDeli-Pali"
    assert refs.link_path("https://www.zomato.com/mumbai/x/") == "/mumbai/x" and refs.link_path(None) == ""


# ---- restaurants/search ------------------------------------------------------------

def test_search_defaults():
    data = ok(schemas.RestaurantsSearchSchema, city="mumbai")
    assert data == {"city": "mumbai", "latitude": None, "longitude": None, "type": "dine_out", "sort": "popularity",
                    "min_rating": None, "min_cost": None, "max_cost": None, "cuisine": None, "dish_id": None,
                    "features": None, "page": 1}


def test_search_accepts():
    data = ok(schemas.RestaurantsSearchSchema, city="https://www.zomato.com/mumbai/bandra-west-restaurants",
              type="NIGHTLIFE", sort="Cost_High", min_rating="4", min_cost="500", max_cost="1500.5",
              cuisine="north indian", dish_id="30308", features="pure_veg, Open_Now,pure_veg", page="3")
    assert data["city"] == "/mumbai/bandra-west-restaurants" and data["type"] == "nightlife"
    assert data["sort"] == "cost_high" and data["min_rating"] == "4.0" and data["cuisine"] == "North Indian"
    assert data["min_cost"] == 500 and data["max_cost"] == 1500.5 and data["dish_id"] == 30308
    assert data["features"] == ["pure_veg", "open_now"] and data["page"] == 3
    point = ok(schemas.RestaurantsSearchSchema, latitude="28.6139", longitude="77.2090", type="delivery",
               sort="cost_low", features="pure_veg", min_rating="4.5")
    assert point["city"] is None and point["latitude"] == 28.6139 and point["longitude"] == 77.209
    assert ok(schemas.RestaurantsSearchSchema, city="mumbai", sort="", type="")["sort"] == "popularity"


@pytest.mark.parametrize("field, query, words", [
    ("city", {}, "Give a city"),
    ("city", {"city": "mumbai", "latitude": "19", "longitude": "72.8"}, "not both"),
    ("longitude", {"latitude": "19"}, "go together"),
    ("latitude", {"longitude": "72.8"}, "go together"),
    ("latitude", {"latitude": "91", "longitude": "72.8"}, ""),
    ("longitude", {"latitude": "19", "longitude": "181"}, ""),
    ("city", {"city": "https://www.yelp.com/mumbai"}, "city slug"),
    ("type", {"city": "mumbai", "type": "takeaway"}, "dine_out, nightlife"),
    ("sort", {"city": "mumbai", "sort": "newest"}, "popularity, rating, cost_low, cost_high, distance"),
    ("sort", {"city": "mumbai", "type": "delivery", "sort": "distance"}, "no distance order"),
    ("min_rating", {"city": "mumbai", "min_rating": "3"}, "3.5, 4.0, 4.5"),
    ("min_rating", {"city": "mumbai", "min_rating": "high"}, "3.5, 4.0, 4.5"),
    ("min_cost", {"city": "mumbai", "min_cost": "-1"}, ""),
    ("min_cost", {"city": "mumbai", "min_cost": "900", "max_cost": "500"}, "above max_cost"),
    ("max_cost", {"city": "mumbai", "type": "delivery", "max_cost": "500"}, "no cost filter"),
    ("cuisine", {"city": "mumbai", "cuisine": "klingon"}, "not a cuisine"),
    ("dish_id", {"city": "mumbai", "dish_id": "biryani"}, ""),
    ("features", {"city": "mumbai", "features": "rooftop"}, "not one of"),
    ("features", {"city": "mumbai", "type": "delivery", "features": "pure_veg,open_now"}, "takes only: pure_veg"),
    ("page", {"city": "mumbai", "page": "0"}, ""),
    ("page", {"city": "mumbai", "page": "101"}, ""),
    ("limit", {"city": "mumbai", "limit": "5"}, "Unknown"),
])
def test_search_rejects(field, query, words):
    assert words in bad(schemas.RestaurantsSearchSchema, field, **query)


def _filters(**query):
    applied = api._applied_filters(ok(schemas.RestaurantsSearchSchema, **query))
    return [(f["filterType"], f["filterValue"], json.loads(f["postKey"])) for f in applied]


def test_applied_filters_dine_out():
    assert _filters(city="mumbai") == [
        ("category_sheet", "go_out_home", {"category_context": "go_out_home"}),
        ("context", "dineout_home", {"context": "dineout_home"})]
    full = _filters(city="mumbai", sort="cost_low", min_rating="4", min_cost="500", max_cost="1500", cuisine="thai",
                    dish_id="30308", features="offers,serves_alcohol,fine_dining")
    assert full[2:] == [
        ("sort", "cost_asc", {"sort": "cost_asc"}),
        ("rating_range", "4.0-5.0", {"rating": [4, 5]}),
        ("cft", "500-1500", {"cft": [500, 1500]}),
        ("cuisine_id", "95", {"cuisine_id": [95]}),
        ("universal_dish_id", "30308", {"universal_dish_ids": ["30308"]}),
        ("dining_payment_enabled_flag", "true", {"dining_payment_enabled_flag": True}),
        ("valid_filters", "bar", {"valid_filters": ["bar"]}),
        ("establishment_id", "18", {"establishment_id": [18]})]
    applied = api._applied_filters(ok(schemas.RestaurantsSearchSchema, city="mumbai", features="offers"))
    assert applied[0]["isHidden"] is True and applied[0]["isApplied"] is True and applied[0]["postKey"] == '{"category_context":"go_out_home"}'
    assert applied[-1]["additionalParam"] == "WALK_IN"
    assert _filters(city="mumbai", min_cost="2000")[-1] == ("cft", "2000-500000", {"cft": [2000, 500000]})
    assert _filters(city="mumbai", max_cost="300")[-1] == ("cft", "0-300", {"cft": [0, 300]})
    assert _filters(city="mumbai", type="nightlife")[1] == ("context", "nightlife_home", {"context": "nightlife_home"})


def test_applied_filters_delivery():
    assert _filters(city="mumbai", type="delivery", sort="rating", min_rating="4.5", features="pure_veg") == [
        ("category_sheet", "delivery_home", {"category_context": "delivery_home"}),
        ("sort", "rating_desc", {"sort": "rating_desc"}),
        ("rating", "4.5", {"rating": [4.5, 5]}),
        ("meta_filter", "100354", {"meta_filter": 100354})]


def test_offset_metadata():
    meta = api._offset_metadata(120, 11)
    assert meta["hasMore"] is True
    assert json.loads(meta["postbackParams"]) == {"solr_offset": 120, "page": 10, "total_restaurants_shown": 120,
                                                  "total_results_shown": 120}


# ---- the other routes --------------------------------------------------------------

def test_restaurant_schema():
    assert ok(schemas.RestaurantSchema, restaurant=LINK + "/info") == {"restaurant": PATH}
    assert ok(schemas.RestaurantSchema, restaurant="22036163") == {"restaurant": "22036163"}
    assert "restaurant id" in bad(schemas.RestaurantSchema, "restaurant", restaurant="abc def")
    assert "Missing" in bad(schemas.RestaurantSchema, "restaurant")


def test_reviews_schema():
    assert ok(schemas.RestaurantReviewsSchema, restaurant="22036163") == {
        "restaurant": "22036163", "type": "dining", "sort": "newest", "page": 1}
    data = ok(schemas.RestaurantReviewsSchema, restaurant=LINK, type="Delivery", sort="LOWEST", page="5")
    assert data == {"restaurant": PATH, "type": "delivery", "sort": "lowest", "page": 5}
    assert "newest, oldest, highest, lowest" in bad(schemas.RestaurantReviewsSchema, "sort", restaurant="1", sort="helpful")
    assert "dining, delivery" in bad(schemas.RestaurantReviewsSchema, "type", restaurant="1", type="takeaway")
    bad(schemas.RestaurantReviewsSchema, "page", restaurant="1", page="0")


def test_photos_schema():
    assert ok(schemas.RestaurantPhotosSchema, restaurant="22036163") == {"restaurant": "22036163", "category": "all", "page": 1}
    assert ok(schemas.RestaurantPhotosSchema, restaurant="22036163", category="Food", page="2")["category"] == "food"
    assert "all, food, ambience" in bad(schemas.RestaurantPhotosSchema, "category", restaurant="1", category="drinks")


def test_suggestions_schema():
    data = ok(schemas.RestaurantsSuggestionsSchema, query=" biryani ", city="mumbai")
    assert data == {"query": "biryani", "city": "mumbai", "latitude": None, "longitude": None}
    assert ok(schemas.RestaurantsSuggestionsSchema, query="pizza", latitude="12.93", longitude="77.62")["latitude"] == 12.93
    assert "Unknown" in bad(schemas.RestaurantsSuggestionsSchema, "type", query="pizza", city="mumbai", type="delivery")
    assert "Give a city" in bad(schemas.RestaurantsSuggestionsSchema, "city", query="pizza")
    bad(schemas.RestaurantsSuggestionsSchema, "query", city="mumbai")
    bad(schemas.RestaurantsSuggestionsSchema, "query", city="mumbai", query="x" * 81)


def test_collections_schemas():
    assert ok(schemas.CollectionsListSchema, city="https://www.zomato.com/dubai") == {"city": "dubai"}
    bad(schemas.CollectionsListSchema, "city")
    assert ok(schemas.CollectionSchema, collection="mumbai/insta-worthy") == {"collection": "/mumbai/insta-worthy"}
    assert "collection link" in bad(schemas.CollectionSchema, "collection", collection="insta-worthy")


def test_locations_and_cities_schemas():
    assert ok(schemas.LocationsSuggestionsSchema, query="koramangala") == {"query": "koramangala", "latitude": None, "longitude": None}
    assert ok(schemas.LocationsSuggestionsSchema, query="cp", latitude="28.6", longitude="77.2")["latitude"] == 28.6
    assert "go together" in bad(schemas.LocationsSuggestionsSchema, "longitude", query="cp", latitude="28.6")
    assert ok(schemas.CitiesListSchema) == {"country": "india"}
    assert ok(schemas.CitiesListSchema, country="UAE") == {"country": "uae"}
    assert "india, uae" in bad(schemas.CitiesListSchema, "country", country="france")


def test_every_field_is_described():
    for name in dir(schemas):
        schema = getattr(schemas, name)
        if isinstance(schema, type) and issubclass(schema, schemas.BaseSchema) and schema is not schemas.BaseSchema:
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name}"
