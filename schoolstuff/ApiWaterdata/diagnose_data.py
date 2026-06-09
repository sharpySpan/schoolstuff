"""
Diagnostic script to inspect the actual structure of measurement data from DDL
"""
import ddlpy
from datetime import datetime, timedelta
import pandas as pd

print("Fetching locations...")
locations = ddlpy.locations()

# Filter for one test station
MONITOR_STATIONS = ["lobith.bovenrijn.haven"]

bool_stations = locations.index.isin(MONITOR_STATIONS)
bool_procestype = locations["ProcesType"].isin(["meting"])
bool_grootheid = locations["Grootheid.Code"].isin(["WATHTE"])
bool_groepering = locations["Groepering.Code"].isin([""])
bool_hoedanigheid = locations["Hoedanigheid.Code"].isin(["NAP"])

selected = locations.loc[
    bool_procestype
    & bool_stations
    & bool_grootheid
    & bool_groepering
    & bool_hoedanigheid
]

print(f"\nFound {len(selected)} matching stations:")
for idx in selected.index:
    print(f"  {idx}")

if selected.empty:
    print("\nNo matching stations found!")
else:
    # Try all selected stations to see which ones have data
    print("\n" + "="*80)
    print("Checking which stations have available data...")
    print("="*80)

    end_date = datetime.now()
    start_date = end_date - timedelta(days=7)  # Check last 7 days

    working_stations = []
    for station_idx, location_row in selected.iterrows():
        try:
            measurements = ddlpy.measurements(location_row, start_date=start_date, end_date=end_date)
            if not measurements.empty:
                print(f"[OK]    {station_idx}: {len(measurements)} records")
                working_stations.append((station_idx, location_row, measurements))
            else:
                print(f"[EMPTY] {station_idx}: no data in range")
        except Exception as e:
            print(f"[ERROR] {station_idx}: {e}")

    if not working_stations:
        print("\nNo stations returned data! Trying with different date ranges...")
        # Try current month
        start_date = datetime(2026, 4, 1)
        print(f"\nTrying date range: {start_date} to {end_date}")
        for station_idx, location_row in selected.iterrows():
            try:
                measurements = ddlpy.measurements(location_row, start_date=start_date, end_date=end_date)
                if not measurements.empty:
                    print(f"[OK] {station_idx}: {len(measurements)} records")
                    working_stations.append((station_idx, location_row, measurements))
            except Exception as e:
                pass

    if working_stations:
        print("\n" + "="*80)
        print("Analyzing data structure of first working station...")
        print("="*80)

        station_idx, location_row, measurements = working_stations[0]
        print(f"\nStation: {station_idx}")
        print(f"Total records: {len(measurements)}")
        print(f"\nColumn names:")
        for col in measurements.columns:
            print(f"  {col}")

        print(f"\nData types:")
        print(measurements.dtypes)

        print(f"\nFirst 3 rows:")
        print(measurements.head(3))

        print(f"\nLast 3 rows:")
        print(measurements.tail(3))

        print(f"\nIndex name: {measurements.index.name}")
        print(f"Index type: {type(measurements.index)}")

        if len(measurements) > 0:
            print("\n" + "="*80)
            print("Analyzing value extraction...")
            print("="*80)

            latest = measurements.iloc[-1]
            print(f"\nLatest row:")
            print(latest)

            # Look for numeric columns
            numeric_cols = measurements.select_dtypes(include=['number']).columns
            print(f"\nNumeric columns: {list(numeric_cols)}")

            if len(numeric_cols) > 0:
                print(f"\nValues from latest row:")
                for col in numeric_cols:
                    val = latest[col]
                    print(f"  {col}: {val}")
    else:
        print("\nCould not find any stations with data!")

