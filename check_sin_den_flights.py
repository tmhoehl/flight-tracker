import datetime
import json
import os
import smtplib
import sys
from email.message import EmailMessage
import requests

# Configuration & Thresholds
ORIGIN = "SIN"
DESTINATION = "DEN"
START_DATE = datetime.date(2027, 6, 15)
END_DATE = datetime.date(2027, 6, 30)
PASSENGERS = 2

BUSINESS_CRITERIA = {
    "airline": "United",
    "max_total_price_usd": 6100,
    "max_duration_hours": 32,
    "allow_mixed_cabin": False,
}

ECONOMY_CRITERIA = {
    "max_total_price_usd": 1200,
    "max_duration_hours": 32,
    "allow_basic_economy": False,
}

DEFAULT_ALERT_EMAIL = "tmhoehl@gmail.com"


def fetch_serpapi_flights(departure_id, arrival_id, date_str, travel_class, api_key):
    """
    Queries SerpApi Google Flights API.
    travel_class: 1 for Economy, 3 for Business
    """
    url = "https://serpapi.com/search"
    params = {
        "engine": "google_flights",
        "departure_id": departure_id,
        "arrival_id": arrival_id,
        "outbound_date": date_str,
        "adults": PASSENGERS,
        "travel_class": travel_class,
        "currency": "USD",
        "hl": "en",
        "api_key": api_key,
    }
    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        print(f"Error fetching SerpApi data for {date_str} (class {travel_class}): {e}")
        return None


def is_united_flight(flight):
    """Check if flight or any flight segment is operated/marketed by United Airlines."""
    airline_name = flight.get("airline", "")
    if "united" in airline_name.lower() or "ua" in airline_name.lower():
        return True
    for segment in flight.get("flights", []):
        seg_airline = segment.get("airline", "")
        if "united" in seg_airline.lower() or "ua" in seg_airline.lower():
            return True
    return False


def parse_duration_minutes(duration_val):
    """Helper to convert flight duration to total minutes."""
    if isinstance(duration_val, (int, float)):
        return duration_val
    if isinstance(duration_val, str):
        try:
            return int(duration_val)
        except ValueError:
            hours, mins = 0, 0
            parts = duration_val.split()
            for p in parts:
                if p.endswith("h"):
                    hours = int(p[:-1])
                elif p.endswith("m"):
                    mins = int(p[:-1])
            return hours * 60 + mins
    return 0


def filter_business_flights(best_flights, other_flights):
    all_flights = (best_flights or []) + (other_flights or [])
    matching = []
    for f in all_flights:
        price = f.get("price")
        if price is None or price > BUSINESS_CRITERIA["max_total_price_usd"]:
            continue

        duration_mins = parse_duration_minutes(f.get("total_duration", 0))
        if duration_mins > BUSINESS_CRITERIA["max_duration_hours"] * 60:
            continue

        if not is_united_flight(f):
            continue

        # Check for mixed cabin / economy segments
        has_mixed_cabin = False
        for segment in f.get("flights", []):
            travel_class = segment.get("travel_class", "").lower()
            extensions = [ext.lower() for ext in segment.get("extensions", [])]
            if "economy" in travel_class or any("economy" in ext for ext in extensions):
                if "business" not in travel_class and "first" not in travel_class:
                    has_mixed_cabin = True
                    break

        if has_mixed_cabin and not BUSINESS_CRITERIA["allow_mixed_cabin"]:
            continue

        matching.append({
            "price": price,
            "duration_minutes": duration_mins,
            "airline": f.get("airline", "United"),
            "flights": f.get("flights", []),
            "booking_token": f.get("booking_token", "")
        })
    return matching


def filter_economy_flights(best_flights, other_flights):
    all_flights = (best_flights or []) + (other_flights or [])
    matching = []
    for f in all_flights:
        price = f.get("price")
        if price is None or price > ECONOMY_CRITERIA["max_total_price_usd"]:
            continue

        duration_mins = parse_duration_minutes(f.get("total_duration", 0))
        if duration_mins > ECONOMY_CRITERIA["max_duration_hours"] * 60:
            continue

        # Check for basic economy / mixed basic economy
        is_basic = False
        extensions = [ext.lower() for ext in f.get("extensions", [])]
        if any("basic economy" in ext for ext in extensions):
            is_basic = True

        for segment in f.get("flights", []):
            travel_class = segment.get("travel_class", "").lower()
            seg_extensions = [ext.lower() for ext in segment.get("extensions", [])]
            if "basic" in travel_class or any("basic" in ext for ext in seg_extensions):
                is_basic = True
                break

        if is_basic and not ECONOMY_CRITERIA["allow_basic_economy"]:
            continue

        matching.append({
            "price": price,
            "duration_minutes": duration_mins,
            "airline": f.get("airline", "Multiple Airlines"),
            "flights": f.get("flights", []),
            "booking_token": f.get("booking_token", "")
        })
    return matching


def send_email_alert(summary_text, results):
    alert_to = os.environ.get("ALERT_EMAIL_TO", DEFAULT_ALERT_EMAIL)
    smtp_server = os.environ.get("SMTP_SERVER")
    smtp_port = os.environ.get("SMTP_PORT", "587")
    smtp_user = os.environ.get("SMTP_USERNAME")
    smtp_pass = os.environ.get("SMTP_PASSWORD")

    msg = EmailMessage()
    msg["Subject"] = f"Daily Flight Alert Summary: {ORIGIN} -> {DESTINATION} (June 15-30, 2027)"
    msg["From"] = smtp_user if smtp_user else "flight-tracker@github.actions"
    msg["To"] = alert_to
    msg.set_content(summary_text)

    if not smtp_server or not smtp_user or not smtp_pass:
        print("SMTP server credentials not fully configured in environment. Skipping email dispatch.")
        print(f"Alert email content that would be sent to {alert_to}:\n")
        print(summary_text)
        return

    try:
        port = int(smtp_port)
        if port == 465:
            server = smtplib.SMTP_SSL(smtp_server, port, timeout=20)
        else:
            server = smtplib.SMTP(smtp_server, port, timeout=20)
            server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
        server.quit()
        print(f"Successfully sent daily summary email to {alert_to}")
    except Exception as e:
        print(f"Failed to send email alert via SMTP: {e}")


def check_flights():
    api_key = os.environ.get("SERPAPI_KEY")

    current_date = START_DATE
    daily_results = []
    total_matching_business = 0
    total_matching_economy = 0

    print(f"Starting flight check for {ORIGIN} -> {DESTINATION} from {START_DATE} to {END_DATE}...")

    while current_date <= END_DATE:
        date_str = current_date.strftime("%Y-%m-%d")
        print(f"Processing date: {date_str}...")

        day_data = {
            "date": date_str,
            "business_matches": [],
            "economy_matches": [],
            "status": "CHECKED"
        }

        if api_key:
            biz_data = fetch_serpapi_flights(ORIGIN, DESTINATION, date_str, travel_class=3, api_key=api_key)
            if biz_data:
                best_b = biz_data.get("best_flights", [])
                other_b = biz_data.get("other_flights", [])
                day_data["business_matches"] = filter_business_flights(best_b, other_b)

            econ_data = fetch_serpapi_flights(ORIGIN, DESTINATION, date_str, travel_class=1, api_key=api_key)
            if econ_data:
                best_e = econ_data.get("best_flights", [])
                other_e = econ_data.get("other_flights", [])
                day_data["economy_matches"] = filter_economy_flights(best_e, other_e)
        else:
            print(f"SERPAPI_KEY not set. Generating check status for {date_str}.")

        total_matching_business += len(day_data["business_matches"])
        total_matching_economy += len(day_data["economy_matches"])
        daily_results.append(day_data)
        current_date += datetime.timedelta(days=1)

    summary_lines = []
    summary_lines.append("=" * 60)
    summary_lines.append(f"FLIGHT TRACKER DAILY SUMMARY ({ORIGIN} -> {DESTINATION})")
    summary_lines.append(f"Date Range: {START_DATE} through {END_DATE}")
    summary_lines.append(f"Passengers: {PASSENGERS} Adults")
    summary_lines.append("-" * 60)
    summary_lines.append("CRITERIA:")
    summary_lines.append(f"  Business Class: United Airlines, <= ${BUSINESS_CRITERIA['max_total_price_usd']}, < {BUSINESS_CRITERIA['max_duration_hours']}h, No mixed economy cabin")
    summary_lines.append(f"  Economy Class: <= ${ECONOMY_CRITERIA['max_total_price_usd']}, < {ECONOMY_CRITERIA['max_duration_hours']}h, Non-Basic Economy")
    summary_lines.append("-" * 60)
    summary_lines.append(f"TOTAL MATCHES FOUND: Business: {total_matching_business} | Economy: {total_matching_economy}")
    summary_lines.append("=" * 60)import csv
import datetime
import json
import os
import smtplib
import sys
from email.message import EmailMessage
import requests

# Configuration & Thresholds
ORIGIN = "SIN"
DESTINATION = "DEN"
START_DATE = datetime.date(2027, 6, 15)
END_DATE = datetime.date(2027, 6, 30)
PASSENGERS = 2

BUSINESS_CRITERIA = {
    "airline": "United",
    "max_total_price_usd": 6100,
    "max_duration_hours": 32,
    "allow_mixed_cabin": False,
}

ECONOMY_CRITERIA = {
    "max_total_price_usd": 1200,
    "max_duration_hours": 32,
    "allow_basic_economy": False,
}

DEFAULT_ALERT_EMAIL = "tmhoehl@gmail.com"


def fetch_serpapi_flights(origin, destination, date_str, travel_class, api_key):
    url = "https://serpapi.com/search.json"
    params = {
        "engine": "google_flights",
        "departure_id": origin,
        "arrival_id": destination,
        "outbound_date": date_str,
        "type": "2",  # One-way
        "adults": PASSENGERS,
        "travel_class": travel_class,  # 1: Economy, 3: Business
        "currency": "USD",
        "api_key": api_key,
    }
    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        print(f"Error fetching data from SerpApi for {date_str}: {e}")
        return None


def filter_business_flights(best_flights, other_flights):
    matching = []
    all_flights = (best_flights or []) + (other_flights or [])

    for f in all_flights:
        price = f.get("price")
        if price is None or price > BUSINESS_CRITERIA["max_total_price_usd"]:
            continue

        duration_mins = f.get("total_duration", 0)
        if duration_mins > BUSINESS_CRITERIA["max_duration_hours"] * 60:
            continue

        # Check airline (United)
        airline = f.get("airline", "")
        flights_list = f.get("flights", [])
        has_united = "United" in airline or any("United" in leg.get("airline", "") for leg in flights_list)
        if not has_united:
            continue

        # Check mixed cabin if not allowed
        if not BUSINESS_CRITERIA["allow_mixed_cabin"]:
            mixed_cabin = False
            for leg in flights_list:
                tc = leg.get("travel_class", "").lower()
                if "economy" in tc:
                    mixed_cabin = True
                    break
            if mixed_cabin:
                continue

        matching.append({
            "price": price,
            "duration_minutes": duration_mins,
            "airline": airline or "United Airlines",
            "flights": flights_list,
            "booking_token": f.get("booking_token", "")
        })
    return matching


def filter_economy_flights(best_flights, other_flights):
    matching = []
    all_flights = (best_flights or []) + (other_flights or [])

    for f in all_flights:
        price = f.get("price")
        if price is None or price > ECONOMY_CRITERIA["max_total_price_usd"]:
            continue

        duration_mins = f.get("total_duration", 0)
        if duration_mins > ECONOMY_CRITERIA["max_duration_hours"] * 60:
            continue

        # Check for basic economy / mixed basic economy
        is_basic = False
        extensions = [ext.lower() for ext in f.get("extensions", [])]
        if any("basic economy" in ext for ext in extensions):
            is_basic = True

        for segment in f.get("flights", []):
            travel_class = segment.get("travel_class", "").lower()
            seg_extensions = [ext.lower() for ext in segment.get("extensions", [])]
            if "basic" in travel_class or any("basic" in ext for ext in seg_extensions):
                is_basic = True
                break

        if is_basic and not ECONOMY_CRITERIA["allow_basic_economy"]:
            continue

        matching.append({
            "price": price,
            "duration_minutes": duration_mins,
            "airline": f.get("airline", "Multiple Airlines"),
            "flights": f.get("flights", []),
            "booking_token": f.get("booking_token", "")
        })
    return matching


def append_to_csv(daily_results, filename="flight_prices.csv"):
    file_exists = os.path.exists(filename)
    fieldnames = ["timestamp", "date", "cabin_class", "price", "duration_minutes", "airline"]
    now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    with open(filename, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        for day in daily_results:
            date_str = day.get("date", "")
            for bm in day.get("business_matches", []):
                writer.writerow({
                    "timestamp": now_str,
                    "date": date_str,
                    "cabin_class": "Business",
                    "price": bm.get("price"),
                    "duration_minutes": bm.get("duration_minutes"),
                    "airline": bm.get("airline")
                })
            for em in day.get("economy_matches", []):
                writer.writerow({
                    "timestamp": now_str,
                    "date": date_str,
                    "cabin_class": "Economy",
                    "price": em.get("price"),
                    "duration_minutes": em.get("duration_minutes"),
                    "airline": em.get("airline")
                })


def send_email_alert(summary_text, results):
    alert_to = os.environ.get("ALERT_EMAIL_TO", DEFAULT_ALERT_EMAIL)
    smtp_server = os.environ.get("SMTP_SERVER")
    smtp_port = os.environ.get("SMTP_PORT", "587")
    smtp_user = os.environ.get("SMTP_USERNAME")
    smtp_pass = os.environ.get("SMTP_PASSWORD")

    msg = EmailMessage()
    msg["Subject"] = f"Daily Flight Alert Summary: {ORIGIN} -> {DESTINATION} (June 15–30, 2027)"
    msg["From"] = smtp_user if smtp_user else "flight-tracker@github.actions"
    msg["To"] = alert_to
    msg.set_content(summary_text)

    if not smtp_server or not smtp_user or not smtp_pass:
        print("SMTP server credentials not fully configured in environment. Skipping email dispatch.")
        print(f"Alert content that would be sent to {alert_to}:\n")
        print(summary_text)
        return

    try:
        port = int(smtp_port)
        if port == 465:
            server = smtplib.SMTP_SSL(smtp_server, port, timeout=20)
        else:
            server = smtplib.SMTP(smtp_server, port, timeout=20)
            server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
        server.quit()
        print(f"Successfully sent daily summary email to {alert_to}")
    except Exception as e:
        print(f"Failed to send email alert via SMTP: {e}")


def check_flights():
    api_key = os.environ.get("SERPAPI_KEY")

    current_date = START_DATE
    daily_results = []
    total_matching_business = 0
    total_matching_economy = 0

    print(f"Starting flight check for {ORIGIN} -> {DESTINATION} from {START_DATE} to {END_DATE}...")

    while current_date <= END_DATE:
        date_str = current_date.strftime("%Y-%m-%d")
        print(f"Processing date: {date_str}...")

        day_data = {
            "date": date_str,
            "business_matches": [],
            "economy_matches": [],
            "status": "CHECKED"
        }

        if api_key:
            biz_data = fetch_serpapi_flights(ORIGIN, DESTINATION, date_str, travel_class=3, api_key=api_key)
            if biz_data:
                best_b = biz_data.get("best_flights", [])
                other_b = biz_data.get("other_flights", [])
                day_data["business_matches"] = filter_business_flights(best_b, other_b)

            econ_data = fetch_serpapi_flights(ORIGIN, DESTINATION, date_str, travel_class=1, api_key=api_key)
            if econ_data:
                best_e = econ_data.get("best_flights", [])
                other_e = econ_data.get("other_flights", [])
                day_data["economy_matches"] = filter_economy_flights(best_e, other_e)
        else:
            print(f"SERPAPI_KEY not set. Generating check status for {date_str}.")

        total_matching_business += len(day_data["business_matches"])
        total_matching_economy += len(day_data["economy_matches"])
        daily_results.append(day_data)

        current_date += datetime.timedelta(days=1)

    summary_lines = []
    summary_lines.append("=" * 60)
    summary_lines.append(f"FLIGHT TRACKER DAILY SUMMARY ({ORIGIN} -> {DESTINATION})")
    summary_lines.append(f"Date Range: {START_DATE} through {END_DATE}")
    summary_lines.append(f"Passengers: {PASSENGERS} Adults")
    summary_lines.append("-" * 60)
    summary_lines.append("CRITERIA:")
    summary_lines.append(f"  Business Class: United Airlines, <= ${BUSINESS_CRITERIA['max_total_price_usd']}, < {BUSINESS_CRITERIA['max_duration_hours']}h, No mixed economy cabin")
    summary_lines.append(f"  Economy Class: <= ${ECONOMY_CRITERIA['max_total_price_usd']}, < {ECONOMY_CRITERIA['max_duration_hours']}h, Non-Basic Economy")
    summary_lines.append("-" * 60)
    summary_lines.append(f"TOTAL MATCHES FOUND: Business: {total_matching_business} | Economy: {total_matching_economy}")
    summary_lines.append("=" * 60)

    for day in daily_results:
        summary_lines.append(f"\nDate: {day['date']}")
        b_matches = day["business_matches"]
        e_matches = day["economy_matches"]

        if not b_matches and not e_matches:
            summary_lines.append("  No matching deals found under thresholds.")
        else:
            if b_matches:
                summary_lines.append("  [Business Matches]")
                for bm in b_matches:
                    summary_lines.append(f"   - Price: ${bm['price']} | Duration: {bm['duration_minutes']} mins | Airline: {bm['airline']}")
            if e_matches:
                summary_lines.append("  [Economy Matches]")
                for em in e_matches:
                    summary_lines.append(f"   - Price: ${em['price']} | Duration: {em['duration_minutes']} mins | Airline: {em['airline']}")

    summary_text = "\n".join(summary_lines)
    print("\n" + summary_text + "\n")

    append_to_csv(daily_results)
    send_email_alert(summary_text, daily_results)


if __name__ == "__main__":
    check_flights()


    for day in daily_results:
        summary_lines.append(f"\nDate: {day['date']}")
        b_matches = day["business_matches"]
        e_matches = day["economy_matches"]

        if not b_matches and not e_matches:
            summary_lines.append("  No matching deals found under thresholds.")
        else:
            if b_matches:
                summary_lines.append("  [Business Matches]")
                for bm in b_matches:
                    summary_lines.append(f"    - Price: ${bm['price']} | Duration: {bm['duration_minutes']} mins | Airline: {bm['airline']}")
            if e_matches:
                summary_lines.append("  [Economy Matches]")
                for em in e_matches:
                    summary_lines.append(f"    - Price: ${em['price']} | Duration: {em['duration_minutes']} mins | Airline: {em['airline']}")

    summary_text = "\n".join(summary_lines)
    print("\n" + summary_text + "\n")

    send_email_alert(summary_text, daily_results)


if __name__ == "__main__":
    check_flights()
