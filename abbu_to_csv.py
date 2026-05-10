#!/usr/bin/env python3
"""Convert an Apple Contacts .abbu backup file to timestamped CSV files.

One CSV is written per source database found inside the bundle, named:
  contacts--<db_name>--YYYY-MM-DD--HH-MM-SS.csv

<db_name> is derived from the source UUID directory (first 8 hex chars), or
"root" for the top-level database that lives outside Sources/.
"""

import csv
import os
import re
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

CORE_DATA_EPOCH = datetime(2001, 1, 1)

MAX_PHONES = 3
MAX_EMAILS = 3
MAX_ADDRESSES = 2
MAX_URLS = 2


def core_data_to_date(timestamp):
    if timestamp is None:
        return ""
    try:
        return (CORE_DATA_EPOCH + timedelta(seconds=float(timestamp))).strftime("%Y-%m-%d")
    except (ValueError, OverflowError):
        return ""


def db_name_from_path(db_path, search_dir):
    """Derive a short human-readable name from the database's location.

    Sources/<UUID>/AddressBook-v22.abcddb  →  first 8 chars of UUID
    AddressBook-v22.abcddb (root)          →  "root"
    """
    rel = os.path.relpath(db_path, search_dir)
    parts = Path(rel).parts
    # Sources/<UUID>/filename
    if len(parts) >= 3 and parts[0].lower() == "sources":
        uuid_part = parts[1]
        # Keep first 8 hex chars of the UUID (strip hyphens for compactness)
        clean = uuid_part.replace("-", "")[:8].upper()
        return clean if clean else uuid_part[:8]
    return "root"


def find_all_abcddbs(search_dir):
    """Return list of (db_path, contact_count, db_name) for every valid .abcddb."""
    results = []
    for root, _, files in os.walk(search_dir):
        for f in files:
            if not f.endswith(".abcddb"):
                continue
            path = os.path.join(root, f)
            try:
                conn = sqlite3.connect(path)
                cur = conn.cursor()
                cur.execute(
                    "SELECT COUNT(*) FROM ZABCDRECORD WHERE ZISALL IS NULL OR ZISALL = 0"
                )
                count = cur.fetchone()[0]
                conn.close()
            except sqlite3.OperationalError:
                continue
            if count > 0:
                name = db_name_from_path(path, search_dir)
                results.append((path, count, name))
    # Sort largest first so the main database is processed first
    results.sort(key=lambda t: t[1], reverse=True)
    return results


def query(cur, sql, params=()):
    """Execute a query, returning [] on schema errors (missing table/column)."""
    try:
        cur.execute(sql, params)
        return cur.fetchall()
    except sqlite3.OperationalError:
        return []


def extract_contacts(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # ZISALL=1 are group/system records (e.g. "All Contacts"); exclude them
    contacts = {
        row["Z_PK"]: dict(row)
        for row in query(cur, """
            SELECT Z_PK, ZFIRSTNAME, ZLASTNAME, ZMIDDLENAME, ZNICKNAME,
                   ZORGANIZATION, ZJOBTITLE, ZDEPARTMENT, ZBIRTHDAY
            FROM   ZABCDRECORD
            WHERE  ZISALL IS NULL OR ZISALL = 0
            ORDER  BY ZLASTNAME, ZFIRSTNAME
        """)
    }

    # Notes live in a separate table; key is ZCONTACT → contact Z_PK
    notes = {}
    for row in query(cur, "SELECT ZCONTACT, ZTEXT FROM ZABCDNOTE"):
        if row["ZCONTACT"] is not None:
            notes[row["ZCONTACT"]] = row["ZTEXT"] or ""

    phones = {}
    for row in query(cur, """
        SELECT ZOWNER, ZLABEL, ZFULLNUMBER
        FROM   ZABCDPHONENUMBER
        ORDER  BY ZOWNER, ZORDERINGINDEX
    """):
        phones.setdefault(row["ZOWNER"], []).append((row["ZLABEL"], row["ZFULLNUMBER"]))

    emails = {}
    for row in query(cur, """
        SELECT ZOWNER, ZLABEL, ZADDRESS
        FROM   ZABCDEMAILADDRESS
        ORDER  BY ZOWNER, ZORDERINGINDEX
    """):
        emails.setdefault(row["ZOWNER"], []).append((row["ZLABEL"], row["ZADDRESS"]))

    addresses = {}
    for row in query(cur, """
        SELECT ZOWNER, ZLABEL, ZSTREET, ZCITY, ZSTATE, ZZIPCODE, ZCOUNTRYNAME
        FROM   ZABCDPOSTALADDRESS
        ORDER  BY ZOWNER, ZORDERINGINDEX
    """):
        addresses.setdefault(row["ZOWNER"], []).append(dict(row))

    urls = {}
    for row in query(cur, """
        SELECT ZOWNER, ZLABEL, ZURL
        FROM   ZABCDURLADDRESS
        ORDER  BY ZOWNER, ZORDERINGINDEX
    """):
        urls.setdefault(row["ZOWNER"], []).append((row["ZLABEL"], row["ZURL"]))

    conn.close()
    return contacts, notes, phones, emails, addresses, urls


def build_rows(contacts, notes, phones, emails, addresses, urls):
    rows = []
    for pk, c in contacts.items():
        row = {
            "First Name":   c.get("ZFIRSTNAME") or "",
            "Last Name":    c.get("ZLASTNAME") or "",
            "Middle Name":  c.get("ZMIDDLENAME") or "",
            "Nickname":     c.get("ZNICKNAME") or "",
            "Organization": c.get("ZORGANIZATION") or "",
            "Job Title":    c.get("ZJOBTITLE") or "",
            "Department":   c.get("ZDEPARTMENT") or "",
            "Birthday":     core_data_to_date(c.get("ZBIRTHDAY")),
            "Note":         notes.get(pk, "").replace("\n", " ").strip(),
        }

        for i, (label, number) in enumerate(phones.get(pk, [])[:MAX_PHONES], 1):
            row[f"Phone {i}"]       = number or ""
            row[f"Phone {i} Label"] = label or ""

        for i, (label, address) in enumerate(emails.get(pk, [])[:MAX_EMAILS], 1):
            row[f"Email {i}"]       = address or ""
            row[f"Email {i} Label"] = label or ""

        for i, addr in enumerate(addresses.get(pk, [])[:MAX_ADDRESSES], 1):
            row[f"Address {i} Street"]  = addr.get("ZSTREET") or ""
            row[f"Address {i} City"]    = addr.get("ZCITY") or ""
            row[f"Address {i} State"]   = addr.get("ZSTATE") or ""
            row[f"Address {i} ZIP"]     = addr.get("ZZIPCODE") or ""
            row[f"Address {i} Country"] = addr.get("ZCOUNTRYNAME") or ""

        for i, (label, url) in enumerate(urls.get(pk, [])[:MAX_URLS], 1):
            row[f"URL {i}"]       = url or ""
            row[f"URL {i} Label"] = label or ""

        if any(row.values()):
            rows.append(row)
    return rows


def ordered_fieldnames(rows):
    """Return a deterministic column order regardless of which contacts have data."""
    base = [
        "First Name", "Last Name", "Middle Name", "Nickname",
        "Organization", "Job Title", "Department", "Birthday", "Note",
    ]
    all_keys = set()
    for row in rows:
        all_keys.update(row.keys())

    dynamic = []
    for prefix, subfields in [
        ("Phone",   ["", " Label"]),
        ("Email",   ["", " Label"]),
        ("Address", [" Street", " City", " State", " ZIP", " Country"]),
        ("URL",     ["", " Label"]),
    ]:
        for i in range(1, 20):
            group = [f"{prefix} {i}{s}" for s in subfields]
            if not any(k in all_keys for k in group):
                break
            dynamic.extend(group)

    return base + dynamic


def write_csv(rows, csv_path):
    fieldnames = ordered_fieldnames(rows)
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def make_csv_path(output_dir, abbu_stem, db_name, timestamp):
    """Build contacts--<db_name>--YYYY-MM-DD--HH-MM-SS.csv in output_dir."""
    ts = timestamp.strftime("%Y-%m-%d--%H-%M-%S")
    filename = f"contacts--{db_name}--{ts}.csv"
    return output_dir / filename


def main():
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <contacts.abbu>", file=sys.stderr)
        sys.exit(1)

    abbu_path = Path(sys.argv[1])
    if not abbu_path.exists():
        print(f"Error: '{abbu_path}' not found.", file=sys.stderr)
        sys.exit(1)

    output_dir = abbu_path.parent
    timestamp = datetime.now()

    with tempfile.TemporaryDirectory() as tmp_dir:
        if zipfile.is_zipfile(abbu_path):
            with zipfile.ZipFile(abbu_path, "r") as z:
                z.extractall(tmp_dir)
            search_dir = tmp_dir
        elif abbu_path.is_dir():
            search_dir = str(abbu_path)
        else:
            print(f"Error: '{abbu_path}' is not a valid .abbu archive or bundle.", file=sys.stderr)
            sys.exit(1)

        databases = find_all_abcddbs(search_dir)
        if not databases:
            print("Error: No .abcddb databases with contacts found inside the .abbu file.", file=sys.stderr)
            sys.exit(1)

        for db_path, count, db_name in databases:
            contacts, notes, phones, emails, addresses, urls = extract_contacts(db_path)
            rows = build_rows(contacts, notes, phones, emails, addresses, urls)
            csv_path = make_csv_path(output_dir, abbu_path.stem, db_name, timestamp)
            write_csv(rows, csv_path)
            print(f"Wrote {len(rows):>4} contact(s)  [{db_name}]  →  {csv_path.name}")


if __name__ == "__main__":
    main()
