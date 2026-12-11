"""Marshmallow request schemas for every /zomato/* route.

ONE param per input (never a sibling `url` / `id` pair):

    restaurant   a restaurant id (22036163) OR a zomato.com restaurant link
    city         a Zomato city slug (mumbai, ncr, bangalore) OR a zomato.com
                 list link (a city, or a locality page of it)
    collection   a zomato.com collection link (or its path, mumbai/insta-worthy)

A place is `city`, or a point given as `latitude` + `longitude`. A value
the site would silently ignore (a sort or filter a list does not have) is
refused here with a message naming it.
"""
from marshmallow import ValidationError, fields, validate, validates_schema

from schema_fields import (BaseSchema, ChoiceField, CommaListField, PageField, PositiveInt, Price, QueryField,
                           RefField, StrippedString)
from zomato import refs

MAX_PAGE = 100                  # a delivery list ended on page 73 (2026-12-10); config.ZOMATO_DELIVERY_MAX_PAGE
MAX_REVIEWS_PAGE = 5000         # 5 reviews a page: 25,000 reviews of one restaurant
MAX_PHOTOS_PAGE = 2000          # 30 photos a page
MAX_QUERY = 80


class RestaurantRefField(RefField):
    resolver = staticmethod(refs.resolve_restaurant)


class CityRefField(RefField):
    resolver = staticmethod(refs.resolve_city)


class CollectionRefField(RefField):
    resolver = staticmethod(refs.resolve_collection)


class CuisineField(RefField):
    resolver = staticmethod(refs.resolve_cuisine)


class DefaultedChoice(ChoiceField):
    """A choice whose empty value means its default, as a missing one does
    (StrippedString hands back None for `?sort=`)."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None and isinstance(self.load_default, str):
            return self.load_default
        return value


class MinRatingField(StrippedString):
    """3.5, 4 or 4.5 -> "3.5" / "4.0" / "4.5" (the steps of the site's rating filter)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("load_default", None)
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None:
            return None
        try:
            text = f"{float(value):.1f}"
        except ValueError:
            text = None
        if text not in refs.MIN_RATINGS:
            raise ValidationError(f"Must be one of: {', '.join(refs.MIN_RATINGS)}.")
        return text


class Coordinate(fields.Float):
    """A latitude or a longitude in degrees."""

    def __init__(self, limit, **kwargs):
        kwargs.setdefault("load_default", None)
        kwargs.setdefault("validate", validate.Range(min=-limit, max=limit))
        super().__init__(**kwargs)


def _place(data, need=True):
    """`city`, or `latitude` with `longitude`: one of the two, never both."""
    has_point = data.get("latitude") is not None or data.get("longitude") is not None
    if has_point and (data.get("latitude") is None or data.get("longitude") is None):
        raise ValidationError("latitude and longitude go together.", "latitude" if data.get("latitude") is None else "longitude")
    if has_point and data.get("city"):
        raise ValidationError("Give a city or a point (latitude and longitude), not both.", "city")
    if need and not has_point and not data.get("city"):
        raise ValidationError("Give a city (mumbai) or a point (latitude and longitude).", "city")


_CITY = "a Zomato city slug (mumbai, ncr, bangalore: cities/list has every one) or a zomato.com list link, e.g. a locality page"
_LATITUDE = "latitude of a point to search around, with longitude, instead of city"
_LONGITUDE = "longitude of that point"
_TYPE = "which of Zomato's three lists: dine_out (default), delivery or nightlife"
_RESTAURANT = "restaurant id (22036163) or a zomato.com restaurant link"


class RestaurantsSearchSchema(BaseSchema):
    city = CityRefField(required=False, load_default=None, metadata={"description": _CITY})
    latitude = Coordinate(90, metadata={"description": _LATITUDE})
    longitude = Coordinate(180, metadata={"description": _LONGITUDE})
    type = DefaultedChoice(list(refs.SEARCH_TYPES), load_default=refs.DEFAULT_SEARCH_TYPE,
                           metadata={"description": _TYPE})
    sort = DefaultedChoice(list(refs.SORTS), load_default="popularity", metadata={
        "description": "popularity (default), rating, cost_low, cost_high or distance (distance: not for delivery)"})
    min_rating = MinRatingField(metadata={"description": "only restaurants rated at least 3.5, 4.0 or 4.5"})
    min_cost = Price(metadata={"description": "lowest cost for two, in the city's currency (dine_out and nightlife)"})
    max_cost = Price(metadata={"description": "highest cost for two, in the city's currency (dine_out and nightlife)"})
    cuisine = CuisineField(required=False, load_default=None, metadata={
        "description": "a cuisine as Zomato names it: North Indian, Chinese, Biryani, Pizza, Cafe..."})
    dish_id = PositiveInt(metadata={"description": "only restaurants serving a dish: the id of a dish from restaurants/suggestions"})
    features = CommaListField(allowed=list(refs.FEATURES), upper=False, max_items=len(refs.FEATURES), metadata={
        "description": "comma-separated filters: " + ", ".join(refs.FEATURES) + " (delivery takes pure_veg only)"})
    page = PageField(max_page=MAX_PAGE, metadata={"description": "page number, 12 restaurants a page"})

    @validates_schema
    def _check(self, data, **kwargs):
        _place(data)
        low, high = data.get("min_cost"), data.get("max_cost")
        if low is not None and high is not None and low > high:
            raise ValidationError("min_cost is above max_cost.", "min_cost")
        if data.get("type") != refs.DELIVERY:
            return
        if data.get("sort") not in refs.DELIVERY_SORTS:
            raise ValidationError(f"The delivery list has no {data['sort']} order. Use one of: "
                                  f"{', '.join(refs.DELIVERY_SORTS)}.", "sort")
        for name in ("min_cost", "max_cost"):
            if data.get(name) is not None:
                raise ValidationError("The delivery list has no cost filter (dine_out and nightlife have it); "
                                      "sort=cost_low orders it by cost.", name)
        extra = [f for f in data.get("features") or [] if f not in refs.DELIVERY_FEATURES]
        if extra:
            raise ValidationError(f"The delivery list takes only: {', '.join(refs.DELIVERY_FEATURES)} "
                                  f"(not {', '.join(extra)}).", "features")


class RestaurantSchema(BaseSchema):
    restaurant = RestaurantRefField(metadata={"description": _RESTAURANT})


class RestaurantReviewsSchema(RestaurantSchema):
    type = DefaultedChoice(list(refs.REVIEW_TYPES), load_default="dining", metadata={
        "description": "dining (default) or delivery reviews; Zomato shows signed-out visitors the first 5 pages of delivery reviews"})
    sort = DefaultedChoice(list(refs.REVIEW_SORTS), load_default="newest", metadata={
        "description": "newest (default), oldest, highest or lowest rated first"})
    page = PageField(max_page=MAX_REVIEWS_PAGE, metadata={"description": "page number, 5 reviews a page"})


class RestaurantPhotosSchema(RestaurantSchema):
    category = DefaultedChoice(list(refs.PHOTO_CATEGORIES), load_default="all", metadata={
        "description": "all (default), food or ambience"})
    page = PageField(max_page=MAX_PHOTOS_PAGE, metadata={"description": "page number, 30 photos a page"})


class RestaurantsSuggestionsSchema(BaseSchema):
    query = QueryField(max_length=MAX_QUERY, metadata={"description": "what is typed into Zomato's search box: a dish, a restaurant, a chain"})
    city = CityRefField(required=False, load_default=None, metadata={"description": _CITY})
    latitude = Coordinate(90, metadata={"description": _LATITUDE})
    longitude = Coordinate(180, metadata={"description": _LONGITUDE})
    # no `type`: the search box answers the same rows for delivery, dining out and nightlife
    # (biryani, chinese, pizza, starbucks compared on 2026-12-11)

    @validates_schema
    def _check(self, data, **kwargs):
        _place(data)


class CollectionsListSchema(BaseSchema):
    city = CityRefField(metadata={"description": "a Zomato city slug (mumbai, ncr, bangalore) or a zomato.com link of the city"})


class CollectionSchema(BaseSchema):
    collection = CollectionRefField(metadata={
        "description": "a zomato.com collection link (https://www.zomato.com/mumbai/insta-worthy) or its path; collections/list has them"})


class LocationsSuggestionsSchema(BaseSchema):
    query = QueryField(max_length=MAX_QUERY, metadata={"description": "a place name: a neighbourhood, a landmark, an address"})
    latitude = Coordinate(90, metadata={"description": "latitude of a point to rank the places around, with longitude"})
    longitude = Coordinate(180, metadata={"description": "longitude of that point"})

    @validates_schema
    def _check(self, data, **kwargs):
        _place(data, need=False)


class CitiesListSchema(BaseSchema):
    country = DefaultedChoice(list(refs.COUNTRIES), load_default="india", metadata={
        "description": "india (default) or uae"})
