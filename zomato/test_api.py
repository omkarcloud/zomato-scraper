"""Offline tests for zomato/api.py: how a list is paged, what a page past
the end answers, and how an unknown record is told from an empty one. The
transport is replaced by the fixtures; nothing reaches the network.

    python -m pytest zomato/test_api.py -q
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zomato import api  # noqa: E402
from zomato.fetch import ZomatoNotFound  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
BANDRA = "/mumbai/bandra-west-restaurants"


def load(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No response cache, no kept cursors, and a list page for every city."""
    monkeypatch.setattr(api, "cached_call", lambda namespace, data, fn, ttl: fn(**data))
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None: load("list_page_bandra_west.json"))
    api._cursors.clear()


def search(**params):
    data = {"city": "mumbai", "latitude": None, "longitude": None, "type": "dine_out", "sort": "popularity",
            "min_rating": None, "min_cost": None, "max_cost": None, "cuisine": None, "dish_id": None,
            "features": None, "page": 1}
    data.update(params)
    return api.restaurants_search(**data)


def delivery_answer(number, more=True):
    """A delivery answer whose cursor names its page."""
    answer = load("search_delivery.json")
    meta = answer["sections"]["SECTION_SEARCH_META_INFO"]["searchMetaData"]
    meta["postbackParams"] = json.dumps({"page": number})
    meta["hasMore"] = more
    return answer


# ---- restaurants/search ------------------------------------------------------------

def test_dine_out_pages_by_offset(monkeypatch):
    seen = []

    def fetch_search(location, context, applied, metadata=None, referer=None):
        seen.append((context, metadata, referer, location["entityName"]))
        return load("search_dine_out.json")

    monkeypatch.setattr(api, "fetch_search", fetch_search)
    first = search(city=BANDRA)
    assert seen[-1] == ("dineout", None, "https://www.zomato.com" + BANDRA, "Bandra West")
    assert len(first["restaurants"]) == 12 and first["place"]["name"] == "Bandra West"
    assert first["pagination"] == {"page": 1, "items_per_page": 12, "total_pages": 42, "total_count": 563}
    assert first["filters"]["features"] == [] and first["sort"] == "popularity"
    search(city=BANDRA, page=11)
    assert json.loads(seen[-1][1]["postbackParams"])["solr_offset"] == 120 and seen[-1][1]["hasMore"] is True
    assert len(seen) == 2


def test_dine_out_past_the_rows_the_site_serves_is_an_empty_page(monkeypatch):
    calls = []
    monkeypatch.setattr(api, "fetch_search", lambda *a, **k: calls.append(a[3]) or load("search_dine_out.json"))
    past = search(city=BANDRA, page=43)
    assert past["restaurants"] == [] and calls == [None]       # one call, for the total
    assert past["pagination"]["total_pages"] == 42 and past["pagination"]["total_count"] == 563


def test_an_empty_answer_is_asked_once_more(monkeypatch):
    answers = [load("search_empty.json"), load("search_dine_out.json")]
    monkeypatch.setattr(api, "fetch_search", lambda *a, **k: answers.pop(0))
    page = search(city=BANDRA)
    assert len(page["restaurants"]) == 12 and page["pagination"]["total_count"] == 563 and answers == []


def test_an_empty_answer_is_kept_for_minutes_only():
    assert api._search_ttl({}, {"restaurants": []}) == api.ttl.EMPTY_SEARCH_CACHE
    assert api._search_ttl({}, {"restaurants": [{"id": 1}]}) == api.ttl.SEARCH_CACHE


def test_a_small_list_has_its_own_page_count(monkeypatch):
    monkeypatch.setattr(api, "fetch_search", lambda *a, **k: load("search_empty.json"))
    empty = search(city=BANDRA, cuisine="Abruzzese")
    assert empty["restaurants"] == [] and empty["pagination"]["total_pages"] == 0 and empty["pagination"]["total_count"] == 0


def test_delivery_walks_its_cursor_page_by_page(monkeypatch):
    opened = []

    def fetch_search(location, context, applied, metadata=None, referer=None):
        opened.append(json.loads(metadata["postbackParams"])["page"] if metadata else 0)
        return delivery_answer(opened[-1] + 1)

    monkeypatch.setattr(api, "fetch_search", fetch_search)
    first = search(type="delivery")
    assert opened == [0] and len(first["restaurants"]) == 12
    assert first["pagination"] == {"page": 1, "items_per_page": 12, "total_pages": None, "total_count": 1055, "has_next": True}
    search(type="delivery", page=2)
    search(type="delivery", page=3)
    assert opened == [0, 1, 2]              # each page opens with the cursor the page before it answered
    search(type="delivery", page=2, sort="rating")
    assert opened[-2:] == [0, 1]            # another list keeps its own cursors: its page 1 is read first


def test_delivery_cold_jump_is_refused(monkeypatch):
    monkeypatch.setattr(api, "fetch_search", lambda location, context, applied, metadata=None, referer=None:
                        delivery_answer((json.loads(metadata["postbackParams"])["page"] if metadata else 0) + 1))
    assert len(search(type="delivery", page=6)["restaurants"]) == 12       # five pages before it are walked
    api._cursors.clear()
    with pytest.raises(ValueError, match="pages in order"):
        search(type="delivery", page=8)


def test_delivery_ends_where_the_site_says(monkeypatch):
    monkeypatch.setattr(api, "fetch_search", lambda *a, **k: delivery_answer(1, more=False))
    last = search(type="delivery")
    assert last["pagination"]["has_next"] is False
    after = search(type="delivery", page=2)
    assert after["restaurants"] == [] and after["pagination"]["has_next"] is False


def test_unknown_city_and_unserved_point(monkeypatch):
    def missing(path, query=None):
        raise ZomatoNotFound("page not found")

    monkeypatch.setattr(api, "fetch_page", missing)
    with pytest.raises(ZomatoNotFound, match="city 'nosuchcity' not found"):
        search(city="nosuchcity")
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None: load("restaurant_dubai_21293257.json"))
    with pytest.raises(ZomatoNotFound, match="not a list page"):
        search(city="/dubai/lila-molino-al-quoz")
    monkeypatch.setattr(api, "fetch_location", lambda lat, lng: load("location_not_served.json")["locationDetails"])
    with pytest.raises(ZomatoNotFound, match="does not serve the point 48.8566, 2.3522"):
        search(city=None, latitude=48.8566, longitude=2.3522)


# ---- restaurants/details, reviews, menu, photos ------------------------------------

def test_details_by_id_and_by_link(monkeypatch):
    asked = []
    monkeypatch.setattr(api, "fetch_restaurant_info", lambda rid: asked.append(("id", rid)) or load("restaurant_22036163.json"))
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None: asked.append(("page", path)) or load("restaurant_dubai_21293257.json"))
    assert api.restaurants_details("22036163")["id"] == 22036163
    assert api.restaurants_details("/dubai/lila-molino-al-quoz")["id"] == 21293257
    assert asked == [("id", "22036163"), ("page", "/dubai/lila-molino-al-quoz/info")]


def test_details_unknown(monkeypatch):
    def missing(rid):
        raise ZomatoNotFound("restaurant 999999999 not found")

    monkeypatch.setattr(api, "fetch_restaurant_info", missing)
    with pytest.raises(ZomatoNotFound, match="restaurant 999999999 not found on Zomato"):
        api.restaurants_details("999999999")
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None: load("collection_insta_worthy.json"))
    with pytest.raises(ZomatoNotFound, match="https://www.zomato.com/mumbai/insta-worthy not found"):
        api.restaurants_details("/mumbai/insta-worthy")


def test_dining_reviews_read_the_page_and_empty_past_the_end(monkeypatch):
    asked = []
    monkeypatch.setattr(api, "fetch_restaurant_info", lambda rid: load("restaurant_22036163.json"))
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None: asked.append((path, query)) or load("reviews_dining_last_page.json"))
    last = api.restaurants_reviews(restaurant="22036163", type="dining", sort="oldest", page=114)
    assert asked == [("/mumbai/one8-commune-lower-parel-lower-parel/reviews", "page=114&sort=da&filter=reviews-dining")]
    assert len(last["reviews"]) == 3 and last["restaurant"]["id"] == 22036163
    assert last["pagination"] == {"page": 114, "items_per_page": 5, "total_pages": 114, "total_count": 568}
    past = api.restaurants_reviews(restaurant="/mumbai/one8-commune-lower-parel-lower-parel", type="dining", sort="newest", page=500)
    assert past["reviews"] == [] and past["pagination"]["total_pages"] == 114      # the site repeated its last page


def test_delivery_reviews_stop_at_the_signed_out_pages(monkeypatch):
    asked = []
    monkeypatch.setattr(api, "fetch_restaurant_info", lambda rid: load("restaurant_19649639.json"))
    monkeypatch.setattr(api, "fetch_reviews_page", lambda rid, kind, sort, page: asked.append((rid, kind, sort, page)) or load("reviews_delivery.json"))
    answer = api.restaurants_reviews(restaurant="19649639", type="delivery", sort="lowest", page=1)
    assert asked == [(19649639, "reviews-delivery", "ra", 1)]
    assert answer["restaurant"] == {"id": 19649639, "name": "Martand Misal", "link": "https://www.zomato.com/mumbai/martand-misal-dadar-west"}
    assert len(answer["reviews"]) == 2 and answer["pagination"]["total_pages"] == 1
    with pytest.raises(ValueError, match="up to page 5"):
        api.restaurants_reviews(restaurant="19649639", type="delivery", sort="newest", page=6)


def test_menu_reads_both_tabs(monkeypatch):
    pages = {"/mumbai/martand-misal-dadar-west/menu": "menu_22036163.json",
             "/mumbai/martand-misal-dadar-west/order": "order_19649639.json"}
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None: load(pages[path]))
    answer = api.restaurants_menu(restaurant="/mumbai/martand-misal-dadar-west")
    assert [m["name"] for m in answer["menus"]] == ["Bar", "Food", "Beverages"]
    assert answer["order_menu"]["items_count"] == 56 and answer["restaurant"]["id"] == 22036163
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None: load("menu_none.json"))
    nothing = api.restaurants_menu(restaurant="/mumbai/deep-bar-and-restaurant-bandra-talao-bandra-west")
    assert nothing["menus"] == [] and nothing["order_menu"] is None and nothing["restaurant"]["id"] == 21803389


def test_photos_past_the_end_and_a_page_that_is_no_restaurant(monkeypatch):
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None: load("photos_page_2.json"))
    page = api.restaurants_photos(restaurant="/mumbai/one8-commune-lower-parel-lower-parel", category="all", page=2)
    assert len(page["photos"]) == 20 and page["pagination"] == {"page": 2, "items_per_page": 30, "total_pages": 2, "total_count": 50}
    past = api.restaurants_photos(restaurant="/mumbai/one8-commune-lower-parel-lower-parel", category="all", page=9)
    assert past["photos"] == [] and past["pagination"]["total_count"] == 50
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None: load("collection_insta_worthy.json"))
    with pytest.raises(ZomatoNotFound, match="is not a restaurant page"):
        api.restaurants_photos(restaurant="/mumbai/insta-worthy", category="all", page=1)


# ---- collections, cities -----------------------------------------------------------

def test_collections_of_an_unknown_city_are_not_another_citys(monkeypatch):
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None: load("collections_mumbai.json"))
    assert api.collections_list(city="mumbai")["count"] == 22
    with pytest.raises(ZomatoNotFound, match="city 'nosuchcity' not found"):
        api.collections_list(city="nosuchcity")        # the site answered Mumbai's page for it


def test_collection_details_unknown(monkeypatch):
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None: load("restaurant_22036163.json"))
    with pytest.raises(ZomatoNotFound, match="collection https://www.zomato.com/mumbai/x not found"):
        api.collections_details(collection="/mumbai/x")


def test_cities_merge_the_country_page_and_the_delivery_list(monkeypatch):
    pages = {"/india": "country_india.json", "/uae": "country_uae.json", "/delivery-cities": "delivery_cities.json"}
    cookies = {}
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None, cookie=None: cookies.update({path: cookie}) or load(pages[path]))
    india = api.cities_list(country="india")
    assert cookies == {"/india": None, "/delivery-cities": "fbcity=3"}      # the list answers by the visitor's country
    assert india["country"] == "India" and india["count"] == 1146
    assert india["cities"][0] == {"name": "Agra", "slug": "agra", "link": "https://www.zomato.com/agra",
                                  "is_main_city": True, "has_delivery": True}
    assert sum(c["is_main_city"] for c in india["cities"]) == 85
    uae = api.cities_list(country="uae")
    assert uae["count"] == 8 and not any(c["has_delivery"] for c in uae["cities"])


def test_an_empty_delivery_list_is_an_error_not_an_answer(monkeypatch):
    empty = load("delivery_cities.json")
    empty["page_data"]["allO2Cities"] = []          # what an address outside India gets without the city cookie
    pages = {"/india": load("country_india.json"), "/delivery-cities": empty}
    monkeypatch.setattr(api, "fetch_page", lambda path, query=None, cookie=None: pages[path])
    with pytest.raises(api.ZomatoUpstreamError, match="listed no city"):
        api.cities_list(country="india")
