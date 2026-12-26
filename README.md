# 🚀 Zomato Scraper

Zomato Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Zomato data for free.

## ✨ What Can I Get?

- 🍽️ **273K+ restaurants across India and the UAE** — dining & delivery ratings, cost for two, cuisines, popular dishes, hours, phones, address & coordinates
- 💬 **Every review — 7,199 for a single Bangalore brewpub** — star rating, full text, date, photos, owner replies and the reviewer's profile
- 🧾 **Full menus with live prices — 133 items at the Starbucks by the Gateway of India** — sizes, add-ons, veg / non-veg tags and dish ratings, plus the menu's own page images
- 🔎 **Search like Zomato does** — 440 cuisines, 18 filters, 5 sort orders, curated collections and 1,146 delivery cities

## 🍽️ Example: A Full Zomato Restaurant

```json
{
  "id": 43397,
  "name": "Starbucks Coffee",
  "link": "https://www.zomato.com/mumbai/starbucks-coffee-colaba",
  "status": "Open now",
  "cuisines": ["Cafe", "Coffee", "Beverages"],
  "popular_dishes": ["Hazelnut Macchiato", "White Chocolate Mocha", "Frappuccino"],
  "people_say": ["Charging Ports", "Free Wifi", "Best Ambience"],
  "rating": {
    "overall": 4.6,
    "dining": { "rating": 4.6, "reviews_count": 1378 },
    "delivery": { "rating": 4.3, "reviews_count": 1316 }
  },
  "cost": { "for_two": 900, "currency": "INR", "text": "₹900 for two people (approx.)" },
  "opening_hours": { "today": "8am – 11pm (Today)", "schedule": [{ "days": "Mon-Sun", "hours": "8am – 11pm" }] },
  "location": {
    "address": "The Taj Mahal Palace & Tower, Ground Floor, Apollo Bunder, Near Gateway Of India, Colaba, Mumbai",
    "locality": "Colaba, Mumbai",
    "latitude": 18.9216072393,
    "longitude": 72.8324558213
  },
  "phones": ["18602660010"],
  "chain": { "outlets_count": 105, "link": "https://www.zomato.com/mumbai/restaurants/starbucks-coffee-1" },
  "offers": [{ "heading": "INSTANT OFFER", "title": "Flat 10% OFF", "subtitle": "on bill payments", "discount_percent": 10 }]
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Zomato Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/zomato-scraper
cd zomato-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

No browser and no proxy needed: Zomato answers your own connection, and the scraper reads the same JSON Zomato's own pages load.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/restaurants/details?restaurant=43397"
```

```json
{
  "id": 43397,
  "name": "Starbucks Coffee",
  "link": "https://www.zomato.com/mumbai/starbucks-coffee-colaba",
  "share_link": "https://zoma.to/r/43397",
  "status": "Open now",
  "cuisines": ["Cafe", "Coffee", "Beverages", "Fast Food", "Desserts"],
  "popular_dishes": ["Hazelnut Macchiato", "White Chocolate Mocha", "Frappuccino", "Hazelnut Frappe"],
  "rating": {
    "overall": 4.6,
    "dining": { "rating": 4.6, "reviews_count": 1378 },
    "delivery": { "rating": 4.3, "reviews_count": 1316 }
  },
  "cost": { "for_two": 900, "currency": "INR", "payment_methods": ["Cash and Cards accepted", "Digital payments accepted"] },
  "location": {
    "address": "The Taj Mahal Palace & Tower, Ground Floor, Apollo Bunder, Near Gateway Of India, Colaba, Mumbai",
    "city": "Mumbai",
    "country": "India"
  },
  "phones": ["18602660010"]
}
```

All 10 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

10 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Restaurant Details | `/restaurants/details` | The whole restaurant in one call: ratings, cost, hours, phones, offers |
| Restaurant Suggestions | `/restaurants/suggestions` | Dishes, features and restaurants for any word, like Zomato's search box |
| Search Restaurants | `/restaurants/search` | Any city's restaurants with 18 filters and 5 sort orders |
| Restaurant Reviews | `/restaurants/reviews` | Every review with rating, text, photos and owner replies |
| Restaurant Menu | `/restaurants/menu` | Every dish with its price, sizes and add-ons, plus menu images |
| Restaurant Photos | `/restaurants/photos` | Food and ambience photos with uploader and date |
| Collections / Collection Details | `/collections/list`, `/collections/details` | Zomato's curated lists of a city and every place in them |
| Location Suggestions | `/locations/suggestions` | Neighbourhoods, landmarks and addresses with their coordinates |
| Cities | `/cities/list` | Every Zomato city with its slug and delivery flag |

## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/zomato-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=zomato-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/zomato-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=zomato-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://zomato-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/restaurants/details",
    params={"restaurant": "43397"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Zomato Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/zomato-scraper-github-whatsapp)

[![Ask Us by Email about Zomato Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Zomato%20Scraper%20API&body=I%20need%20help%20using%20the%20Zomato%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/zomato-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/zomato-scraper)
