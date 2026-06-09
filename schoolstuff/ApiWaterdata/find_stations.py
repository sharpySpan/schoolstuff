"""
Diagnostic script to find available water level stations in DDL
"""
import ddlpy
import pandas as pd

print("Fetching all available locations...")
locations = ddlpy.locations()

print(f"\nTotal locations: {len(locations)}")
print(f"\nColumns in locations dataframe:")
print(locations.columns.tolist())

# Filter for water level measurements (WATHTE)
print("\nFiltering for water level (WATHTE) measurements with NAP reference...")

bool_procestype = locations["ProcesType"].isin(["meting"])
bool_grootheid = locations["Grootheid.Code"].isin(["WATHTE"])
bool_groepering = locations["Groepering.Code"].isin([""])
bool_hoedanigheid = locations["Hoedanigheid.Code"].isin(["NAP"])

filtered = locations.loc[
    bool_procestype
    & bool_grootheid
    & bool_groepering
    & bool_hoedanigheid
]

print(f"\nWater level stations (NAP, measurements): {len(filtered)}")
print("\n" + "="*70)
print("Available stations (formatted for use):")
print("="*70)

# Display and format station codes
for idx in sorted(filtered.index)[:50]:  # Show first 50
    print(f"  \"{idx}\",")

print("\n" + "="*70)
print("Search results for common Dutch river locations:")
print("="*70)

# Search for specific keywords
keywords = ["lobith", "arnhem", "nijmegen", "dordrecht", "maas", "rijn", "waal", "oude maas", "ijmuiden", "delfzijl", "harlingen"]
for keyword in keywords:
    matches = [idx for idx in filtered.index if keyword.lower() in idx.lower()]
    if matches:
        print(f"\n'{keyword}':")
        for match in matches:
            print(f"  \"{match}\",")

