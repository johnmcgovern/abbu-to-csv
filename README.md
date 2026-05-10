# abbu-to-csv

Converts an Apple Contacts backup file (`.abbu`) into one or more CSV files, one per contact source or list found inside the backup.

## Background

When you back up Apple Contacts (via the Contacts app → File → Export → Contacts Archive), the result is a `.abbu` file. Internally this is either a directory bundle or a zip archive containing one or more SQLite databases — one for each account source (iCloud, Google, Exchange, On My iPhone, etc.). `abbu_to_csv` reads those databases directly and writes a standard CSV file for each source, making your contacts portable to any spreadsheet, CRM, or mailing tool.

## Requirements

- Python 3.6 or later
- No third-party packages — only the Python standard library

## Usage

```
python3 abbu_to_csv.py <path/to/contacts.abbu>
```

### Example

```
$ python3 abbu_to_csv.py ~/Desktop/contacts.abbu
Wrote  890 contact(s)  [7A954F68]  →  contacts--7A954F68--2026-05-09--23-43-54.csv
Wrote   33 contact(s)  [7BD42CE2]  →  contacts--7BD42CE2--2026-05-09--23-43-54.csv
Wrote   27 contact(s)  [C64360FD]  →  contacts--C64360FD--2026-05-09--23-43-54.csv
Wrote   13 contact(s)  [ED75C71C]  →  contacts--ED75C71C--2026-05-09--23-43-54.csv
Wrote    6 contact(s)  [D52C64E8]  →  contacts--D52C64E8--2026-05-09--23-43-54.csv
Wrote    1 contact(s)  [root]  →  contacts--root--2026-05-09--23-43-54.csv
```

CSV files are written to the same directory as the `.abbu` file.

## Output format

Each CSV file is named:

```
contacts--<db_name>--YYYY-MM-DD--HH-MM-SS.csv
```

- `contacts--` is a fixed prefix.
- `<db_name>` is the first 8 characters of the internal source UUID (e.g. `7A954F68`). If a database sits at the root of the bundle rather than inside a `Sources/` subdirectory, it is named `root`. Apple does not store human-readable account names (like "iCloud" or "Google") anywhere in the backup, so the UUID prefix is the best identifier available.
- The timestamp reflects when the script was run. All files produced in a single run share the same timestamp.

### Columns

Every CSV contains the following columns. Columns for phone numbers, email addresses, postal addresses, and URLs are only included when at least one contact in that source has data for them.

| Group | Columns |
|---|---|
| Identity | First Name, Last Name, Middle Name, Nickname |
| Work | Organization, Job Title, Department |
| Other | Birthday (YYYY-MM-DD), Note |
| Phone | Phone 1, Phone 1 Label, Phone 2, Phone 2 Label, Phone 3, Phone 3 Label |
| Email | Email 1, Email 1 Label, Email 2, Email 2 Label, Email 3, Email 3 Label |
| Address | Address 1 Street/City/State/ZIP/Country, Address 2 Street/City/State/ZIP/Country |
| URL | URL 1, URL 1 Label, URL 2, URL 2 Label |

Fields containing commas, quotes, or newlines are automatically quoted per the CSV standard, so the files open correctly in Excel, Numbers, and Google Sheets.

## Limitations

**Multiple sources may contain overlapping contacts.** An `.abbu` backup can include several account sources (e.g. iCloud and Google), and the same person may appear in more than one of them. The script faithfully exports each database as its own CSV — it does not deduplicate across sources. If you only need one file, use the largest CSV (listed first in the output).

**Source names are UUID-based, not account-name-based.** Apple does not embed human-readable account names (iCloud, Google, etc.) anywhere in the backup format. The 8-character hex prefix is the closest available identifier.

**A maximum of 3 phone numbers, 3 email addresses, 2 postal addresses, and 2 URLs are exported per contact.** Additional entries beyond those limits are silently dropped. These limits can be raised by editing the `MAX_PHONES`, `MAX_EMAILS`, `MAX_ADDRESSES`, and `MAX_URLS` constants at the top of `abbu_to_csv.py`.

**Notes are flattened to a single line.** Multi-line notes have their newlines replaced with spaces so they don't break the CSV row structure.

**Contact photos and attachments are not exported.** The script only reads text fields from the SQLite databases; binary image data is ignored.

**Birthdays are exported as dates only (YYYY-MM-DD).** Apple stores birthdays with optional year-less variants (e.g. a recurring birthday with no birth year). Only the full-date `ZBIRTHDAY` field is read; year-less birthdays stored in `ZBIRTHDAYYEARLESS` are not exported.

**The script reads the backup non-destructively.** It never writes to the `.abbu` file. For zip-archived `.abbu` files, extraction happens in a temporary directory that is cleaned up automatically after the script exits.
