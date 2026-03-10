"""
SeqTrace — Step 1: Fetch plant sequence metadata from ENA and store in SQLite.

ENA REST API docs: https://www.ebi.ac.uk/ena/portal/api/
No API key needed. Free to use.
"""

import requests
import sqlite3
import pandas as pd
import time
import os

# ─────────────────────────────────────────────
# SETTINGS — change these to explore different queries
# ─────────────────────────────────────────────

QUERY = 'tax_tree(33090) AND country="*"'   # 33090 = Viridiplantae, country required
FIELDS = [
    "accession",                 # unique sequence ID e.g. AY123456
    "description",               # what the sequence is
    "scientific_name",           # organism name e.g. Arabidopsis thaliana
    "country",                   # country of origin (if recorded)
    "collection_date",           # when sample was collected
    "first_public",              # when it was made public in ENA
    "base_count",                # length of the DNA sequence
    "tax_id",                    # NCBI taxonomy ID
]
LIMIT = 500                      # how many sequences to fetch (start small)
DB_PATH = "../data/seqtrace.db"   # SQLite database in data/ folder

# ─────────────────────────────────────────────
# STEP 1: FETCH FROM ENA API
# ─────────────────────────────────────────────

def fetch_ena_sequences(query, fields, limit):
    """
    Query the ENA Portal API for sequence metadata.
    Returns a pandas DataFrame.
    """

    url = "https://www.ebi.ac.uk/ena/portal/api/search"

    params = {
        "result":   "sequence",        # we want sequence records
        "query":    query,
        "fields":   ",".join(fields),
        "limit":    limit,
        "format":   "json",
        "offset":   0,
    }

    print(f"Querying ENA for: {query}")
    print(f"Fetching up to {limit} records...")

    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()  # raises error if status != 200
    except requests.exceptions.Timeout:
        print("Request timed out. ENA may be slow — try again.")
        return None
    except requests.exceptions.HTTPError as e:
        print(f"HTTP error: {e}")
        print(f"Response: {response.text[:300]}")
        return None
    except requests.exceptions.RequestException as e:
        print(f"Request failed: {e}")
        return None

    data = response.json()

    if not data:
        print("No results returned. Try a different query or check ENA status.")
        return None

    df = pd.DataFrame(data)
    print(f"Successfully fetched {len(df)} records.")
    return df


# ─────────────────────────────────────────────
# STEP 2: CLEAN THE DATA
# ─────────────────────────────────────────────

def clean_dataframe(df):
    """
    Basic cleaning:
    - Fill missing values with None
    - Convert sequence_length to integer
    - Standardise country names (strip whitespace)
    """

    # Replace empty strings with None
    df = df.replace("", None)

    # Convert sequence_length to numeric if it exists
    if "base_count" in df.columns:
        df["base_count"] = pd.to_numeric(df["base_count"], errors="coerce")

    # Clean up country field
    if "country" in df.columns:
        # ENA sometimes stores "Country:Region" e.g. "France:Normandy"
        # We keep only the country part
        df["country"] = df["country"].apply(
            lambda x: x.split(":")[0].strip() if isinstance(x, str) else x
        )

    print(f"Data cleaned. Shape: {df.shape}")
    return df


# ─────────────────────────────────────────────
# STEP 3: STORE IN SQLITE
# ─────────────────────────────────────────────

def store_in_sqlite(df, db_path):
    """
    Save the DataFrame into a local SQLite database.
    Table: sequences
    If the table already exists, new records are appended (duplicates skipped).
    """

    conn = sqlite3.connect(db_path)

    # Write to table — if_exists='append' so we can run multiple queries
    # and accumulate data over time
    df.to_sql("sequences", conn, if_exists="append", index=False)

    # Remove duplicate accessions (in case we ran the script twice)
    conn.execute("""
        DELETE FROM sequences
        WHERE rowid NOT IN (
            SELECT MIN(rowid)
            FROM sequences
            GROUP BY accession
        )
    """)
    conn.commit()

    # Confirm how many rows are in the table now
    count = conn.execute("SELECT COUNT(*) FROM sequences").fetchone()[0]
    print(f"Database updated. Total records in 'sequences' table: {count}")

    conn.close()


# ─────────────────────────────────────────────
# STEP 4: QUICK PREVIEW
# ─────────────────────────────────────────────

def preview_database(db_path):
    """
    Print a quick summary of what's in the database.
    Useful to verify everything looks right.
    """

    conn = sqlite3.connect(db_path)

    print("\n─── PREVIEW ───────────────────────────────")

    # Total records
    total = conn.execute("SELECT COUNT(*) FROM sequences").fetchone()[0]
    print(f"Total sequences stored : {total}")

    # Top 10 countries
    print("\nTop 10 countries by sequence count:")
    country_df = pd.read_sql("""
        SELECT country, COUNT(*) as count
        FROM sequences
        WHERE country IS NOT NULL
        GROUP BY country
        ORDER BY count DESC
        LIMIT 10
    """, conn)
    print(country_df.to_string(index=False))

    # Top 10 organisms
    print("\nTop 10 organisms by sequence count:")
    org_df = pd.read_sql("""
        SELECT scientific_name, COUNT(*) as count
        FROM sequences
        WHERE scientific_name IS NOT NULL
        GROUP BY scientific_name
        ORDER BY count DESC
        LIMIT 10
    """, conn)
    print(org_df.to_string(index=False))

    # Date range
    print("\nSubmission date range (first_public):")
    date_df = pd.read_sql("""
        SELECT MIN(first_public) as earliest, MAX(first_public) as latest
        FROM sequences
        WHERE first_public IS NOT NULL
    """, conn)
    print(date_df.to_string(index=False))

    print("────────────────────────────────────────────\n")

    conn.close()


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

if __name__ == "__main__":

    # 1. Fetch
    df = fetch_ena_sequences(QUERY, FIELDS, LIMIT)

    if df is not None:
        # 2. Clean
        df = clean_dataframe(df)

        # 3. Store
        store_in_sqlite(df, DB_PATH)

        # 4. Preview
        preview_database(DB_PATH)

        # 5. Also save a raw CSV snapshot so you can inspect in Excel
        csv_path = "../results/ena_plant_sequences_raw.csv"
        df.to_csv(csv_path, index=False)
        print(f"Raw CSV saved to: {csv_path}")

    else:
        print("Fetching failed. No data was saved.")