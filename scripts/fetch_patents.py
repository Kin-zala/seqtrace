"""
SeqTrace — Step 3: Patent Search
Searches NCBI for patent sequences linked to organisms in our ENA dataset.
Uses the same NCBI Entrez API — no new registration needed.

Patent sequences from JPO, KIPO, EPO, USPTO are all mirrored into NCBI,
so one search covers all major patent offices worldwide.
"""

import requests
import sqlite3
import pandas as pd
import time
import sys
import re

try:
    from config import NCBI_API_KEY
except ImportError:
    print("ERROR: config.py not found.")
    print("Create config.py with: NCBI_API_KEY = 'your_key_here'")
    sys.exit(1)

DB_PATH    = "../data/seqtrace.db"
SLEEP_TIME = 0.15   # 10 req/sec with API key
MAX_PATENTS = 20    # max patent hits per organism

# ─────────────────────────────────────────────
# SETUP TABLE
# ─────────────────────────────────────────────

def setup_table(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS patents (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            scientific_name  TEXT,
            patent_office    TEXT,
            patent_number    TEXT,
            patent_seq_acc   TEXT UNIQUE,
            patent_title     TEXT,
            seq_num_in_patent INTEGER,
            source_db        TEXT,
            UNIQUE(patent_number, patent_seq_acc)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS searched_organisms (
            scientific_name TEXT PRIMARY KEY,
            searched_at     TEXT DEFAULT (datetime('now')),
            patent_hits     INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()
    print("Patent tables ready.")


# ─────────────────────────────────────────────
# PARSE EXTRA FIELD
# ─────────────────────────────────────────────

def parse_extra(extra):
    """
    Parse the NCBI 'extra' field to extract patent metadata.
    Example: gi|2896815256|dbj|PC479352.1||pat|JP|2021533812|119

    Returns dict with: source_db, seq_acc, patent_office, patent_number, seq_num
    """
    result = {
        "source_db":      "",
        "seq_acc":        "",
        "patent_office":  "",
        "patent_number":  "",
        "seq_num":        None,
    }

    if not extra:
        return result

    parts = extra.split("|")

    # Source DB is typically at index 2 (dbj, gb, embl)
    if len(parts) > 2:
        result["source_db"] = parts[2]

    # Sequence accession at index 3
    if len(parts) > 3:
        result["seq_acc"] = parts[3]

    # Find 'pat' marker and extract patent office + number + seq_num
    try:
        pat_idx = parts.index("pat")
        if len(parts) > pat_idx + 1:
            result["patent_office"] = parts[pat_idx + 1]
        if len(parts) > pat_idx + 2:
            result["patent_number"] = parts[pat_idx + 2]
        if len(parts) > pat_idx + 3:
            try:
                result["seq_num"] = int(parts[pat_idx + 3])
            except ValueError:
                pass
    except ValueError:
        pass

    return result


# ─────────────────────────────────────────────
# SEARCH PATENTS FOR ONE ORGANISM
# ─────────────────────────────────────────────

def search_patents_for_organism(scientific_name):
    """
    Search NCBI nucleotide for patent sequences linked to an organism.
    Returns list of patent records.
    """
    try:
        # Step 1: Search
        r = requests.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
            params={
                "db":      "nucleotide",
                "term":    f"{scientific_name}[Organism] AND patent[Properties]",
                "retmax":  MAX_PATENTS,
                "retmode": "json",
                "api_key": NCBI_API_KEY,
            },
            timeout=15
        )
        r.raise_for_status()
        ids = r.json().get("esearchresult", {}).get("idlist", [])
        time.sleep(SLEEP_TIME)

        if not ids:
            return []

        # Step 2: Fetch summaries
        r2 = requests.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
            params={
                "db":      "nucleotide",
                "id":      ",".join(ids),
                "retmode": "json",
                "api_key": NCBI_API_KEY,
            },
            timeout=15
        )
        r2.raise_for_status()
        result = r2.json().get("result", {})
        time.sleep(SLEEP_TIME)

        patents = []
        for uid in ids:
            s = result.get(uid, {})
            extra   = s.get("extra", "")
            title   = s.get("title", "")
            parsed  = parse_extra(extra)

            # Only keep if we successfully parsed a patent number
            if parsed["patent_number"]:
                patents.append({
                    "scientific_name":   scientific_name,
                    "patent_office":     parsed["patent_office"],
                    "patent_number":     parsed["patent_number"],
                    "patent_seq_acc":    parsed["seq_acc"],
                    "patent_title":      title,
                    "seq_num_in_patent": parsed["seq_num"],
                    "source_db":         parsed["source_db"],
                })

        return patents

    except Exception as e:
        print(f"    ⚠ Patent search failed for {scientific_name}: {e}")
        return []


# ─────────────────────────────────────────────
# STORE RESULTS
# ─────────────────────────────────────────────

def store_patents(patents, scientific_name, db_path):
    conn = sqlite3.connect(db_path)

    stored = 0
    for p in patents:
        try:
            conn.execute("""
                INSERT OR IGNORE INTO patents
                    (scientific_name, patent_office, patent_number,
                     patent_seq_acc, patent_title, seq_num_in_patent, source_db)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                p["scientific_name"],
                p["patent_office"],
                p["patent_number"],
                p["patent_seq_acc"],
                p["patent_title"],
                p["seq_num_in_patent"],
                p["source_db"],
            ))
            stored += 1
        except Exception:
            pass

    conn.execute("""
        INSERT OR REPLACE INTO searched_organisms
            (scientific_name, patent_hits)
        VALUES (?, ?)
    """, (scientific_name, stored))

    conn.commit()
    conn.close()
    return stored


# ─────────────────────────────────────────────
# PREVIEW
# ─────────────────────────────────────────────

def preview(db_path):
    conn = sqlite3.connect(db_path)
    print("\n─── SEQTRACE PATENT PREVIEW ─────────────────")

    total     = conn.execute("SELECT COUNT(*) FROM patents").fetchone()[0]
    unique_p  = conn.execute("SELECT COUNT(DISTINCT patent_number) FROM patents").fetchone()[0]
    organisms = conn.execute("SELECT COUNT(DISTINCT scientific_name) FROM patents").fetchone()[0]

    print(f"Total patent-sequence links : {total}")
    print(f"Unique patents found        : {unique_p}")
    print(f"Organisms with patents      : {organisms}")

    if total > 0:
        print("\nPatents by office (country):")
        print(pd.read_sql("""
            SELECT patent_office,
                   COUNT(DISTINCT patent_number) as patents,
                   COUNT(DISTINCT scientific_name) as organisms
            FROM patents
            GROUP BY patent_office
            ORDER BY patents DESC
        """, conn).to_string(index=False))

        print("\nTop organisms in patents:")
        print(pd.read_sql("""
            SELECT scientific_name,
                   COUNT(DISTINCT patent_number) as patents
            FROM patents
            GROUP BY scientific_name
            ORDER BY patents DESC
            LIMIT 10
        """, conn).to_string(index=False))

        print("\nSample patent titles:")
        print(pd.read_sql("""
            SELECT patent_office, patent_number, patent_title
            FROM patents
            GROUP BY patent_number
            ORDER BY RANDOM()
            LIMIT 5
        """, conn).to_string(index=False))

    print("─────────────────────────────────────────────\n")
    conn.close()


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

if __name__ == "__main__":

    setup_table(DB_PATH)

    # Get unique organisms from our ENA sequences
    conn = sqlite3.connect(DB_PATH)
    all_organisms = pd.read_sql(
        "SELECT DISTINCT scientific_name FROM sequences", conn
    )["scientific_name"].tolist()

    already_searched = pd.read_sql(
        "SELECT scientific_name FROM searched_organisms", conn
    )["scientific_name"].tolist()
    conn.close()

    pending = [o for o in all_organisms if o not in already_searched]

    print(f"Unique organisms in dataset : {len(all_organisms)}")
    print(f"Already searched            : {len(already_searched)}")
    print(f"Searching now               : {len(pending)}")
    print()

    total_patents = 0

    for i, organism in enumerate(pending):
        print(f"[{i+1}/{len(pending)}] {organism[:50]}...", end=" ", flush=True)

        patents = search_patents_for_organism(organism)
        stored  = store_patents(patents, organism, DB_PATH)
        total_patents += stored

        if stored > 0:
            offices = list(set(p["patent_office"] for p in patents))
            print(f"✓ {stored} patent link(s) [{', '.join(offices)}]")
        else:
            print(f"– none")

    print(f"\nDone! Total patent links stored: {total_patents}")
    preview(DB_PATH)

    # Export CSV
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql("""
        SELECT p.scientific_name, p.patent_office, p.patent_number,
               p.patent_seq_acc, p.patent_title, p.seq_num_in_patent,
               p.source_db,
               s.country as ena_country, s.first_public
        FROM patents p
        LEFT JOIN sequences s ON p.scientific_name = s.scientific_name
        GROUP BY p.patent_number, p.scientific_name
        ORDER BY p.patent_office, p.patent_number
    """, conn)
    conn.close()
    df.to_csv("../results/seqtrace_patents.csv", index=False)
    print(f"Saved to results/seqtrace_patents.csv ({len(df)} rows)")