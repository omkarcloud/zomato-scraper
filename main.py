"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from zomato import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # one restaurant in full: dining and delivery ratings, cost for two, cuisines, popular dishes, hours,
    # phones, address and coordinates, offers, photos and similar places (the Starbucks at the Taj, Mumbai)
    save("restaurants_details.json", run(schemas.RestaurantSchema, api.restaurants_details, restaurant='43397'))

    # what Zomato's search box suggests for a word: dishes (with the dish_id the search takes),
    # features and restaurants
    save("restaurants_suggestions.json", run(schemas.RestaurantsSuggestionsSchema, api.restaurants_suggestions, query='biryani', city='mumbai'))

    # the first page of Mumbai's dining-out list: 12 restaurants with ratings, cost for two, cuisines,
    # locality and distance, and the list's total
    save("restaurants_search.json", run(schemas.RestaurantsSearchSchema, api.restaurants_search, city='mumbai'))
