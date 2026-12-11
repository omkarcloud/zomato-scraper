"""Cache TTL per /zomato/* surface (cache.py, keyed on the validated params)."""
from datetime import timedelta

# restaurants/search pages: a list moves with opening hours, delivery reach and the promoted rows
SEARCH_CACHE = timedelta(minutes=20)
# a list page without a restaurant: the site now and then answers one by mistake (Shimla's first page, 2026-12-11),
# so it is kept for minutes, not for the list's own time
EMPTY_SEARCH_CACHE = timedelta(minutes=2)
# how long the cursor that opens the next page of a delivery list is trusted (it names a search the site keeps)
CURSOR_CACHE = timedelta(minutes=20)
# the location block of a city, a locality page or a point: ids of the site's own map, they do not move
PLACE_CACHE = timedelta(days=7)
# the restaurant record behind restaurants/details, and the id / link every other restaurant endpoint
# reads from it: its "Open now" status and today's offers change through the day
RESTAURANT_CACHE = timedelta(hours=1)
# restaurants/reviews pages: a busy restaurant gains a few reviews a day
REVIEWS_CACHE = timedelta(hours=3)
# restaurants/menu: menu images change rarely, order-menu prices and availability within a day
MENU_CACHE = timedelta(hours=3)
# restaurants/photos pages: new photos arrive at the front, a few a week
PHOTOS_CACHE = timedelta(hours=12)
# restaurants/suggestions: the suggestion index follows the catalog; delivery status in it moves by the hour
SUGGESTIONS_CACHE = timedelta(hours=1)
# collections/list and collections/details: curated by the site's editors, changed every few weeks
COLLECTIONS_CACHE = timedelta(hours=24)
# locations/suggestions: place names and coordinates
LOCATIONS_CACHE = timedelta(days=7)
# cities/list: the country pages and the delivery-cities page gain a city every few months
CITIES_CACHE = timedelta(days=7)
