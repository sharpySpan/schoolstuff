import ddlpy
from datetime import datetime, timedelta

locations = ddlpy.locations()
selected = locations.loc[
    locations.index.isin(['lobith.bovenrijn.haven']) &
    (locations['ProcesType'] == 'meting') &
    (locations['Grootheid.Code'] == 'WATHTE') &
    (locations['Groepering.Code'] == '') &
    (locations['Hoedanigheid.Code'] == 'NAP')
]

if len(selected) > 0:
    location_row = selected.iloc[0]
    end_date = datetime.now()
    start_date = end_date - timedelta(days=7)

    measurements = ddlpy.measurements(location_row, start_date=start_date, end_date=end_date)

    print('Last 5 values with timestamps:')
    for idx, row in measurements[['Meetwaarde.Waarde_Numeriek']].tail(5).iterrows():
        val = row["Meetwaarde.Waarde_Numeriek"]
        print(f'{idx}: {val}')

    print()
    print(f'Missing values: {measurements["Meetwaarde.Waarde_Numeriek"].isna().sum()}')
    print(f'Total rows: {len(measurements)}')
    print()
    print(f'Data types: {measurements["Meetwaarde.Waarde_Numeriek"].dtype}')
else:
    print("No stations found!")

