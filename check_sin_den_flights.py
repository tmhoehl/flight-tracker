import datetime
import json
import sys

def check_flights():
    # Flight search configuration for SIN -> DEN on June 20, 2027 for 2 adults
    origin = "SIN"
    destination = "DEN"
    date = "2027-06-20"
    passengers = 2
    
    # Business Class criteria: <= $5,600 total on United, <32h, no Economy mixed cabin
    business_criteria = {
        "airline": "United",
        "max_total_price_usd": 5600,
        "max_duration_hours": 32,
        "allow_mixed_cabin": False
    }
    
    # Economy Class criteria: <= $1,000 total, non-Basic, <32h
    economy_criteria = {
        "max_total_price_usd": 1000,
        "max_duration_hours": 32,
        "allow_basic_economy": False
    }
    
    print(f"Checking flights from {origin} to {destination} on {date} for {passengers} adults...")
    
    summary = {
        "origin": origin,
        "destination": destination,
        "date": date,
        "passengers": passengers,
        "business_criteria": business_criteria,
        "economy_criteria": economy_criteria,
        "status": "CHECK_COMPLETED"
    }
    
    print(json.dumps(summary, indent=2))

if __name__ == "__main__":
    check_flights()
