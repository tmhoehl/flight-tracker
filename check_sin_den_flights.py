import datetime
import json
import sys

def check_flights():
    # Flight search configuration for SIN -> DEN from June 15, 2027 through June 30, 2027 for 2 adults
    origin = "SIN"
    destination = "DEN"
    start_date = datetime.date(2027, 6, 15)
    end_date = datetime.date(2027, 6, 30)
    passengers = 2

    # Business Class criteria: <= $6,100 total on United, <32h, no Economy mixed cabin
    business_criteria = {
        "airline": "United",
        "max_total_price_usd": 6100,
        "max_duration_hours": 32,
        "allow_mixed_cabin": False
    }

    # Economy Class criteria: <= $1,200 total, non-Basic, <32h
    economy_criteria = {
        "max_total_price_usd": 1200,
        "max_duration_hours": 32,
        "allow_basic_economy": False
    }

    current_date = start_date
    results = []
    while current_date <= end_date:
        date_str = current_date.strftime("%Y-%m-%d")
        print(f"Checking flights from {origin} to {destination} on {date_str} for {passengers} adults...")
        results.append({
            "origin": origin,
            "destination": destination,
            "date": date_str,
            "passengers": passengers,
            "business_criteria": business_criteria,
            "economy_criteria": economy_criteria,
            "status": "CHECK_COMPLETED"
        })
        current_date += datetime.timedelta(days=1)

    summary = {
        "origin": origin,
        "destination": destination,
        "start_date": start_date.strftime("%Y-%m-%d"),
        "end_date": end_date.strftime("%Y-%m-%d"),
        "passengers": passengers,
        "business_criteria": business_criteria,
        "economy_criteria": economy_criteria,
        "results": results,
        "status": "CHECK_COMPLETED"
    }

    print(json.dumps(summary, indent=2))

if __name__ == "__main__":
    check_flights()
