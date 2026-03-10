"""
SeqTrace — Step 2 (final): Track sequence reuse via NCBI elink.

Pipeline:
  1. Load sequences from our ENA database
  2. For each sequence, search NCBI nucleotide by name -> get NCBI IDs
  3. Use NCBI elink to find PubMed papers linked to those IDs
  4. Fetch paper metadata from EuropePMC
  5. Store sequence -> paper links for analysis

This recovers paper links that ENA itself doesn't store.
"""

import requests
import sqlite3
import pandas as pd
import time
import sys

# Import API key from config file
try:
    from config import NCBI_API_KEY
except ImportError:
    print("ERROR: config.py not found.")
    print("Create config.py with: NCBI_API_KEY = 'your_key_here'")
    sys.exit(1)

# ─────────────────────────────────────────────
# SETTINGS
# ─────────────────────────────────────────────

DB_PATH    = "../data/seqtrace.db"
BATCH_SIZE = 50
SLEEP_TIME = 0.15   # 10 requests/sec with API key

# ─────────────────────────────────────────────
# SETUP TABLES
# ─────────────────────────────────────────────

def setup_tables(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ncbi_links (
            ena_accession  TEXT,
            ncbi_id        TEXT,
            ncbi_accession TEXT,
            ncbi_title     TEXT,
            PRIMARY KEY (ena_accession, ncbi_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS paper_links (
            ena_accession  TEXT,
            pmid           TEXT,
            title          TEXT,
            journal        TEXT,
            pub_year       INTEGER,
            authors        TEXT,
            doi            TEXT,
            citation_count INTEGER,
            PRIMARY KEY (ena_accession, pmid)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS searched_accessions (
            accession   TEXT PRIMARY KEY,
            searched_at TEXT DEFAULT (datetime('now')),
            ncbi_hits   INTEGER DEFAULT 0,
            paper_hits  INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()
    print("Tables ready.")


# ─────────────────────────────────────────────
# STEP 1: LOAD PENDING SEQUENCES
# ─────────────────────────────────────────────

def load_pending(db_path, batch_size):
    conn = sqlite3.connect(db_path)
    already = pd.read_sql(
        "SELECT accession FROM searched_accessions", conn
    )["accession"].tolist()
    all_seq = pd.read_sql(
        "SELECT accession, description, scientific_name FROM sequences", conn
    )
    conn.close()

    pending = all_seq[~all_seq["accession"].isin(already)].head(batch_size)
    print(f"Total sequences     : {len(all_seq)}")
    print(f"Already processed   : {len(already)}")
    print(f"Processing now      : {len(pending)}")
    return pending


# ─────────────────────────────────────────────
# STEP 2: SEARCH NCBI BY SEQUENCE NAME
# ─────────────────────────────────────────────

def search_ncbi(description, scientific_name):
    """Search NCBI nucleotide by sequence description + organism name."""
    if not description or str(description) == 'nan':
        term = scientific_name
    else:
        term = f"{description} {scientific_name}"

    try:
        r = requests.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
            params={
                "db":      "nucleotide",
                "term":    term,
                "retmax":  10,
                "retmode": "json",
                "api_key": NCBI_API_KEY,
            },
            timeout=15
        )
        r.raise_for_status()
        return r.json().get("esearchresult", {}).get("idlist", [])
    except Exception as e:
        print(f"    ⚠ NCBI search failed: {e}")
        return []


# ─────────────────────────────────────────────
# STEP 3: FETCH NCBI RECORD SUMMARIES
# ─────────────────────────────────────────────

def fetch_ncbi_summaries(ncbi_ids):
    """Fetch accession numbers and titles for NCBI IDs."""
    if not ncbi_ids:
        return {}
    try:
        r = requests.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
            params={
                "db":      "nucleotide",
                "id":      ",".join(ncbi_ids),
                "retmode": "json",
                "api_key": NCBI_API_KEY,
            },
            timeout=15
        )
        r.raise_for_status()
        result = r.json().get("result", {})
        return {
            uid: {
                "accession": result.get(uid, {}).get("accessionversion", ""),
                "title":     result.get(uid, {}).get("title", ""),
            }
            for uid in ncbi_ids
        }
    except Exception as e:
        print(f"    ⚠ NCBI summary failed: {e}")
        return {}


# ─────────────────────────────────────────────
# STEP 4: FIND PUBMED LINKS VIA ELINK
# ─────────────────────────────────────────────

def fetch_pubmed_links(ncbi_ids):
    """
    Use NCBI elink to find PubMed papers linked to nucleotide IDs.
    Returns a flat list of unique PMIDs.
    """
    if not ncbi_ids:
        return []
    try:
        r = requests.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/elink.fcgi",
            params={
                "dbfrom":  "nucleotide",
                "db":      "pubmed",
                "id":      ",".join(ncbi_ids),
                "retmode": "json",
                "api_key": NCBI_API_KEY,
            },
            timeout=15
        )
        r.raise_for_status()
        linksets = r.json().get("linksets", [])

        pmids = []
        for ls in linksets:
            for db in ls.get("linksetdbs", []):
                if db.get("dbto") == "pubmed":
                    pmids.extend(db.get("links", []))

        return list(set(pmids))   # unique PMIDs only

    except Exception as e:
        print(f"    ⚠ elink failed: {e}")
        return []


# ─────────────────────────────────────────────
# STEP 5: FETCH PAPER METADATA FROM EUROPEPMC
# ─────────────────────────────────────────────

def fetch_paper_metadata(pmid):
    """Fetch title, journal, year, authors, citations for a PubMed paper."""
    try:
        r = requests.get(
            "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
            params={
                "query":      f"EXT_ID:{pmid} AND SRC:MED",
                "resultType": "core",
                "pageSize":   1,
                "format":     "json",
            },
            timeout=15
        )
        r.raise_for_status()
        results = r.json().get("resultList", {}).get("result", [])
        if results:
            p = results[0]
            return {
                "title":          p.get("title", ""),
                "journal":        p.get("journalTitle", ""),
                "pub_year":       p.get("pubYear", None),
                "authors":        p.get("authorString", ""),
                "doi":            p.get("doi", ""),
                "citation_count": p.get("citedByCount", 0),
            }
    except Exception as e:
        print(f"    ⚠ EuropePMC failed for {pmid}: {e}")
    return None


# ─────────────────────────────────────────────
# STEP 6: STORE RESULTS
# ─────────────────────────────────────────────

def store_results(ena_acc, summaries, pmids, paper_meta, db_path):
    """Store NCBI links, paper links, and mark accession as searched."""
    conn = sqlite3.connect(db_path)

    # Store NCBI record links
    for ncbi_id, info in summaries.items():
        conn.execute("""
            INSERT OR IGNORE INTO ncbi_links
                (ena_accession, ncbi_id, ncbi_accession, ncbi_title)
            VALUES (?, ?, ?, ?)
        """, (ena_acc, ncbi_id, info["accession"], info["title"]))

    # Store paper links
    papers_stored = 0
    for pmid in pmids:
        meta = paper_meta.get(pmid)
        if meta:
            conn.execute("""
                INSERT OR IGNORE INTO paper_links
                    (ena_accession, pmid, title, journal,
                     pub_year, authors, doi, citation_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                ena_acc, pmid,
                meta["title"], meta["journal"],
                meta["pub_year"], meta["authors"],
                meta["doi"], meta["citation_count"],
            ))
            papers_stored += 1

    # Mark accession as searched
    conn.execute("""
        INSERT OR REPLACE INTO searched_accessions
            (accession, ncbi_hits, paper_hits)
        VALUES (?, ?, ?)
    """, (ena_acc, len(summaries), papers_stored))

    conn.commit()
    conn.close()


# ─────────────────────────────────────────────
# STEP 7: PREVIEW
# ─────────────────────────────────────────────

def preview(db_path):
    conn = sqlite3.connect(db_path)
    print("\n─── SEQTRACE REUSE PREVIEW ──────────────────")

    searched     = conn.execute("SELECT COUNT(*) FROM searched_accessions").fetchone()[0]
    with_ncbi    = conn.execute("SELECT COUNT(*) FROM searched_accessions WHERE ncbi_hits > 0").fetchone()[0]
    with_papers  = conn.execute("SELECT COUNT(*) FROM searched_accessions WHERE paper_hits > 0").fetchone()[0]
    total_links  = conn.execute("SELECT COUNT(*) FROM paper_links").fetchone()[0]
    unique_pmids = conn.execute("SELECT COUNT(DISTINCT pmid) FROM paper_links").fetchone()[0]

    print(f"Sequences searched           : {searched}")
    print(f"Sequences with NCBI matches  : {with_ncbi}")
    print(f"Sequences with paper links   : {with_papers}")
    print(f"Total sequence-paper links   : {total_links}")
    print(f"Unique papers found          : {unique_pmids}")

    if total_links > 0:
        print("\nTop journals:")
        print(pd.read_sql("""
            SELECT journal, COUNT(DISTINCT pmid) as papers,
                   COUNT(*) as seq_links
            FROM paper_links WHERE journal != ''
            GROUP BY journal ORDER BY seq_links DESC LIMIT 8
        """, conn).to_string(index=False))

        print("\nPapers by year:")
        print(pd.read_sql("""
            SELECT pub_year, COUNT(DISTINCT pmid) as papers
            FROM paper_links WHERE pub_year IS NOT NULL
            GROUP BY pub_year ORDER BY pub_year DESC LIMIT 8
        """, conn).to_string(index=False))

        print("\nMost linked sequences:")
        print(pd.read_sql("""
            SELECT p.ena_accession, s.scientific_name,
                   COUNT(DISTINCT p.pmid) as paper_count
            FROM paper_links p
            LEFT JOIN sequences s ON p.ena_accession = s.accession
            GROUP BY p.ena_accession
            ORDER BY paper_count DESC LIMIT 8
        """, conn).to_string(index=False))

        total_seq = conn.execute("SELECT COUNT(*) FROM sequences").fetchone()[0]
        rate = (with_papers / total_seq) * 100 if total_seq > 0 else 0
        print(f"\nTraceability rate : {with_papers}/{total_seq} ({rate:.1f}%)")
        print(f"Traceability gap  : {total_seq - with_papers}/{total_seq} ({100-rate:.1f}%)")

    print("─────────────────────────────────────────────\n")
    conn.close()


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

if __name__ == "__main__":

    setup_tables(DB_PATH)
    pending = load_pending(DB_PATH, BATCH_SIZE)

    if pending.empty:
        print("All sequences already processed!")
        preview(DB_PATH)
    else:
        for i, row in pending.iterrows():
            ena_acc  = row["accession"]
            desc     = str(row["description"])
            organism = row["scientific_name"]

            print(f"[{i+1}] {ena_acc} ({organism[:40]})...")

            # 1. Search NCBI by sequence name
            ncbi_ids = search_ncbi(desc, organism)
            time.sleep(SLEEP_TIME)

            if not ncbi_ids:
                print(f"  - No NCBI matches")
                store_results(ena_acc, {}, [], {}, DB_PATH)
                continue

            # 2. Fetch NCBI summaries
            summaries = fetch_ncbi_summaries(ncbi_ids)
            time.sleep(SLEEP_TIME)

            # 3. Find PubMed links via elink — returns flat list of PMIDs
            pmids = fetch_pubmed_links(ncbi_ids)
            time.sleep(SLEEP_TIME)

            # 4. Fetch paper metadata for each PMID
            paper_meta = {}
            for pmid in pmids:
                paper_meta[pmid] = fetch_paper_metadata(pmid)
                time.sleep(SLEEP_TIME)

            # 5. Store everything
            store_results(ena_acc, summaries, pmids, paper_meta, DB_PATH)

            if pmids:
                print(f"  ✓ {len(ncbi_ids)} NCBI match(es) -> {len(pmids)} paper(s)")
            else:
                print(f"  ~ {len(ncbi_ids)} NCBI match(es), no paper links")

        print("\nBatch complete!")
        preview(DB_PATH)

        # Save to CSV
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql("""
            SELECT p.ena_accession, s.scientific_name, s.country,
                   s.first_public, p.pmid, p.title, p.journal,
                   p.pub_year, p.citation_count, p.doi
            FROM paper_links p
            LEFT JOIN sequences s ON p.ena_accession = s.accession
            ORDER BY p.citation_count DESC
        """, conn)
        conn.close()
        df.to_csv("../results/seqtrace_reuse.csv", index=False)
        print(f"Saved to results/seqtrace_reuse.csv ({len(df)} rows)")