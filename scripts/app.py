"""
SeqTrace — Interactive Streamlit Dashboard
Run with: streamlit run app.py
"""

import streamlit as st
import pandas as pd
import sqlite3
import plotly.express as px
import plotly.graph_objects as go

# ─────────────────────────────────────────────
# PAGE CONFIG
# ─────────────────────────────────────────────

st.set_page_config(
    page_title="SeqTrace — DSI Reuse Tracker",
    page_icon="🧬",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ─────────────────────────────────────────────
# CUSTOM CSS
# ─────────────────────────────────────────────

st.markdown("""
<style>
    /* ── THEME-AWARE STYLES ──
       No hardcoded colours — works in light AND dark mode. */

    /* Metric cards */
    [data-testid="metric-container"] {
        border: 1px solid rgba(128,128,128,0.2);
        border-radius: 10px;
        padding: 16px 20px;
        box-shadow: 0 1px 4px rgba(0,0,0,0.06);
    }

    /* Sidebar border */
    [data-testid="stSidebar"] {
        border-right: 1px solid rgba(128,128,128,0.15);
    }

    /* Section headers */
    .section-header {
        font-size: 0.75rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        opacity: 0.6;
        margin-bottom: 8px;
        margin-top: 4px;
    }

    /* Info box — semi-transparent so it works on both themes */
    .info-box {
        background: rgba(0, 112, 204, 0.1);
        border-left: 4px solid #0070cc;
        border-radius: 0 8px 8px 0;
        padding: 12px 16px;
        margin: 8px 0;
        font-size: 0.85rem;
    }
</style>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────
# LOAD DATA
# ─────────────────────────────────────────────

# ─────────────────────────────────────────────
# PLOTLY THEME HELPER
# ─────────────────────────────────────────────

def theme_fig(fig):
    """Transparent background so charts adapt to light AND dark theme."""
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(gridcolor="rgba(128,128,128,0.15)", zerolinecolor="rgba(128,128,128,0.2)")
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.15)", zerolinecolor="rgba(128,128,128,0.2)")
    return fig

# ─────────────────────────────────────────────

DB_PATH = "../data/seqtrace.db"

@st.cache_data
def load_data():
    conn = sqlite3.connect(DB_PATH)

    sequences = pd.read_sql("""
        SELECT accession, description, scientific_name, country,
               first_public, base_count, pubmed_id
        FROM sequences
    """, conn)

    paper_links = pd.read_sql("""
        SELECT pl.ena_accession, pl.pmid, pl.title, pl.journal,
               pl.pub_year, pl.authors, pl.doi, pl.citation_count,
               s.scientific_name, s.country
        FROM paper_links pl
        LEFT JOIN sequences s ON pl.ena_accession = s.accession
    """, conn)

    patents = pd.read_sql("""
        SELECT p.scientific_name, p.patent_office, p.patent_number,
               p.patent_seq_acc, p.patent_title, s.country
        FROM patents p
        LEFT JOIN sequences s ON p.scientific_name = s.scientific_name
        GROUP BY p.patent_number, p.scientific_name
    """, conn)

    conn.close()

    # Clean up
    sequences["first_public"] = pd.to_datetime(sequences["first_public"], errors="coerce")
    sequences["year"] = sequences["first_public"].dt.year
    sequences["country"] = sequences["country"].replace("", "Unknown")
    sequences["has_paper"] = sequences["accession"].isin(paper_links["ena_accession"])
    sequences["has_patent"] = sequences["scientific_name"].isin(patents["scientific_name"])

    return sequences, paper_links, patents

try:
    sequences, paper_links, patents = load_data()
except Exception as e:
    st.error(f"Could not load data/seqtrace.db — make sure you run this from the scripts/ folder.\n\nError: {e}")
    st.stop()

# ─────────────────────────────────────────────
# SIDEBAR — FILTERS
# ─────────────────────────────────────────────

with st.sidebar:
    st.markdown("## 🧬 SeqTrace")
    st.markdown("*DSI Reuse Tracker*")
    st.divider()

    st.markdown('<div class="section-header">🔍 Search by Accession ID</div>', unsafe_allow_html=True)
    accession_search = st.text_input("Accession ID", placeholder="e.g. AB809174", label_visibility="collapsed")

    st.divider()
    st.markdown('<div class="section-header">🌿 Filter by Organism</div>', unsafe_allow_html=True)
    all_organisms = sorted(sequences["scientific_name"].dropna().unique())
    selected_organisms = st.multiselect(
        "Organism", all_organisms, default=[],
        placeholder="All organisms",
        label_visibility="collapsed"
    )

    st.markdown('<div class="section-header">🌍 Filter by Country</div>', unsafe_allow_html=True)
    all_countries = sorted(sequences["country"].dropna().unique())
    selected_countries = st.multiselect(
        "Country", all_countries, default=[],
        placeholder="All countries",
        label_visibility="collapsed"
    )

    st.markdown('<div class="section-header">📅 Filter by Year</div>', unsafe_allow_html=True)
    min_year = int(sequences["year"].min())
    max_year = int(sequences["year"].max())
    year_range = st.slider("Year range", min_year, max_year, (min_year, max_year), label_visibility="collapsed")

    st.markdown('<div class="section-header">🔗 Traceability Filter</div>', unsafe_allow_html=True)
    trace_filter = st.radio("Traceability", [
        "All sequences",
        "Has paper link",
        "Has patent link",
        "No traceable link"
    ], label_visibility="collapsed")

    st.divider()
    st.markdown("""
    <div style="font-size:0.7rem;color:#6b7e94;line-height:1.6">
    Data sources:<br>
    ENA · NCBI Entrez · EuropePMC<br><br>
    Built for IPK Gatersleben<br>
    DSI for Thesis Application<br>
    By Kinnari Zala<br>
    M.Sc. Life Science Informatics,<br>
    DIT, Germany.<br><br>
    </div>
    """, unsafe_allow_html=True)

# ─────────────────────────────────────────────
# APPLY FILTERS
# ─────────────────────────────────────────────

filtered = sequences.copy()

# Accession search
if accession_search.strip():
    filtered = filtered[
        filtered["accession"].str.contains(accession_search.strip(), case=False, na=False) |
        filtered["description"].str.contains(accession_search.strip(), case=False, na=False)
    ]

# Organism filter
if selected_organisms:
    filtered = filtered[filtered["scientific_name"].isin(selected_organisms)]

# Country filter
if selected_countries:
    filtered = filtered[filtered["country"].isin(selected_countries)]

# Year filter
filtered = filtered[
    (filtered["year"] >= year_range[0]) &
    (filtered["year"] <= year_range[1])
]

# Traceability filter
if trace_filter == "Has paper link":
    filtered = filtered[filtered["has_paper"]]
elif trace_filter == "Has patent link":
    filtered = filtered[filtered["has_patent"]]
elif trace_filter == "No traceable link":
    filtered = filtered[~filtered["has_paper"] & ~filtered["has_patent"]]

# ─────────────────────────────────────────────
# MAIN CONTENT
# ─────────────────────────────────────────────

st.title("🧬 SeqTrace — DSI Reuse Dashboard")
st.markdown("*Tracking downstream reuse of Digital Sequence Information across literature & patents · Plant sequences 2015–2023*")

# Show active filter notice
if any([accession_search, selected_organisms, selected_countries,
        year_range != (min_year, max_year), trace_filter != "All sequences"]):
    st.markdown(f'<div class="info-box">🔎 Filters active — showing <strong>{len(filtered)}</strong> of {len(sequences)} sequences</div>',
                unsafe_allow_html=True)

st.divider()

# ── TABS ─────────────────────────────────────
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(["📊 Overview", "📄 Literature", "⚖️ Patents", "🗂️ Data Table", "🌍 World Map", "🌿 Taxonomy"])

# ════════════════════════════════════════════
# TAB 1 — OVERVIEW
# ════════════════════════════════════════════
with tab1:

    # Stat cards
    col1, col2, col3, col4, col5, col6 = st.columns(6)
    with col1:
        st.metric("Sequences", len(filtered))
    with col2:
        st.metric("Organisms", filtered["scientific_name"].nunique())
    with col3:
        st.metric("With Papers", filtered["has_paper"].sum())
    with col4:
        st.metric("With Patents", filtered["has_patent"].sum())
    with col5:
        total = len(filtered)
        traceable = (filtered["has_paper"] | filtered["has_patent"]).sum()
        rate = f"{traceable/total*100:.1f}%" if total > 0 else "0%"
        st.metric("Traceable", rate)
    with col6:
        gap = total - traceable if total > 0 else 0
        st.metric("Gap", gap)

    st.divider()

    # Charts row 1
    col_a, col_b = st.columns(2)

    with col_a:
        st.markdown('<div class="section-header">Submissions Over Time (1999–2018)</div>', unsafe_allow_html=True)
        year_counts = filtered.groupby("year").size().reset_index(name="count")
        fig = px.bar(year_counts, x="year", y="count",
                     color_discrete_sequence=["#0070cc"])
        fig.update_layout(
            plot_bgcolor="white", paper_bgcolor="white",
            margin=dict(t=10, b=10, l=10, r=10),
            xaxis_title="", yaxis_title="Sequences",
            showlegend=False, height=280
        )
        fig.update_traces(marker_line_width=0)
        st.plotly_chart(theme_fig(fig), width='stretch')

    with col_b:
        st.markdown('<div class="section-header">Top Countries (1999–2018)</div>', unsafe_allow_html=True)
        country_counts = (
            filtered[filtered["country"] != "Unknown"]
            .groupby("country").size()
            .reset_index(name="count")
            .sort_values("count", ascending=True)
            .tail(12)
        )
        fig2 = px.bar(country_counts, x="count", y="country",
                      orientation="h", color_discrete_sequence=["#e05520"])
        fig2.update_layout(
            plot_bgcolor="white", paper_bgcolor="white",
            margin=dict(t=10, b=10, l=10, r=10),
            xaxis_title="Sequences", yaxis_title="",
            showlegend=False, height=280
        )
        fig2.update_traces(marker_line_width=0)
        st.plotly_chart(theme_fig(fig2), width='stretch')

    # Charts row 2
    col_c, col_d = st.columns(2)

    with col_c:
        st.markdown('<div class="section-header">Top Organisms</div>', unsafe_allow_html=True)
        org_counts = (
            filtered.groupby("scientific_name").size()
            .reset_index(name="count")
            .sort_values("count", ascending=True)
            .tail(12)
        )
        fig3 = px.bar(org_counts, x="count", y="scientific_name",
                      orientation="h", color_discrete_sequence=["#00a870"])
        fig3.update_layout(
            plot_bgcolor="white", paper_bgcolor="white",
            margin=dict(t=10, b=10, l=10, r=10),
            xaxis_title="Sequences", yaxis_title="",
            showlegend=False, height=340
        )
        fig3.update_traces(marker_line_width=0)
        st.plotly_chart(theme_fig(fig3), width='stretch')

    with col_d:
        st.markdown('<div class="section-header">Traceability Breakdown</div>', unsafe_allow_html=True)
        has_both   = (filtered["has_paper"] & filtered["has_patent"]).sum()
        paper_only = (filtered["has_paper"] & ~filtered["has_patent"]).sum()
        patent_only= (~filtered["has_paper"] & filtered["has_patent"]).sum()
        no_link    = (~filtered["has_paper"] & ~filtered["has_patent"]).sum()

        fig4 = go.Figure(data=[go.Pie(
            labels=["Patents only", "Papers only", "Both", "No link"],
            values=[patent_only, paper_only, has_both, no_link],
            hole=0.55,
            marker_colors=["#00a870", "#0070cc", "#8b44d4", "#d0dce8"],
        )])
        fig4.update_layout(
            margin=dict(t=10, b=10, l=10, r=10),
            showlegend=True, height=340,
            legend=dict(orientation="v", x=1.0, y=0.5)
        )
        fig4.update_traces(textinfo="percent+label", textfont_size=11)
        st.plotly_chart(theme_fig(fig4), width='stretch')

# ════════════════════════════════════════════
# TAB 2 — LITERATURE
# ════════════════════════════════════════════
with tab2:
    st.markdown('<div class="section-header">Literature Links Found via NCBI elink + EuropePMC</div>', unsafe_allow_html=True)

    # Filter paper_links to match current sequence filter
    filtered_papers = paper_links[
        paper_links["ena_accession"].isin(filtered["accession"])
    ]

    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Papers Found", filtered_papers["pmid"].nunique())
    with col2:
        st.metric("Sequence-Paper Links", len(filtered_papers))
    with col3:
        st.metric("Most Cited Paper", f"{int(filtered_papers['citation_count'].max()) if len(filtered_papers) > 0 else 0} citations")

    st.divider()

    if len(filtered_papers) > 0:
        col_a, col_b = st.columns(2)

        with col_a:
            st.markdown('<div class="section-header">Papers by Publication Year</div>', unsafe_allow_html=True)
            py = (filtered_papers.dropna(subset=["pub_year"])
                  .groupby("pub_year")["pmid"].nunique()
                  .reset_index(name="papers"))
            fig5 = px.bar(py, x="pub_year", y="papers",
                          color_discrete_sequence=["#8b44d4"])
            fig5.update_layout(
                plot_bgcolor="white", paper_bgcolor="white",
                margin=dict(t=10, b=10, l=10, r=10),
                xaxis_title="Year", yaxis_title="Papers",
                height=260
            )
            st.plotly_chart(theme_fig(fig5), width='stretch')

        with col_b:
            st.markdown('<div class="section-header">Most Linked Sequences</div>', unsafe_allow_html=True)
            top_linked = (filtered_papers.groupby(["ena_accession","scientific_name"])["pmid"]
                          .nunique().reset_index(name="papers")
                          .sort_values("papers", ascending=False).head(10))
            fig6 = px.bar(top_linked, x="papers", y="ena_accession",
                          orientation="h", hover_data=["scientific_name"],
                          color_discrete_sequence=["#0070cc"])
            fig6.update_layout(
                plot_bgcolor="white", paper_bgcolor="white",
                margin=dict(t=10, b=10, l=10, r=10),
                xaxis_title="Papers", yaxis_title="",
                height=260
            )
            st.plotly_chart(theme_fig(fig6), width='stretch')

        st.markdown('<div class="section-header">All Paper Links</div>', unsafe_allow_html=True)
        display_papers = filtered_papers[[
            "ena_accession", "scientific_name", "pmid",
            "title", "pub_year", "citation_count", "doi"
        ]].sort_values("citation_count", ascending=False)
        st.dataframe(display_papers, width='stretch', height=300)

        # Download
        csv = display_papers.to_csv(index=False).encode("utf-8")
        st.download_button("⬇️ Download literature links CSV",
                           csv, "seqtrace_papers.csv", "text/csv")
    else:
        st.info("No paper links found for the current filter selection.")

# ════════════════════════════════════════════
# TAB 3 — PATENTS
# ════════════════════════════════════════════
with tab3:
    st.markdown('<div class="section-header">Patent Links Found via NCBI patent[Properties] Search</div>', unsafe_allow_html=True)

    filtered_patents = patents[
        patents["scientific_name"].isin(filtered["scientific_name"])
    ]

    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Unique Patents", filtered_patents["patent_number"].nunique())
    with col2:
        st.metric("Patent Offices", filtered_patents["patent_office"].nunique())
    with col3:
        st.metric("Organisms in Patents", filtered_patents["scientific_name"].nunique())

    st.divider()

    if len(filtered_patents) > 0:
        col_a, col_b = st.columns(2)

        with col_a:
            st.markdown('<div class="section-header">Patents by Office</div>', unsafe_allow_html=True)
            po = (filtered_patents.groupby("patent_office")["patent_number"]
                  .nunique().reset_index(name="patents")
                  .sort_values("patents", ascending=False))
            office_labels = {"JP":"Japan","EP":"Europe","KR":"Korea","WO":"WIPO Intl","US":"USA"}
            po["office_name"] = po["patent_office"].map(office_labels).fillna(po["patent_office"])
            fig7 = px.pie(po, names="office_name", values="patents",
                          color_discrete_sequence=["#e05520","#0070cc","#8b44d4","#f0a500","#00a870"])
            fig7.update_layout(margin=dict(t=10,b=10,l=10,r=10), height=280)
            fig7.update_traces(textinfo="percent+label")
            st.plotly_chart(theme_fig(fig7), width='stretch')

        with col_b:
            st.markdown('<div class="section-header">Most Patented Organisms</div>', unsafe_allow_html=True)
            top_pat_org = (filtered_patents.groupby("scientific_name")["patent_number"]
                           .nunique().reset_index(name="patents")
                           .sort_values("patents", ascending=True).tail(10))
            fig8 = px.bar(top_pat_org, x="patents", y="scientific_name",
                          orientation="h", color_discrete_sequence=["#e05520"])
            fig8.update_layout(
                plot_bgcolor="white", paper_bgcolor="white",
                margin=dict(t=10,b=10,l=10,r=10),
                xaxis_title="Patents", yaxis_title="",
                height=280
            )
            st.plotly_chart(theme_fig(fig8), width='stretch')

        st.markdown('<div class="section-header">All Patent Links</div>', unsafe_allow_html=True)
        display_pat = filtered_patents[[
            "scientific_name", "patent_office", "patent_number",
            "patent_seq_acc", "patent_title"
        ]].drop_duplicates(subset=["patent_number","scientific_name"]).sort_values("patent_office")
        st.dataframe(display_pat, width='stretch', height=300)

        csv2 = display_pat.to_csv(index=False).encode("utf-8")
        st.download_button("⬇️ Download patent links CSV",
                           csv2, "seqtrace_patents_filtered.csv", "text/csv")
    else:
        st.info("No patent links found for the current filter selection.")

# ════════════════════════════════════════════
# TAB 4 — DATA TABLE
# ════════════════════════════════════════════
with tab4:
    st.markdown('<div class="section-header">Full Sequence Table (filtered)</div>', unsafe_allow_html=True)

    display_seq = filtered[[
        "accession", "scientific_name", "country",
        "year", "base_count", "has_paper", "has_patent"
    ]].rename(columns={
        "accession":      "Accession",
        "scientific_name":"Organism",
        "country":        "Country",
        "year":           "Year",
        "base_count":     "Base Count",
        "has_paper":      "Paper Link",
        "has_patent":     "Patent Link"
    })

    st.dataframe(display_seq, width='stretch', height=450)

    col1, col2 = st.columns(2)
    with col1:
        csv3 = display_seq.to_csv(index=False).encode("utf-8")
        st.download_button("⬇️ Download sequences CSV",
                           csv3, "seqtrace_sequences_filtered.csv", "text/csv")
    with col2:
        st.caption(f"Showing {len(display_seq)} sequences · {display_seq['Paper Link'].sum()} with papers · {display_seq['Patent Link'].sum()} with patents")

# ════════════════════════════════════════════
# TAB 5 — WORLD MAP
# ════════════════════════════════════════════
with tab5:
    st.markdown('<div class="section-header">Geographic Distribution of Sequence Submissions (1999–2018)</div>', unsafe_allow_html=True)
    st.markdown("Each country is shaded by how many plant sequences in our dataset were submitted from there. Hover over a country to see details.")

    st.divider()

    # Country name → ISO-3 mapping
    country_iso3 = {
        "Japan":       "JPN",
        "Brazil":      "BRA",
        "USA":         "USA",
        "Indonesia":   "IDN",
        "Russia":      "RUS",
        "Australia":   "AUS",
        "Taiwan":      "TWN",
        "Sweden":      "SWE",
        "Philippines": "PHL",
        "UK":          "GBR",
        "China":       "CHN",
        "South Korea": "KOR",
        "Germany":     "DEU",
        "France":      "FRA",
        "India":       "IND",
    }

    # Build country counts from filtered sequences
    country_counts = (
        filtered[filtered["country"].notna() & (filtered["country"] != "Unknown") & (filtered["country"] != "")]
        .groupby("country")
        .agg(
            sequences=("accession", "count"),
            organisms=("scientific_name", "nunique"),
            with_papers=("has_paper", "sum"),
            with_patents=("has_patent", "sum")
        )
        .reset_index()
    )
    country_counts["iso3"] = country_counts["country"].map(country_iso3)
    country_counts = country_counts[country_counts["iso3"].notna()]
    country_counts["traceable"] = country_counts["with_papers"] + country_counts["with_patents"]

    if len(country_counts) == 0:
        st.info("No country data available for the current filter selection.")
    else:
        # ── MAP 1: Sequences by country ──────────────
        fig_map = px.choropleth(
            country_counts,
            locations="iso3",
            locationmode="ISO-3",
            color="sequences",
            hover_name="country",
            custom_data=["organisms", "with_papers", "with_patents"],
            color_continuous_scale=[
                [0.0,  "#e8f4fd"],
                [0.15, "#a8d4f0"],
                [0.4,  "#4da6e0"],
                [0.7,  "#0070cc"],
                [1.0,  "#003d7a"]
            ],
            title="Sequence Submissions by Country",
            labels={"sequences": "Sequences"}
        )
        fig_map.update_traces(
            hovertemplate=(
                "<b>%{hovertext}</b><br>"
                "Sequences: %{z}<br>"
                "Organisms: %{customdata[0]}<br>"
                "With paper links: %{customdata[1]}<br>"
                "With patent links: %{customdata[2]}<extra></extra>"
            )
        )
        fig_map.update_layout(
            geo=dict(
                showframe=False,
                showcoastlines=True,
                coastlinecolor="#c0cfe0",
                showland=True,
                landcolor="#f0f4f8",
                showocean=True,
                oceancolor="#e8f0f8",
                showlakes=False,
                projection_type="natural earth",
                bgcolor="#f5f8fc",
            ),
            paper_bgcolor="#f5f8fc",
            plot_bgcolor="#f5f8fc",
            margin=dict(t=40, b=10, l=10, r=10),
            height=480,
            coloraxis_colorbar=dict(
                title="Sequences",
                thickness=14,
                len=0.6
            )
        )
        st.plotly_chart(theme_fig(fig_map), width='stretch')

        st.divider()

        # ── MAP 2: Traceability by country ───────────
        st.markdown('<div class="section-header">Traceability Rate by Country</div>', unsafe_allow_html=True)
        st.markdown("Countries shaded by what percentage of their sequences have at least one patent or paper link.")

        country_counts["trace_rate"] = (
            (country_counts["with_papers"] + country_counts["with_patents"])
            .clip(upper=country_counts["sequences"])
            / country_counts["sequences"] * 100
        ).round(1)

        fig_map2 = px.choropleth(
            country_counts,
            locations="iso3",
            locationmode="ISO-3",
            color="trace_rate",
            hover_name="country",
            custom_data=["sequences", "traceable"],
            color_continuous_scale=[
                [0.0,  "#fff0ee"],
                [0.3,  "#ffb3a0"],
                [0.6,  "#e05520"],
                [1.0,  "#7a1f00"]
            ],
            range_color=[0, 100],
            title="Traceability Rate by Country (%)",
            labels={"trace_rate": "Traceable (%)"}
        )
        fig_map2.update_traces(
            hovertemplate=(
                "<b>%{hovertext}</b><br>"
                "Traceability: %{z:.1f}%<br>"
                "Total sequences: %{customdata[0]}<br>"
                "Traceable: %{customdata[1]}<extra></extra>"
            )
        )
        fig_map2.update_layout(
            geo=dict(
                showframe=False,
                showcoastlines=True,
                coastlinecolor="#c0cfe0",
                showland=True,
                landcolor="#f0f4f8",
                showocean=True,
                oceancolor="#e8f0f8",
                projection_type="natural earth",
                bgcolor="#f5f8fc",
            ),
            paper_bgcolor="#f5f8fc",
            plot_bgcolor="#f5f8fc",
            margin=dict(t=40, b=10, l=10, r=10),
            height=480,
            coloraxis_colorbar=dict(
                title="Traceable %",
                thickness=14,
                len=0.6
            )
        )
        st.plotly_chart(theme_fig(fig_map2), width='stretch')

        st.divider()

        # ── COUNTRY SUMMARY TABLE ─────────────────────
        st.markdown('<div class="section-header">Country Summary Table</div>', unsafe_allow_html=True)
        display_countries = country_counts[[
            "country", "sequences", "organisms", "with_papers", "with_patents", "trace_rate"
        ]].rename(columns={
            "country":      "Country",
            "sequences":    "Sequences",
            "organisms":    "Organisms",
            "with_papers":  "Paper Links",
            "with_patents": "Patent Links",
            "trace_rate":   "Traceable %"
        }).sort_values("Sequences", ascending=False)

        st.dataframe(display_countries, width='stretch', height=300)

        csv4 = display_countries.to_csv(index=False).encode("utf-8")
        st.download_button("⬇️ Download country summary CSV",
                           csv4, "seqtrace_countries.csv", "text/csv")

# ════════════════════════════════════════════
# TAB 6 — TAXONOMY
# ════════════════════════════════════════════
with tab6:
    st.markdown('<div class="section-header">Taxonomic Distribution of Plant Sequences</div>', unsafe_allow_html=True)
    st.markdown("Explore which plant families and orders are represented in the dataset. The sunburst chart shows: Order → Family → Organism.")

    st.divider()

    # Load taxonomy table
    @st.cache_data
    def load_taxonomy():
        conn = sqlite3.connect(DB_PATH)
        tax = pd.read_sql("""
            SELECT t.tax_id, t.family, t.order_, t.class_, t.phylum,
                   s.scientific_name,
                   COUNT(s.accession) as seq_count,
                   COUNT(pl.ena_accession) as with_papers,
                   COUNT(pt.scientific_name) as with_patents
            FROM taxonomy t
            JOIN sequences s ON t.tax_id = s.tax_id
            LEFT JOIN paper_links pl ON pl.ena_accession = s.accession
            LEFT JOIN patents pt ON pt.scientific_name = s.scientific_name
            WHERE t.family != '' AND t.order_ != ''
            GROUP BY t.tax_id
        """, conn)
        conn.close()
        return tax

    tax_df = load_taxonomy()

    if len(tax_df) == 0:
        st.info("No taxonomy data found. Run the taxonomy fetch script first.")
    else:
        # ── SUNBURST: Order → Family → Organism ──────
        st.markdown('<div class="section-header">Sunburst — Order → Family → Organism</div>', unsafe_allow_html=True)

        # Build sunburst data: 3 levels
        # Level 1: Order
        # Level 2: Family (within order)
        # Level 3: Organism (within family)

        labels, parents, values, colors_list = [], [], [], []
        color_map = {}
        palette = px.colors.qualitative.Set3 + px.colors.qualitative.Pastel

        # Add root
        labels.append("All Plants")
        parents.append("")
        values.append(int(tax_df["seq_count"].sum()))

        # Add orders
        orders = tax_df.groupby("order_")["seq_count"].sum().reset_index()
        for i, row in orders.iterrows():
            labels.append(row["order_"])
            parents.append("All Plants")
            values.append(int(row["seq_count"]))
            color_map[row["order_"]] = palette[i % len(palette)]

        # Add families
        families = tax_df.groupby(["order_","family"])["seq_count"].sum().reset_index()
        for _, row in families.iterrows():
            key = f"{row['family']} ({row['order_']})"
            labels.append(key)
            parents.append(row["order_"])
            values.append(int(row["seq_count"]))

        # Add organisms
        for _, row in tax_df.iterrows():
            fam_key = f"{row['family']} ({row['order_']})"
            labels.append(row["scientific_name"])
            parents.append(fam_key)
            values.append(int(row["seq_count"]))

        fig_sun = go.Figure(go.Sunburst(
            labels=labels,
            parents=parents,
            values=values,
            branchvalues="total",
            hovertemplate="<b>%{label}</b><br>Sequences: %{value}<br>Share: %{percentRoot:.1%}<extra></extra>",
            maxdepth=3,
            insidetextorientation="radial",
            marker=dict(
                colorscale="Viridis",
                line=dict(color="white", width=1)
            )
        ))
        fig_sun.update_layout(
            margin=dict(t=20, b=20, l=20, r=20),
            height=560,
            paper_bgcolor="#f5f8fc",
        )
        st.plotly_chart(theme_fig(fig_sun), width='stretch')

        st.divider()

        # ── BAR: Top families ─────────────────────────
        col_a, col_b = st.columns(2)

        with col_a:
            st.markdown('<div class="section-header">Top Plant Families by Sequence Count</div>', unsafe_allow_html=True)
            fam_counts = (tax_df.groupby("family")["seq_count"]
                          .sum().reset_index()
                          .sort_values("seq_count", ascending=True)
                          .tail(12))
            fig_fam = px.bar(fam_counts, x="seq_count", y="family",
                             orientation="h",
                             color="seq_count",
                             color_continuous_scale="Viridis",
                             labels={"seq_count":"Sequences","family":"Family"})
            fig_fam.update_layout(
                plot_bgcolor="white", paper_bgcolor="white",
                margin=dict(t=10,b=10,l=10,r=10),
                height=360, showlegend=False,
                coloraxis_showscale=False
            )
            st.plotly_chart(theme_fig(fig_fam), width='stretch')

        with col_b:
            st.markdown('<div class="section-header">Top Orders by Sequence Count</div>', unsafe_allow_html=True)
            ord_counts = (tax_df.groupby("order_")["seq_count"]
                          .sum().reset_index()
                          .sort_values("seq_count", ascending=True)
                          .tail(12))
            fig_ord = px.bar(ord_counts, x="seq_count", y="order_",
                             orientation="h",
                             color="seq_count",
                             color_continuous_scale="Tealgrn",
                             labels={"seq_count":"Sequences","order_":"Order"})
            fig_ord.update_layout(
                plot_bgcolor="white", paper_bgcolor="white",
                margin=dict(t=10,b=10,l=10,r=10),
                height=360, showlegend=False,
                coloraxis_showscale=False
            )
            st.plotly_chart(theme_fig(fig_ord), width='stretch')

        st.divider()

        # ── TRACEABILITY BY FAMILY ────────────────────
        st.markdown('<div class="section-header">Traceability Rate by Plant Family</div>', unsafe_allow_html=True)
        st.markdown("Which families have the best downstream traceability?")

        fam_trace = (tax_df.groupby("family")
                     .agg(sequences=("seq_count","sum"),
                          with_papers=("with_papers","sum"),
                          with_patents=("with_patents","sum"))
                     .reset_index())
        fam_trace["traceable"] = (fam_trace["with_papers"] + fam_trace["with_patents"]).clip(upper=fam_trace["sequences"])
        fam_trace["trace_pct"] = (fam_trace["traceable"] / fam_trace["sequences"] * 100).round(1)
        fam_trace = fam_trace[fam_trace["sequences"] >= 2].sort_values("trace_pct", ascending=True)

        fig_trace = px.bar(fam_trace, x="trace_pct", y="family",
                           orientation="h",
                           color="trace_pct",
                           color_continuous_scale=[[0,"#ffe8e0"],[0.5,"#e05520"],[1.0,"#7a1f00"]],
                           range_color=[0,100],
                           labels={"trace_pct":"Traceable %","family":"Family"},
                           hover_data=["sequences","with_papers","with_patents"])
        fig_trace.update_layout(
            plot_bgcolor="white", paper_bgcolor="white",
            margin=dict(t=10,b=10,l=10,r=10),
            height=max(300, len(fam_trace)*28),
            coloraxis_showscale=False
        )
        st.plotly_chart(theme_fig(fig_trace), width='stretch')

        st.divider()

        # ── TAXONOMY SUMMARY TABLE ────────────────────
        st.markdown('<div class="section-header">Full Taxonomy Table</div>', unsafe_allow_html=True)
        display_tax = tax_df[[
            "scientific_name","family","order_","class_","phylum",
            "seq_count","with_papers","with_patents"
        ]].rename(columns={
            "scientific_name": "Organism",
            "family":          "Family",
            "order_":          "Order",
            "class_":          "Class",
            "phylum":          "Phylum",
            "seq_count":       "Sequences",
            "with_papers":     "Paper Links",
            "with_patents":    "Patent Links"
        }).sort_values("Sequences", ascending=False)

        st.dataframe(display_tax, width='stretch', height=320)

        csv5 = display_tax.to_csv(index=False).encode("utf-8")
        st.download_button("⬇️ Download taxonomy table CSV",
                           csv5, "seqtrace_taxonomy.csv", "text/csv")