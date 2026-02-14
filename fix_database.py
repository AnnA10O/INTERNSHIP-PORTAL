#!/usr/bin/env python3
"""
Script to fix database migration and ensure internships are loaded
"""
import csv
import os
import sys
from app import Internship, db, INTERNSHIPS_CSV

CSV_FILE = 'internships.csv'

def clean_csv():
    seen = set()
    rows = []
    deleted = 0
    header = None
    with open(CSV_FILE, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames
        for row in reader:
            k = (row.get('company','').strip().lower(), row.get('title','').strip().lower())
            if k not in seen:
                rows.append(row)
                seen.add(k)
            else:
                deleted += 1
    with open(CSV_FILE, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=header)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
    return deleted

def clean_internships():
    return clean_csv()

def fix_csv_internship_ids():
    """Backfill/repair missing or blank ID fields in internships.csv based on current DB state."""
    if not os.path.exists(INTERNSHIPS_CSV):
        print("internships.csv not found.")
        return
    # Read original csv
    with open(INTERNSHIPS_CSV, 'r', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    # Gather existing IDs (from DB and present values)
    db_interns = { (i.company.strip().lower(), i.title.strip().lower()): i.id for i in Internship.query.all() }
    used_ids = set(i.id for i in Internship.query.all())
    for row in rows:
        try:
            if row['id'] and int(row['id']) > 0:
                used_ids.add(int(row['id']))
        except:
            pass
    # Assign missing ids
    next_id = max(used_ids or [0]) + 1
    seen_keys = set()
    for row in rows:
        k = (row['company'].strip().lower(), row['title'].strip().lower())
        if k in seen_keys:
            print(f"Duplicate company+title combo in CSV: {row}")
        seen_keys.add(k)
        if not row['id'] or row['id'].strip() == '':
            # Try to use DB id if exists
            if k in db_interns:
                row['id'] = str(db_interns[k])
            else:
                # assign new unique id
                row['id'] = str(next_id)
                next_id += 1
            print(f"Assigned ID {row['id']} to {row['company']} - {row['title']}")
    # Write back out
    fieldnames = rows[0].keys() if rows else ['id','company','title','skills','location','duration','openings','created_at']
    with open(INTERNSHIPS_CSV, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    print("Done - updated missing/blank internship IDs.")

if __name__ == '__main__':
    print("Removing duplicates from CSV...")
    d1 = clean_csv()
    print(f"Duplicate internships deleted from CSV: {d1}")
    fix_csv_internship_ids()
