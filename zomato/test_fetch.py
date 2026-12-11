"""Offline tests for what zomato/fetch.py sends: no request leaves.

    python -m pytest zomato/test_fetch.py -q
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zomato import fetch  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def location():
    with open(os.path.join(FIXTURES, "list_page_bandra_west.json"), encoding="utf-8") as f:
        return json.load(f)["location"]


def test_location_params_are_the_whole_block():
    block = location()
    params = fetch.location_params(block)
    assert set(params) == set(block) - {"locationPrompt", "addressBlocker"}
    assert params["entityId"] == 2500 and params["entityType"] == "zone" and params["deliverySubzoneId"] == 3329
    assert params["o2Serviceable"] == "true" and params["fetchFromGoogle"] == "false"
    assert params["address_template"] == ""
    assert fetch.location_params(None) == {}


def test_search_body_carries_the_block_and_the_filters():
    body = json.loads(fetch.search_body(location(), "dineout", [{"filterType": "sort"}], None))
    assert body["context"] == "dineout" and body["entityId"] == 2500 and "locationPrompt" not in body
    assert json.loads(body["filters"]) == {"searchMetadata": {}, "dineoutAdsMetaData": {},
                                           "appliedFilter": [{"filterType": "sort"}], "urlParamsForAds": {}}


def test_the_city_cookie_is_india():
    assert fetch.INDIA_CITY_COOKIE == "fbcity=3"
