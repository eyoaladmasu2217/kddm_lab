import random
import re
import time
import pandas as pd
import requests

BASE_URL = "https://jiji.com.et/api_web/v1/listing"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://jiji.com.et/",
}


def extract_sqm_from_amharic(text):
    """Fallback: grab square meters like '75 ካሬ' if 'Property size' is missing in attrs."""
    if not text:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)\s*ካሬ", text)
    return float(match.group(1)) if match else None


def extract_property_type(title):
    """Infer Condo vs Apartment vs House from the English title."""
    if not title:
        return "Other"
    t = title.lower()
    if "condo" in t:
        return "Condo"
    if "apartment" in t:
        return "Apartment"
    if "house" in t or "villa" in t:
        return "House"
    return "Other"


def scrape_jiji_addis(
    slug="houses-apartments-for-sale", max_pages=50, sort="new"
):
    rows = []

    for page in range(1, max_pages + 1):
        params = {
            "slug": slug,
            "region_slug": "addis-ababa",  # Keeps results inside Addis Ababa
            "page": page,
            "webp": "false",
            "sort": sort,  # "new" gives freshest 2026 listings without promoted duplicates
        }

        print(f"Fetching page {page}/{max_pages}...")
        resp = requests.get(BASE_URL, params=params, headers=HEADERS, timeout=15)

        if resp.status_code != 200:
            print(f"Stopped at page {page} (HTTP {resp.status_code})")
            break

        payload = resp.json()
        adverts = payload.get("adverts_list", {}).get("adverts", [])
        if not adverts:
            print("Reached end of listings.")
            break

        for ad in adverts:
            # 1. Parse structured attributes
            attrs = {a.get("name"): a.get("value") for a in ad.get("attrs", [])}
            details = ad.get("details", "") or ""
            title = ad.get("title", "") or ""

            # 2. Get area_sqm from attrs, or fall back to Amharic "ካሬ"
            area_sqm = attrs.get("Property size") or extract_sqm_from_amharic(
                details
            )

            # 3. Extract high-value Amharic features for your Ridge model
            has_digital_map = int(
                any(k in details for k in ["ዲጅታል ካርታ", "ደጅታል ካርታ", "ዲጂታል ካርታ"])
            )
            has_any_map = int("ካርታ" in details)
            is_debt_free = int(
                any(k in details for k in ["ዕዳ የዘጋ", "ዕዳ የሌለበት", "እዳ የዘጋ"])
            )
            has_borehole_water = int("የከርሰ ምድር ውሃ" in details)
            has_elevator = int("ሊፍት" in details)
            is_asphalt_road = int(any(k in details for k in ["አስፓልት", "አስፖልት"]))

            # 4. Extract micro-neighborhood from fb_view_content_data
            # e.g., "1bdrm Condo in ጀሞ - 1, Nifas Silk-Lafto for sale" -> "ጀሞ - 1"
            fb_name = ad.get("fb_view_content_data", {}).get(
                "content_name", ""
            )
            micro_area = None
            m = re.search(r"\bin\s+([^,]+),", fb_name)
            if m:
                micro_area = m.group(1).strip()

            rows.append({
                "jiji_id": ad.get("id"),
                "guid": ad.get("guid"),
                "title": title,
                "property_type": extract_property_type(title),
                "price_etb": ad.get("price_obj", {}).get("value"),
                "subcity": ad.get("region_name"),
                "micro_area": micro_area,
                "area_sqm": area_sqm,
                "bedrooms": attrs.get("Bedrooms"),
                "bathrooms": attrs.get("Bathrooms"),
                "furnishing": attrs.get("Furnishing"),
                "has_digital_map": has_digital_map,
                "has_any_map": has_any_map,
                "is_debt_free": is_debt_free,
                "has_borehole_water": has_borehole_water,
                "has_elevator": has_elevator,
                "is_asphalt_road": is_asphalt_road,
                "details_raw": details,
                "url": f"https://jiji.com.et{ad.get('url', '')}",
                "scraped_date": pd.Timestamp.today().strftime("%Y-%m-%d"),
            })

        # Polite random pause between requests
        time.sleep(random.uniform(1.8, 3.5))

    df = pd.DataFrame(rows).drop_duplicates(subset=["jiji_id"])
    return df


# Scrape 50 pages (~1,000 fresh Addis listings)
df_sales = scrape_jiji_addis(
    slug="houses-apartments-for-sale", max_pages=50, sort="new"
)
df_sales.to_csv("jiji_addis_sales_2026.csv", index=False)
print(f"Done! Saved {len(df_sales)} unique Addis Ababa listings.")
