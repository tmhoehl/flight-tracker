import csv
import datetime
import os
import smtplib
import ssl
from email.message import EmailMessage
import requests

DEFAULT_ALERT_EMAIL = "tmhoehl@gmail.com"
START_DATE = "2027-06-15"
END_DATE = "2027-06-25"


def get_serpapi_key():
    key = os.environ.get("SERPAPI_KEY")
    if not key:
        print("SERPAPI_KEY environment variable is not set. Exiting.")
        exit(1)
    return key


def get_dates_in_range(start_str, end_str):
    start = datetime.datetime.strptime(start_str, "%Y-%m-%d").date()
    end = datetime.datetime.strptime(end_str, "%Y-%m-%d").date()
    delta = (end - start).days
    return [(start + datetime.timedelta(days=i)).strftime("%Y-%m-%d") for i in range(delta + 1)]


def fetch_flights_for_date(departure_date, serpapi_key, travel_class_code):
    url = "https://serpapi.com/search.json"
    params = {
        "engine": "google_flights",
        "departure_id": "SIN",
        "arrival_id": "DEN",
        "outbound_date": departure_date,
        "type": "2",  # 2 = One way
        "currency": "USD",
        "travel_class": str(travel_class_code),
        "api_key": serpapi_key,
    }

    print(f"Fetching class {travel_class_code} flights for {departure_date}...")
    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
        return data.get("best_flights", []) + data.get("other_flights", [])
    except Exception as e:
        print(f"Error fetching data for {departure_date} class {travel_class_code}: {e}")
        return []


def parse_flight_data(flight_options, departure_date, travel_class_label):
    results = []
    for option in flight_options:
        price = option.get("price")
        flights = option.get("flights", [])
        if not flights:
            continue

        airline = flights[0].get("airline", "Unknown")
        flight_number = flights[0].get("flight_number", "N/A")
        departure_time = flights[0].get("departure_token") or flights[0].get("time", "N/A")
        arrival_time = (flights[-1].get("arrival_token") or {}).get("time", "N/A")
        total_duration = option.get("total_duration", "N/A")
        stops = len(flights) - 1

        results.append({
            "date": departure_date,
            "airline": airline,
            "flight_number": flight_number,
            "price_usd": price,
            "class": travel_class_label,
            "departure": departure_time,
            "arrival": arrival_time,
            "duration_min": total_duration,
            "stops": stops
        })
    return results


def append_to_csv(results, filename="flight_prices.csv"):
    file_exists = os.path.exists(filename)
    keys = ["date", "airline", "flight_number", "price_usd", "class", "departure", "arrival", "duration_min", "stops"]

    with open(filename, "a", newline="", encoding="utf-8") as output_file:
        dict_writer = csv.DictWriter(output_file, fieldnames=keys)
        if not file_exists:
            dict_writer.writeheader()
        dict_writer.writerows(results)
    print(f"Appended {len(results)} rows to {filename}.")


def format_summary(results):
    if not results:
        return "No flight data found for the specified date range."

    business_flights = [r for r in results if r.get("class") == "Business"]
    economy_flights = [r for r in results if r.get("class") == "Economy"]

    summary = f"Flight Search Results (SIN -> DEN)\nDates: {START_DATE} to {END_DATE}\n\n"

    valid_bus = [r for r in business_flights if r.get("price_usd") is not None]
    if valid_bus:
        min_bus = min(valid_bus, key=lambda x: x["price_usd"])
        summary += f"Lowest Business Class Price: ${min_bus['price_usd']} on {min_bus['date']} ({min_bus['airline']})\n"
    else:
        summary += "Lowest Business Class Price: N/A\n"

    valid_eco = [r for r in economy_flights if r.get("price_usd") is not None]
    if valid_eco:
        min_eco = min(valid_eco, key=lambda x: x["price_usd"])
        summary += f"Lowest Economy Class Price: ${min_eco['price_usd']} on {min_eco['date']} ({min_eco['airline']})\n"
    else:
        summary += "Lowest Economy Class Price: N/A\n"

    summary += f"\nTotal options logged: {len(results)}\n"
    return summary


def send_email_alert(summary_text, results):
    smtp_server = os.environ.get("SMTP_SERVER", "").strip() or "smtp.gmail.com"
    smtp_port_raw = os.environ.get("SMTP_PORT", "").strip()
    smtp_port = int(smtp_port_raw) if smtp_port_raw.isdigit() else 587
    smtp_username = (os.environ.get("SMTP_USERNAME") or os.environ.get("SENDER_EMAIL") or "").strip()
    smtp_password = (os.environ.get("SMTP_PASSWORD") or os.environ.get("SENDER_PASSWORD") or "").strip()
    recipient_email = (
        os.environ.get("ALERT_EMAIL_TO")
        or os.environ.get("RECIPIENT_EMAIL")
        or DEFAULT_ALERT_EMAIL
    ).strip()

    if not smtp_username or not smtp_password:
        print("SMTP credentials not configured. Skipping email alert.")
        return

    msg = EmailMessage()
    msg["Subject"] = f"Flight Tracker Update: SIN to DEN ({START_DATE} - {END_DATE})"
    msg["From"] = smtp_username
    msg["To"] = recipient_email
    msg.set_content(summary_text)

    context = ssl.create_default_context()

    try:
        if smtp_port == 465:
            try:
                with smtplib.SMTP_SSL(smtp_server, 465, timeout=20, context=context) as server:
                    server.login(smtp_username, smtp_password)
                    server.send_message(msg)
                print(f"Email alert sent successfully to {recipient_email}.")
                return
            except Exception as e:
                print(f"SMTP_SSL on port 465 failed ({e}), trying STARTTLS on port 587...")
                with smtplib.SMTP(smtp_server, 587, timeout=20) as server:
                    server.ehlo()
                    server.starttls(context=context)
                    server.ehlo()
                    server.login(smtp_username, smtp_password)
                    server.send_message(msg)
                print(f"Email alert sent successfully to {recipient_email} via STARTTLS.")
                return
        else:
            try:
                with smtplib.SMTP(smtp_server, smtp_port, timeout=20) as server:
                    server.ehlo()
                    server.starttls(context=context)
                    server.ehlo()
                    server.login(smtp_username, smtp_password)
                    server.send_message(msg)
                print(f"Email alert sent successfully to {recipient_email}.")
                return
            except Exception as e:
                print(f"STARTTLS on port {smtp_port} failed ({e}), trying SMTP_SSL on port 465...")
                with smtplib.SMTP_SSL(smtp_server, 465, timeout=20, context=context) as server:
                    server.login(smtp_username, smtp_password)
                    server.send_message(msg)
                print(f"Email alert sent successfully to {recipient_email} via SMTP_SSL.")
                return
    except Exception as e:
        print(f"Failed to send email alert: {e}")


def main():
    serpapi_key = get_serpapi_key()
    dates = get_dates_in_range(START_DATE, END_DATE)
    daily_results = []

    for d in dates:
        # Travel classes: 1 = Economy, 3 = Business
        bus_raw = fetch_flights_for_date(d, serpapi_key, 3)
        daily_results.extend(parse_flight_data(bus_raw, d, "Business"))

        eco_raw = fetch_flights_for_date(d, serpapi_key, 1)
        daily_results.extend(parse_flight_data(eco_raw, d, "Economy"))

    if daily_results:
        append_to_csv(daily_results)

    summary_text = format_summary(daily_results)
    print("\n--- SUMMARY ---")
    print(summary_text)

    send_email_alert(summary_text, daily_results)


if __name__ == "__main__":
    main()
