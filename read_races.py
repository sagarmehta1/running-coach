import openpyxl, os
path = r"C:\Users\Sagar\OneDrive\Desktop\NYRR2026_RaceCalendar.xlsx"
wb = openpyxl.load_workbook(path, data_only=True)
for sheet_name in wb.sheetnames:
    print(f"=== Sheet: {sheet_name} ===")
    ws = wb[sheet_name]
    for row in ws.iter_rows(values_only=True):
        # only print non-empty rows
        if any(c is not None and str(c).strip() for c in row):
            print(" | ".join(str(c) if c is not None else "" for c in row))
    print()
