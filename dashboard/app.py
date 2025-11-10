import os
import time
import sqlite3
import shutil
import json
from pathlib import Path
from typing import Optional, Dict

import pandas as pd
import streamlit as st
import altair as alt


BASE_DIR = Path(__file__).resolve().parent.parent
FINAL_REPORT_DIR = BASE_DIR / "final report"
SCHEMA_PATH = FINAL_REPORT_DIR / "Schema_Group33.sql"
DATA_PATH = FINAL_REPORT_DIR / "Data_Group33.sql"
DB_PATH = FINAL_REPORT_DIR / "final_report.db"


def ensure_db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    # If target DB does not exist, try to reuse an existing prebuilt DB (e.g., tdf.db)
    if not DB_PATH.exists():
        alt_candidates = [
            BASE_DIR / "final report" / "final_report.db",  # prebuilt in expected location
            BASE_DIR / "tdf.db",                             # project-level DB
            BASE_DIR.parent / "tdf.db",                      # workspace-level DB
        ]
        for cand in alt_candidates:
            try:
                if cand.exists():
                    shutil.copy2(cand, DB_PATH)
                    break
            except Exception:
                # Best-effort; if copy fails we will initialize from SQL below
                pass

    initializing = not DB_PATH.exists()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")

    if initializing:
        # Create schema
        if SCHEMA_PATH.exists():
            sql = SCHEMA_PATH.read_text(encoding="utf-8")
            # Defensive fix: some FK references in Exit may mismatch; execute line-by-line
            cursor = conn.cursor()
            for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
                try:
                    cursor.execute(stmt)
                except sqlite3.Error:
                    # Skip problematic statement; schema is sufficient for dashboard without Exit
                    pass
            conn.commit()

        # Load data
        if DATA_PATH.exists():
            data_sql = DATA_PATH.read_text(encoding="utf-8")
            cursor = conn.cursor()
            # executescript handles multiple INSERTs efficiently
            try:
                cursor.executescript(data_sql)
                conn.commit()
            except sqlite3.Error as e:
                # Try chunked execution to survive partial issues
                for chunk in data_sql.split(";\n"):
                    stmt = chunk.strip()
                    if not stmt:
                        continue
                    try:
                        cursor.execute(stmt)
                    except sqlite3.Error:
                        pass
                conn.commit()

    return conn


def get_df(conn: sqlite3.Connection, query: str, params: Optional[tuple] = None) -> pd.DataFrame:
    return pd.read_sql_query(query, conn, params=params)


def seconds_to_hms(seconds: int) -> str:
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def load_e_points() -> Dict[str, str]:
    """Load textual descriptions for E1–E15 from e_points.json if present."""
    # The extraction tool wrote a human-friendly file; we'll parse by markers
    p = BASE_DIR / "dashboard" / "e_points.json"
    if not p.exists():
        return {}
    try:
        text = p.read_text(encoding="utf-8")
    except Exception:
        return {}

    result: Dict[str, str] = {}
    current = None
    buf = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("=== E") and line.endswith("==="):
            # flush previous
            if current and buf:
                result[current] = "\n".join(buf).strip()
            current = line.replace("=", "").strip()
            buf = []
        else:
            if current:
                buf.append(line)
    if current and buf:
        result[current] = "\n".join(buf).strip()
    return result


def render_evaluation(conn: sqlite3.Connection):
    """Render Evaluation E1–E15 page with visualizations and English explanations."""
    st.header("Evaluation E1–E15")

    tabs = st.tabs([
        "E1 GC pivot day",
        "E2 Stage in focus",
        "E3 Team burden",
        "E4 Parallel classifications",
        "E5 Mountain contours",
        "E6 Speed ratio",
        "E7 Bonuses & counterfactuals",
        "E8 Participation by nation",
        "E9 National outcomes",
        "E10 Temporal GC",
        "E11 Time trials",
        "E12 Consistent top-10",
        "E13 Team depth",
        "E14 Top-10 by team",
        "E15 Longest day",
    ])

    # Common data
    stages = get_df(conn, "SELECT stage_day, start_location, finish_location, length, type FROM Stage ORDER BY stage_day")
    results = get_df(conn, """
        SELECT r.stage_day, r.rank,
               (r.time - r.bonus + r.penalty) AS adj_time,
               r.bonus, r.penalty,
               rd.bib, rd.rider_name, rd.team_name, rd.country_code
        FROM Result r
        JOIN Rider rd ON rd.bib = r.rider_bib
        ORDER BY r.stage_day, r.rank
    """)
    riders = get_df(conn, "SELECT bib, rider_name, team_name, dob, country_code FROM Rider ORDER BY rider_name")
    teams = get_df(conn, "SELECT team_name, country_code FROM Team ORDER BY team_name")
    country = get_df(conn, "SELECT country_code, country_name FROM Country")

    # Helper maps
    cc_to_name = {row.country_code: row.country_name for _, row in country.iterrows()} if not country.empty else {}

    # E1 GC pivot day
    with tabs[0]:
        st.subheader("E1. GC leaderboard with pivotal stage")
        if results.empty:
            st.info("No results available.")
        else:
            # cumulative time per rider per stage
            df = results[["stage_day", "bib", "rider_name", "team_name", "adj_time"]].copy()
            df.sort_values(["bib", "stage_day"], inplace=True)
            df["cum_time"] = df.groupby("bib")["adj_time"].cumsum()
            # rank per stage by cum_time
            def rank_stage(g):
                g = g.sort_values("cum_time")
                g["gc_rank"] = range(1, len(g) + 1)
                return g
            ranked = df.groupby("stage_day", as_index=False).apply(rank_stage).reset_index(drop=True)
            # user selection
            riders_opts = ranked[["bib", "rider_name", "team_name"]].drop_duplicates()
            label_map = {f"{r.rider_name} ({r.team_name})": int(r.bib) for _, r in riders_opts.iterrows()}
            label = st.selectbox("Choose a contender", list(label_map.keys())) if label_map else None
            if label:
                sel_bib = label_map[label]
                rd = ranked[ranked["bib"] == sel_bib].sort_values("stage_day").copy()
                rd["rank_change"] = rd["gc_rank"].diff().fillna(0)
                rd["abs_change"] = rd["rank_change"].abs()
                pivot_row = rd.loc[rd["abs_change"].idxmax()] if not rd.empty else None
                c1, c2 = st.columns(2)
                with c1:
                    st.line_chart(rd.set_index("stage_day")["cum_time"], height=220)
                with c2:
                    st.line_chart(rd.set_index("stage_day")["gc_rank"], height=220)
                if pivot_row is not None:
                    st.success(f"Pivotal stage: {pivot_row['stage_day']} (GC rank changed by {int(pivot_row['rank_change'])})")
                st.dataframe(rd[["stage_day", "cum_time", "gc_rank", "rank_change"]], use_container_width=True)

    # E2 Stage in focus
    with tabs[1]:
        st.subheader("E2. A stage in focus")
        stage_sel = st.selectbox("Select a stage", stages["stage_day"].tolist()) if not stages.empty else None
        if stage_sel:
            info = stages[stages["stage_day"] == stage_sel]
            st.table(info)
            sr = results[results["stage_day"] == stage_sel].copy()
            if sr.empty:
                st.info("No results for selected stage.")
            else:
                sr["adj_hms"] = sr["adj_time"].apply(lambda x: seconds_to_hms(int(x)))
                top10 = sr.nsmallest(10, "rank")
                bar = alt.Chart(top10).mark_bar().encode(
                    x=alt.X('adj_time:Q', title='Adjusted time (s)'),
                    y=alt.Y('rider_name:N', sort='-x'),
                    color=alt.Color('team_name:N', legend=None),
                    tooltip=['rider_name', 'team_name', 'rank', 'adj_hms']
                ).properties(height=280)
                st.altair_chart(bar, use_container_width=True)
                team_counts = top10.groupby("team_name").size().reset_index(name="top10_count").sort_values("top10_count", ascending=False)
                st.caption("Teams appearing in top ten (that day)")
                st.table(team_counts)

    # E3 Team burden and contribution
    with tabs[2]:
        st.subheader("E3. Team burden and contribution")
        if results.empty:
            st.info("No results available.")
        else:
            team_total = results.groupby("team_name")["adj_time"].sum().reset_index().sort_values("adj_time")
            st.table(team_total)
            team_sel = st.selectbox("Select a team to open details", team_total["team_name"].tolist()) if not team_total.empty else None
            if team_sel:
                by_rider = results[results["team_name"] == team_sel].groupby(["bib", "rider_name"])["adj_time"].sum().reset_index().sort_values("adj_time")
                st.caption("Rider contributions (sum adjusted time)")
                st.table(by_rider)
                per_stage = results[results["team_name"] == team_sel].groupby("stage_day")["adj_time"].sum().reset_index().sort_values("stage_day")
                line = alt.Chart(per_stage).mark_line(point=True).encode(x='stage_day:T', y='adj_time:Q', tooltip=['stage_day', 'adj_time']).properties(height=260)
                st.altair_chart(line, use_container_width=True)

    # E4 Parallel classifications
    with tabs[3]:
        st.subheader("E4. GC vs Young vs Mountain proxy")
        first_day_df = get_df(conn, "SELECT MIN(stage_day) AS first_day FROM Stage")
        first_day = first_day_df.loc[0, "first_day"] if not first_day_df.empty else None
        base = results.groupby(["bib", "rider_name", "team_name"])["adj_time"].sum().reset_index(name="gc_total")
        # Young filter (<=25 at race start)
        young_mask = pd.Series([False] * len(base))
        if first_day is not None and not riders.empty:
            dob_map = {int(r.bib): r.dob for _, r in riders.iterrows()}
            ages = []
            for _, row in base.iterrows():
                dob = dob_map.get(int(row.bib))
                try:
                    age = (pd.Timestamp(first_day) - pd.Timestamp(dob)).days / 365.25 if dob else 100
                except Exception:
                    age = 100
                ages.append(age)
            young_mask = pd.Series([a <= 25 for a in ages])
        base["young_total"] = base["gc_total"]
        base.loc[~young_mask, "young_total"] = None
        # Mountain-only proxy
        mountain_days = stages[stages["type"].str.contains("mountain", case=False, na=False)]["stage_day"].tolist() if not stages.empty else []
        mountain_res = results[results["stage_day"].isin(mountain_days)]
        mountain = mountain_res.groupby(["bib", "rider_name", "team_name"])["adj_time"].sum().reset_index(name="mountain_total")
        merged = base.merge(mountain, on=["bib", "rider_name", "team_name"], how="left")
        st.dataframe(merged.sort_values("gc_total").head(30), use_container_width=True)

    # E5 Mountain contours
    with tabs[4]:
        st.subheader("E5. Mountain podiums and gaps")
        m_days = stages[stages["type"].str.contains("mountain", case=False, na=False)]["stage_day"].tolist() if not stages.empty else []
        m_res = results[results["stage_day"].isin(m_days)].copy()
        if m_res.empty:
            st.info("No mountain stage results.")
        else:
            podiums = m_res[m_res["rank"] <= 3].groupby(["bib", "rider_name"]).size().reset_index(name="podium_count").sort_values("podium_count", ascending=False)
            # winner time per stage
            winners = m_res.loc[m_res.groupby("stage_day")["adj_time"].idxmin(), ["stage_day", "adj_time"]].rename(columns={"adj_time": "win_time"})
            m_res = m_res.merge(winners, on="stage_day", how="left")
            m_res["gap"] = m_res["adj_time"] - m_res["win_time"]
            gaps = m_res.groupby(["bib", "rider_name"])['gap'].mean().reset_index().sort_values('gap')
            st.caption("Podium frequency on Mountain stages")
            st.table(podiums.head(20))
            st.caption("Mean time gap to winner (Mountain stages)")
            st.table(gaps.head(20))

    # E6 Speed ratio
    with tabs[5]:
        st.subheader("E6. Speed ratio by stage type")
        if stages.empty or results.empty:
            st.info("No data.")
        else:
            sr = results.merge(stages, on="stage_day")
            sr["speed_ratio_rider"] = sr["length"] / sr["adj_time"]
            rider_speed = sr.groupby(["rider_name", "type"])['speed_ratio_rider'].mean().reset_index()
            team_sr = sr.groupby(["team_name", "stage_day"])['adj_time'].sum().reset_index().merge(stages, on="stage_day")
            team_sr["speed_ratio_team"] = team_sr["length"] / team_sr["adj_time"]
            team_speed = team_sr.groupby(["team_name", "type"])['speed_ratio_team'].mean().reset_index()
            c1, c2 = st.columns(2)
            with c1:
                chart = alt.Chart(rider_speed).mark_point().encode(x='type:N', y='speed_ratio_rider:Q', color='rider_name:N', tooltip=['rider_name','type','speed_ratio_rider']).properties(height=280)
                st.altair_chart(chart, use_container_width=True)
            with c2:
                chart2 = alt.Chart(team_speed).mark_point().encode(x='type:N', y='speed_ratio_team:Q', color='team_name:N', tooltip=['team_name','type','speed_ratio_team']).properties(height=280)
                st.altair_chart(chart2, use_container_width=True)

    # E7 Bonuses, penalties, counterfactuals
    with tabs[6]:
        st.subheader("E7. Bonuses, penalties, counterfactuals")
        base = results.groupby(["bib", "rider_name", "team_name"]).agg(
            total_time=("adj_time", "sum"),
            bonuses=("bonus", "sum"),
            penalties=("penalty", "sum")
        ).reset_index()
        base["no_bonuses"] = base["total_time"] + base["bonuses"]
        base["no_penalties"] = base["total_time"] - base["penalties"]
        st.caption("Cumulative bonuses and penalties per rider")
        st.dataframe(base.sort_values("total_time").head(30), use_container_width=True)
        toggle = st.radio("Counterfactual leaderboard", options=["Baseline (adj)", "Remove bonuses", "Remove penalties"], index=0)
        col = "total_time" if toggle.startswith("Baseline") else ("no_bonuses" if toggle.startswith("Remove bonuses") else "no_penalties")
        lb = base.sort_values(col).head(20)
        chart = alt.Chart(lb).mark_bar().encode(x=alt.X(f"{col}:Q", title=col.replace("_"," ")), y=alt.Y('rider_name:N', sort='-x'), color=alt.Color('team_name:N', legend=None), tooltip=['rider_name','team_name',col]).properties(height=360)
        st.altair_chart(chart, use_container_width=True)

    # E8 Participation by nation
    with tabs[7]:
        st.subheader("E8. Participation by nation")
        team_cnt = teams.groupby("country_code").size().reset_index(name="team_count")
        rider_cnt = riders.groupby("country_code").size().reset_index(name="rider_count")
        merged = team_cnt.merge(rider_cnt, on="country_code", how="outer").fillna(0)
        merged["country_name"] = merged["country_code"].map(cc_to_name)
        st.table(merged.sort_values(["team_count", "rider_count"], ascending=False))
        csel = st.selectbox("Choose a country", merged["country_code"].tolist()) if not merged.empty else None
        if csel:
            rlist = riders[riders["country_code"] == csel][["rider_name", "team_name"]].sort_values("rider_name")
            st.caption(f"Riders and teams – {cc_to_name.get(csel, csel)}")
            st.table(rlist)

    # E9 National outcomes
    with tabs[8]:
        st.subheader("E9. National outcomes")
        # GC ranks at end
        gc = results.groupby(["bib", "rider_name", "team_name", "country_code"])['adj_time'].sum().reset_index(name="total")
        gc = gc.sort_values("total")
        gc["gc_rank"] = range(1, len(gc) + 1)
        best_rank = gc.groupby("country_code")["gc_rank"].min().reset_index(name="best_gc_rank")
        wins = results[results["rank"] == 1].groupby("country_code").size().reset_index(name="wins")
        podiums = results[results["rank"] <= 3].groupby("country_code").size().reset_index(name="podiums")
        out = best_rank.merge(wins, on="country_code", how="left").merge(podiums, on="country_code", how="left").fillna(0)
        out["country_name"] = out["country_code"].map(cc_to_name)
        st.table(out.sort_values(["best_gc_rank", "wins"]))

    # E10 Temporal GC storyline
    with tabs[9]:
        st.subheader("E10. Temporal GC storyline")
        df = results[["stage_day", "bib", "rider_name", "team_name", "adj_time"]].copy()
        df.sort_values(["bib", "stage_day"], inplace=True)
        df["cum_time"] = df.groupby("bib")["adj_time"].cumsum()
        final = df.groupby(["bib", "rider_name", "team_name"]).tail(1).sort_values("cum_time").head(5)[["bib", "rider_name", "team_name"]]
        top_bibs = final["bib"].tolist()
        lens = df[df["bib"].isin(top_bibs)]
        line = alt.Chart(lens).mark_line(point=True).encode(x='stage_day:T', y='cum_time:Q', color='rider_name:N', tooltip=['stage_day','rider_name','cum_time']).properties(height=320)
        st.altair_chart(line, use_container_width=True)
        # mark mountain stages
        if not stages.empty:
            m = stages[stages["type"].str.contains("mountain", case=False, na=False)]["stage_day"].tolist()
            st.caption(f"Mountain stages highlighted: {len(m)}")

    # E11 Time trials
    with tabs[10]:
        st.subheader("E11. Against the clock (ITT)")
        itt = stages[stages["type"].str.contains("itt", case=False, na=False)].copy()
        if itt.empty:
            st.info("No ITT stages identified.")
        else:
            # winner per ITT stage
            win = results[results["rank"] == 1][["stage_day", "rider_name"]]
            itt = itt.merge(win, on="stage_day", how="left")
            st.table(itt[["stage_day", "length", "rider_name"]].rename(columns={"rider_name": "winner"}))

    # E12 Consistency near the front
    with tabs[11]:
        st.subheader("E12. Consistency near the front")
        top10 = results[results["rank"] <= 10]
        freq = top10.groupby(["bib", "rider_name"]).size().reset_index(name="top10_count").sort_values("top10_count", ascending=False)
        st.table(freq.head(30))
        sel = st.selectbox("Select rider to list contributing stages", freq["rider_name"].tolist()) if not freq.empty else None
        if sel:
            bib = int(freq[freq["rider_name"] == sel]["bib"].iloc[0])
            entries = top10[top10["bib"] == bib].merge(stages, on="stage_day", how="left").sort_values("stage_day")
            st.table(entries[["stage_day", "rank", "type"]])

    # E13 Depth of squads
    with tabs[12]:
        st.subheader("E13. Depth of squads")
        depth = riders.groupby("team_name")["bib"].nunique().reset_index(name="distinct_riders").sort_values("distinct_riders", ascending=False)
        st.table(depth)
        tsel = st.selectbox("Select team to view roster", depth["team_name"].tolist()) if not depth.empty else None
        if tsel:
            roster = riders[riders["team_name"] == tsel][["rider_name", "country_code"]].copy()
            roster["country_name"] = roster["country_code"].map(cc_to_name)
            st.table(roster.sort_values("rider_name"))

    # E14 Top-ten intensity by team
    with tabs[13]:
        st.subheader("E14. Top-ten intensity by team")
        tt = results[results["rank"] <= 10].merge(stages, on="stage_day")
        agg = tt.groupby("team_name").size().reset_index(name="top10_total").sort_values("top10_total", ascending=False)
        st.table(agg)
        tsel2 = st.selectbox("Select team for breakdown", agg["team_name"].tolist()) if not agg.empty else None
        if tsel2:
            br = tt[tt["team_name"] == tsel2].groupby("type").size().reset_index(name="count")
            st.caption("Breakdown by stage type")
            st.table(br)
            st.caption("Linked stages and riders")
            st.table(tt[tt["team_name"] == tsel2][["stage_day", "rider_name", "rank", "type"]].sort_values(["stage_day", "rank"]))

    # E15 Longest day
    with tabs[14]:
        st.subheader("E15. The longest day")
        if stages.empty:
            st.info("No stages available.")
        else:
            longest = stages.sort_values("length", ascending=False).iloc[0]
            st.table(pd.DataFrame({
                "stage_day": [longest.stage_day],
                "type": [longest.type],
                "start": [longest.start_location],
                "finish": [longest.finish_location],
                "length": [longest.length],
            }))
            sr = results[results["stage_day"] == longest.stage_day].copy()
            if not sr.empty:
                sr["adj_hms"] = sr["adj_time"].apply(lambda x: seconds_to_hms(int(x)))
                st.table(sr.nsmallest(10, "rank")[['rank','rider_name','team_name','adj_hms']])


def app():
    st.set_page_config(page_title="Tour de France Dashboard (Group33)", layout="wide")
    st.title("Tour de France Dashboard — Group33")
    st.caption("Implements Task 3.3: drilldowns, classification comparison, aggregates, country analysis")

    conn = ensure_db()

    # CSS animation styles
    st.markdown(
        """
        <style>
        .fade-in { animation: fadeIn 0.6s ease-in; }
        .fade-cycle { animation: fadeCycle var(--fade-duration, 0.6s) ease-in-out; }
        @keyframes fadeIn { from { opacity: 0; } to { opacity: 1; } }
        @keyframes fadeCycle { 0% { opacity: 0; } 15% { opacity: 1; } 85% { opacity: 1; } 100% { opacity: 0; } }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # Sidebar filters
    st.sidebar.header("Filters")
    st.sidebar.caption("Tip: Multi-select stages and teams; rider supports keyword search. Click 'Clear filters' to reset.")

    # Stage selectors (multi-select + type filter)
    stage_days_all = get_df(conn, "SELECT stage_day FROM Stage ORDER BY stage_day")["stage_day"].tolist()
    stage_types_all = get_df(conn, "SELECT DISTINCT type FROM Stage ORDER BY type")["type"].tolist()
    selected_stage_days = st.sidebar.multiselect("Select stage dates (multi-select)", stage_days_all, default=[], key="stage_days")
    selected_stage_types = st.sidebar.multiselect("Select stage types", stage_types_all, default=[], key="stage_types")

    # Rider selector with search + single select
    riders_df = get_df(conn, "SELECT bib, rider_name, team_name FROM Rider ORDER BY rider_name")
    rider_search = st.sidebar.text_input("Rider name keywords", value="", key="rider_search")
    filtered_riders_df = riders_df
    if rider_search:
        filtered_riders_df = riders_df[riders_df["rider_name"].str.contains(rider_search, case=False, na=False)]
    # If teams selected, limit riders to those teams
    teams_all = get_df(conn, "SELECT team_name FROM Team ORDER BY team_name")["team_name"].tolist()
    selected_teams = st.sidebar.multiselect("Select teams (multi-select)", teams_all, default=[], key="team_names")
    if selected_teams:
        filtered_riders_df = filtered_riders_df[filtered_riders_df["team_name"].isin(selected_teams)]

    # Create user-friendly labels with bib for disambiguation
    rider_label_map = {f"{row['rider_name']} (#{int(row['bib'])})": int(row['bib']) for _, row in filtered_riders_df.iterrows()}
    rider_labels = ["Not selected"] + list(rider_label_map.keys())
    selected_rider_label = st.sidebar.selectbox("Select rider", rider_labels, index=0, key="rider_label")
    selected_rider_bib = rider_label_map.get(selected_rider_label)

    # Reset filters button
    if st.sidebar.button("Clear filters"):
        for k in ["stage_days", "stage_types", "rider_search", "rider_label", "team_names"]:
            if k in st.session_state:
                del st.session_state[k]
        # Force UI to show defaults
        selected_stage_days = []
        selected_stage_types = []
        selected_rider_bib = None
        selected_rider_label = "Not selected"
        selected_teams = []

    # Auto-play controls (animations)
    auto_play = st.sidebar.checkbox("Auto-play stages", value=False)
    interval_sec = st.sidebar.slider("Playback interval (s)", min_value=0.1, max_value=2.0, value=0.3, step=0.1)
    fade_mode = st.sidebar.radio("Playback animation", options=["Off", "Fade-in", "Fade-in/out"], index=2)

    # Convenience: treat first selected stage as the focus for detail
    selected_stage: Optional[str] = selected_stage_days[0] if selected_stage_days else None
    source_days = selected_stage_days if selected_stage_days else stage_days_all

    # Reset carousel index when filter source changes to avoid out-of-bounds or no updates
    sig = tuple(source_days)
    if st.session_state.get("source_sig") != sig:
        st.session_state["source_sig"] = sig
        st.session_state["play_idx"] = 0
    if auto_play and source_days:
        play_idx = st.session_state.get("play_idx", 0)
        selected_stage = source_days[play_idx % len(source_days)]

    # Page mode selection
    mode = st.sidebar.radio("View", options=["Overview", "Evaluation E1–E15"], index=0)

    # Route to evaluation page when chosen
    if mode == "Evaluation E1–E15":
        render_evaluation(conn)
        return

    # Single-page layout: overview + charts
    st.subheader("Overview")
    counts = get_df(conn, """
        SELECT 
          (SELECT COUNT(*) FROM Rider) AS rider_count,
          (SELECT COUNT(*) FROM Team) AS team_count,
          (SELECT COUNT(*) FROM Stage) AS stage_count,
          (SELECT COUNT(*) FROM Result) AS result_rows
    """)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Riders", int(counts.loc[0, "rider_count"]))
    c2.metric("Teams", int(counts.loc[0, "team_count"]))
    c3.metric("Stages", int(counts.loc[0, "stage_count"]))
    c4.metric("Result rows", int(counts.loc[0, "result_rows"]))

    # Stage type distribution (donut)
    st.subheader("Stage type distribution")
    type_df = get_df(conn, "SELECT type, COUNT(*) AS cnt FROM Stage GROUP BY type ORDER BY cnt DESC")
    if not type_df.empty:
        pie = alt.Chart(type_df).mark_arc(innerRadius=60).encode(
            theta=alt.Theta(field='cnt', type='quantitative'),
            color=alt.Color(field='type', type='nominal'),
            tooltip=['type', 'cnt']
        ).properties(height=280)
        st.altair_chart(pie, use_container_width=True)

        st.divider()

    st.subheader("Stage details and rankings (Top 10, animated)")
    if selected_stage:
        stage_info = get_df(conn, """
            SELECT stage_day, start_location, finish_location, length, type
            FROM Stage WHERE stage_day = ?
        """, (selected_stage,))
        st.table(stage_info)
        # Apply team filter when present
        base_sql = (
            "SELECT r.rank, r.time - r.bonus + r.penalty AS adj_time_seconds,\n"
            "       rd.rider_name, rd.team_name\n"
            "FROM Result r\n"
            "JOIN Rider rd ON rd.bib = r.rider_bib\n"
            "WHERE r.stage_day = ?"
        )
        params = [selected_stage]
        if selected_teams:
            placeholders = ",".join(["?"] * len(selected_teams))
            base_sql += f" AND rd.team_name IN ({placeholders})"
            params.extend(selected_teams)
        base_sql += " ORDER BY r.rank ASC"
        stage_results = get_df(conn, base_sql, tuple(params))
        if not stage_results.empty:
            top10 = stage_results.head(10).copy()
            top10["adj_time_hms"] = top10["adj_time_seconds"].apply(lambda x: seconds_to_hms(int(x)))
            bar = alt.Chart(top10).mark_bar().encode(
                x=alt.X('adj_time_seconds:Q', title='Adjusted time (s)'),
                y=alt.Y('rider_name:N', sort='-x', title='Rider'),
                color=alt.Color('team_name:N', legend=None),
                tooltip=['rider_name', 'team_name', 'rank', 'adj_time_hms']
            ).properties(height=320)
            # Animation wrapper (carousel-related charts only)
            if fade_mode == "Fade-in":
                st.markdown('<div class="fade-in">', unsafe_allow_html=True)
            elif fade_mode == "Fade-in/out":
                st.markdown(f'<div class="fade-cycle" style="--fade-duration: {interval_sec}s;">', unsafe_allow_html=True)
            else:
                st.markdown('<div>', unsafe_allow_html=True)
            st.altair_chart(bar, use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)
            st.dataframe(stage_results, use_container_width=True)
        else:
            st.info("No results for this stage.")
    else:
        st.info("No stage selected: choose one or more stages from the left; if auto-play is enabled, charts will update automatically.")

        st.divider()

    st.subheader("Rider stage timeline (line)")
    if selected_rider_bib is not None:
        base_sql = (
            "SELECT r.stage_day, r.rank, (r.time - r.bonus + r.penalty) AS adj_time_seconds\n"
            "FROM Result r\n"
            "JOIN Stage s ON s.stage_day = r.stage_day\n"
            "WHERE r.rider_bib = ?"
        )
        params = [selected_rider_bib]
        if selected_stage_days:
            placeholders = ",".join(["?"] * len(selected_stage_days))
            base_sql += f" AND r.stage_day IN ({placeholders})"
            params.extend(selected_stage_days)
        if selected_stage_types:
            placeholders = ",".join(["?"] * len(selected_stage_types))
            base_sql += f" AND s.type IN ({placeholders})"
            params.extend(selected_stage_types)
        base_sql += " ORDER BY r.stage_day"
        rider_timeline = get_df(conn, base_sql, tuple(params))
        if not rider_timeline.empty:
            rider_timeline["adj_time_hms"] = rider_timeline["adj_time_seconds"].apply(lambda x: seconds_to_hms(int(x)))
            line = alt.Chart(rider_timeline).mark_line(point=True).encode(
                x=alt.X('stage_day:T', title='Stage date'),
                y=alt.Y('adj_time_seconds:Q', title='Adjusted time (s)'),
                tooltip=['stage_day', 'rank', 'adj_time_hms']
            ).properties(height=260)
            if fade_mode == "Fade-in":
                st.markdown('<div class="fade-in">', unsafe_allow_html=True)
            elif fade_mode == "Fade-in/out":
                st.markdown(f'<div class="fade-cycle" style="--fade-duration: {interval_sec}s;">', unsafe_allow_html=True)
            else:
                st.markdown('<div>', unsafe_allow_html=True)
            st.altair_chart(line, use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)
            st.dataframe(rider_timeline, use_container_width=True)
        else:
            st.info("No stage data for this rider under current filters.")
    else:
        st.info("Select a rider to view timeline.")

        st.divider()

    st.subheader("Team aggregates (multi-team line)")
    if selected_teams:
        base_sql = (
            "SELECT r.stage_day, rd.team_name, SUM(r.time - r.bonus + r.penalty) AS team_adj_time_seconds\n"
            "FROM Result r\n"
            "JOIN Rider rd ON rd.bib = r.rider_bib\n"
            "JOIN Stage s ON s.stage_day = r.stage_day\n"
            "WHERE rd.team_name IN (" + ",".join(["?"] * len(selected_teams)) + ")"
        )
        params = list(selected_teams)
        if selected_stage_days:
            placeholders = ",".join(["?"] * len(selected_stage_days))
            base_sql += f" AND r.stage_day IN ({placeholders})"
            params.extend(selected_stage_days)
        if selected_stage_types:
            placeholders = ",".join(["?"] * len(selected_stage_types))
            base_sql += f" AND s.type IN ({placeholders})"
            params.extend(selected_stage_types)
        base_sql += " GROUP BY r.stage_day, rd.team_name ORDER BY r.stage_day"
        team_agg = get_df(conn, base_sql, tuple(params))
        if not team_agg.empty:
            line_multi = alt.Chart(team_agg).mark_line(point=True).encode(
                x=alt.X('stage_day:T', title='Stage date'),
                y=alt.Y('team_adj_time_seconds:Q', title='Adjusted time (s)'),
                color=alt.Color('team_name:N', title='Team'),
                tooltip=['stage_day', 'team_name', 'team_adj_time_seconds']
            ).properties(height=300)
            if fade_mode == "Fade-in":
                st.markdown('<div class="fade-in">', unsafe_allow_html=True)
            elif fade_mode == "Fade-in/out":
                st.markdown(f'<div class="fade-cycle" style="--fade-duration: {interval_sec}s;">', unsafe_allow_html=True)
            else:
                st.markdown('<div>', unsafe_allow_html=True)
            st.altair_chart(line_multi, use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)
            st.dataframe(team_agg, use_container_width=True)
        else:
            st.info("No aggregate data for the selected teams under current filters.")
    else:
        st.info("Select one or more teams to view aggregate trends.")

        st.divider()

    st.subheader("Classification comparison (GC / Young / Points / Mountains)")
    # General Classification: cumulative adjusted time
    gc = get_df(conn, """
        SELECT rd.rider_name, rd.team_name,
               SUM(r.time - r.bonus + r.penalty) AS total_seconds
        FROM Result r
        JOIN Rider rd ON rd.bib = r.rider_bib
        GROUP BY rd.rider_name, rd.team_name
        ORDER BY total_seconds ASC
        LIMIT 20
    """)
    gc["total_hms"] = gc["total_seconds"].apply(lambda x: seconds_to_hms(int(x)))
    bar_gc = alt.Chart(gc).mark_bar().encode(
        x=alt.X('total_seconds:Q', title='Total adjusted time (s)'),
        y=alt.Y('rider_name:N', sort='-x', title='Rider'),
        color=alt.Color('team_name:N', legend=None),
        tooltip=['rider_name', 'team_name', 'total_hms']
    ).properties(height=420)
    st.altair_chart(bar_gc, use_container_width=True)

    # Young Rider Classification: GC restricted by age <= 25 at first stage date
    first_day_df = get_df(conn, "SELECT MIN(stage_day) AS first_day FROM Stage")
    first_day = first_day_df.loc[0, "first_day"] if not first_day_df.empty else "2023-07-01"
    young = get_df(conn, f"""
        SELECT rd.rider_name, rd.team_name,
               SUM(r.time - r.bonus + r.penalty) AS total_seconds
        FROM Result r
        JOIN Rider rd ON rd.bib = r.rider_bib
        WHERE (julianday('{first_day}') - julianday(rd.dob)) / 365.25 <= 25
        GROUP BY rd.rider_name, rd.team_name
        ORDER BY total_seconds ASC
        LIMIT 20
    """)
    young["total_hms"] = young["total_seconds"].apply(lambda x: seconds_to_hms(int(x)))
    bar_young = alt.Chart(young).mark_bar().encode(
        x=alt.X('total_seconds:Q', title='Total adjusted time (s)'),
        y=alt.Y('rider_name:N', sort='-x', title='Rider'),
        color=alt.Color('team_name:N', legend=None),
        tooltip=['rider_name', 'team_name', 'total_hms']
    ).properties(height=360)
    st.altair_chart(bar_young, use_container_width=True)

    # Points Classification (proxy): rank-based points per stage
    st.caption("Note: Official points are not provided; using rank-based proxy: 1st 25, 2nd 20, 3rd 16, 4th 14, 5th 12, 6th 10, 7th 9, 8th 8, 9th 7, 10th 6, 11th 5, 12th 4, 13th 3, 14th 2, 15th 1.")
    points = get_df(conn, """
        WITH pts AS (
          SELECT r.rider_bib,
                 CASE r.rank
                   WHEN 1 THEN 25 WHEN 2 THEN 20 WHEN 3 THEN 16 WHEN 4 THEN 14 WHEN 5 THEN 12
                   WHEN 6 THEN 10 WHEN 7 THEN 9 WHEN 8 THEN 8 WHEN 9 THEN 7 WHEN 10 THEN 6
                   WHEN 11 THEN 5 WHEN 12 THEN 4 WHEN 13 THEN 3 WHEN 14 THEN 2 WHEN 15 THEN 1
                   ELSE 0 END AS pts
          FROM Result r
        )
        SELECT rd.rider_name, rd.team_name, SUM(pts.pts) AS points
        FROM pts
        JOIN Rider rd ON rd.bib = pts.rider_bib
        GROUP BY rd.rider_name, rd.team_name
        ORDER BY points DESC
        LIMIT 20
    """)
    bar_points = alt.Chart(points).mark_bar().encode(
        x=alt.X('points:Q', title='Proxy points'),
        y=alt.Y('rider_name:N', sort='-x', title='Rider'),
        color=alt.Color('team_name:N', legend=None),
        tooltip=['rider_name', 'team_name', 'points']
    ).properties(height=360)
    st.altair_chart(bar_points, use_container_width=True)

    # Mountains Classification (proxy): same points but mountain stages only
    mountains = get_df(conn, """
        WITH pts AS (
          SELECT r.rider_bib,
                 CASE r.rank
                   WHEN 1 THEN 25 WHEN 2 THEN 20 WHEN 3 THEN 16 WHEN 4 THEN 14 WHEN 5 THEN 12
                   WHEN 6 THEN 10 WHEN 7 THEN 9 WHEN 8 THEN 8 WHEN 9 THEN 7 WHEN 10 THEN 6
                   WHEN 11 THEN 5 WHEN 12 THEN 4 WHEN 13 THEN 3 WHEN 14 THEN 2 WHEN 15 THEN 1
                   ELSE 0 END AS pts
          FROM Result r
          JOIN Stage s ON s.stage_day = r.stage_day
          WHERE s.type = 'mountain'
        )
        SELECT rd.rider_name, rd.team_name, SUM(pts.pts) AS points
        FROM pts
        JOIN Rider rd ON rd.bib = pts.rider_bib
        GROUP BY rd.rider_name, rd.team_name
        ORDER BY points DESC
        LIMIT 20
    """)
    bar_mountains = alt.Chart(mountains).mark_bar().encode(
        x=alt.X('points:Q', title='Mountain proxy points'),
        y=alt.Y('rider_name:N', sort='-x', title='Rider'),
        color=alt.Color('team_name:N', legend=None),
        tooltip=['rider_name', 'team_name', 'points']
    ).properties(height=360)
    st.altair_chart(bar_mountains, use_container_width=True)

    st.divider()

    st.subheader("Country participation (bars + donut)")
    country_team = get_df(conn, """
        SELECT c.country_code, c.country_name, COUNT(t.team_name) AS team_count
        FROM Country c
        LEFT JOIN Team t ON t.country_code = c.country_code
        GROUP BY c.country_code, c.country_name
        ORDER BY team_count DESC, c.country_name
    """)
    country_rider = get_df(conn, """
        SELECT c.country_code, c.country_name, COUNT(r.bib) AS rider_count
        FROM Country c
        LEFT JOIN Rider r ON r.country_code = c.country_code
        GROUP BY c.country_code, c.country_name
        ORDER BY rider_count DESC, c.country_name
    """)
    col1, col2 = st.columns(2)
    with col1:
        st.caption("Teams per country (Top 10)")
        ct10 = country_team.head(10)
        bar_ct = alt.Chart(ct10).mark_bar().encode(
            x=alt.X('team_count:Q', title='Teams'),
            y=alt.Y('country_name:N', sort='-x', title='Country'),
            tooltip=['country_name', 'team_count']
        ).properties(height=320)
        st.altair_chart(bar_ct, use_container_width=True)
    with col2:
        st.caption("Riders per country (Top 10 donut)")
        cr10 = country_rider.head(10)
        pie_cr = alt.Chart(cr10).mark_arc(innerRadius=60).encode(
            theta=alt.Theta(field='rider_count', type='quantitative'),
            color=alt.Color(field='country_name', type='nominal', legend=None),
            tooltip=['country_name', 'rider_count']
        ).properties(height=320)
        st.altair_chart(pie_cr, use_container_width=True)

        # Trigger next carousel after page render to avoid loading issues
        if auto_play and source_days:
            st.session_state["play_idx"] = (st.session_state.get("play_idx", 0) + 1) % len(source_days)
            time.sleep(interval_sec)
            st.rerun()


if __name__ == "__main__":
    app()