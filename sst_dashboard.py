"""
SST Enrollment Forecasting Dashboard
======================================
Run with:  streamlit run sst_dashboard.py

Requires:
  - course_thresholds.csv
  - school_risk_profile.csv
  - sst_intervention_flags.csv
  - ca_enrollment_predictions.csv

Install:   pip install streamlit plotly pandas
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

st.set_page_config(
    page_title="NEON SST Enrollment Dashboard",
    layout="wide",
)

@st.cache_data
def load_data():
    thresholds = pd.read_csv("course_thresholds.csv")
    risk       = pd.read_csv("school_risk_profile.csv")
    flags      = pd.read_csv("sst_intervention_flags.csv")
    preds      = pd.read_csv("ca_enrollment_predictions.csv")
    return thresholds, risk, flags, preds

thresholds, risk, flags, preds = load_data()

# Current actual enrollment per course-term (non-dropped CAs only)
TRUE_DROPS = ["Admissions Drop", "Dropped"]
current_actual = (
    preds[~preds["End Status"].isin(TRUE_DROPS)]
    .groupby(["Course Name", "Term Name"])["Enrollment Count"]
    .sum()
    .reset_index()
    .rename(columns={"Enrollment Count": "current_actual_enrollment"})
)
thresholds = thresholds.merge(current_actual, on=["Course Name", "Term Name"], how="left")
thresholds["current_actual_enrollment"] = thresholds["current_actual_enrollment"].fillna(0)

# Identify current vs historical terms
term_active_counts = thresholds.groupby("Term Name")["n_active_ca"].sum()
CURRENT_TERMS = set(term_active_counts[term_active_counts > 0].index)
all_terms     = sorted(thresholds["Term Name"].dropna().unique(), reverse=True)

# Sidebar
st.sidebar.title("Filters")
selected_term = st.sidebar.selectbox("Term", all_terms, index=0)
is_historical = selected_term not in CURRENT_TERMS

if is_historical:
    st.sidebar.info("Historical term — showing actual enrollment results.")
    active_only = False
else:
    active_only = st.sidebar.checkbox("Active courses only (n_active_ca > 0)", value=True)

# Filter
t = thresholds[thresholds["Term Name"] == selected_term].copy()
if active_only:
    t = t[t["n_active_ca"] > 0]

if is_historical:
    t["display_enrollment"] = t["actual_enrollment"].fillna(0)
    t["display_label"]      = "Actual Enrollment"
else:
    t["display_enrollment"] = t["expected_enrollment"]
    t["display_label"]      = "Expected Enrollment (Predicted x Survival Rate)"

t["display_fill_rate"] = (t["display_enrollment"] / t["Seat Goal"]).round(3)
t["display_status"]    = t["display_fill_rate"].apply(
    lambda r: "Over" if r > 1.15 else ("Under" if r < 0.85 else "On Track")
)

# Header
st.title("NEON SST Enrollment Dashboard")
st.caption(f"Term: {selected_term}  |  {len(t)} courses  |  Forecasting pipeline output")

# KPI row
k1, k2, k3, k4, k5 = st.columns(5)
on_track       = (t["display_status"] == "On Track").sum()
under          = (t["display_status"] == "Under").sum()
over           = (t["display_status"] == "Over").sum()
total_display  = t["display_enrollment"].sum()
total_goal     = t["Seat Goal"].sum()
n_flags        = len(flags[flags["Term Name"] == selected_term])

enroll_label = "Actual Enrollment" if is_historical else "Expected Enrollment"
k1.metric("Courses On Track", f"{on_track}")
k2.metric("Courses Under",    f"{under}",  delta=f"-{under}", delta_color="inverse")
k3.metric("Courses Over",     f"{over}")
k4.metric(enroll_label,       f"{int(total_display):,}",
          delta=f"{int(total_display - total_goal):+,} vs goal")
k5.metric("Schools Flagged",  f"{n_flags}",
          delta="need SST action" if n_flags else None,
          delta_color="inverse")

st.divider()

tab1, tab2, tab3, tab4 = st.tabs([
    "Course Fulfillment",
    "School Risk Tiers",
    "SST Intervention List",
    "Threshold: Old vs New",
])

# ── TAB 1 ─────────────────────────────────────────────────────────────────────
with tab1:
    st.subheader(f"Course Fulfillment — {selected_term}")
    if is_historical:
        st.caption("Showing actual enrollment results.")
    else:
        st.caption(
            "Expected enrollment = sum of (predicted enrollment x survival rate) "
            "across all active CAs for each course. "
            "Current actual = students enrolled to date. "
            "Target band: 85-115% of Seat Goal."
        )

    if t.empty:
        st.info("No courses found for this term.")
    else:
        t_sorted  = t.sort_values("display_fill_rate")
        COLOR_MAP = {"On Track": "#1D9E75", "Under": "#E24B4A", "Over": "#BA7517"}

        fig = go.Figure()

        # Seat Goal
        fig.add_trace(go.Bar(
            name="Seat Goal",
            x=t_sorted["Course Name"],
            y=t_sorted["Seat Goal"],
            marker_color="rgba(136,135,128,0.2)",
            marker_line_color="rgba(136,135,128,0.5)",
            marker_line_width=1,
        ))

        # Expected / Actual enrollment
        fig.add_trace(go.Bar(
            name=t_sorted["display_label"].iloc[0],
            x=t_sorted["Course Name"],
            y=t_sorted["display_enrollment"],
            marker_color=[COLOR_MAP[s] for s in t_sorted["display_status"]],
            text=[f"{r:.0%}" for r in t_sorted["display_fill_rate"]],
            textposition="outside",
            customdata=t_sorted[[
                "Seat Goal", "display_enrollment",
                "current_actual_enrollment", "n_active_ca", "display_status"
            ]].values,
            hovertemplate=(
                "<b>%{x}</b><br>"
                "Expected: %{customdata[1]:.0f}<br>"
                "Currently enrolled: %{customdata[2]:.0f}<br>"
                "Seat Goal: %{customdata[0]:.0f}<br>"
                "Active CAs: %{customdata[3]}<br>"
                "Status: %{customdata[4]}<extra></extra>"
            ),
        ))

        # Current actual enrollment line
        if not is_historical:
            fig.add_trace(go.Scatter(
                name="Currently Enrolled",
                x=t_sorted["Course Name"],
                y=t_sorted["current_actual_enrollment"],
                mode="markers",
                marker=dict(symbol="diamond", size=8, color="#042C53"),
                hovertemplate="<b>%{x}</b><br>Currently enrolled: %{y:.0f}<extra></extra>",
            ))

        fig.update_layout(
            barmode="overlay",
            xaxis_tickangle=-40,
            height=480,
            legend=dict(orientation="h", y=1.08),
            margin=dict(t=40, b=10),
            yaxis_title="Students",
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig, use_container_width=True)

        # Pie + table
        col_a, col_b = st.columns([1, 2])
        with col_a:
            status_counts = t["display_status"].value_counts().reset_index()
            status_counts.columns = ["Status", "Count"]
            fig_pie = px.pie(
                status_counts, values="Count", names="Status",
                color="Status", color_discrete_map=COLOR_MAP, hole=0.5,
            )
            fig_pie.update_layout(
                height=260, margin=dict(t=10, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
            )
            st.plotly_chart(fig_pie, use_container_width=True)

        with col_b:
            show_col   = "actual_enrollment" if is_historical else "expected_enrollment"
            show_label = "Actual" if is_historical else "Expected"
            display_df = t_sorted[[
                "Course Name", "Seat Goal", show_col,
                "current_actual_enrollment",
                "n_active_ca", "display_fill_rate", "display_status"
            ]].copy()
            display_df.columns = [
                "Course Name", "Seat Goal", show_label,
                "Currently Enrolled",
                "Active CAs", "Fill Rate", "Status"
            ]
            st.dataframe(
                display_df.style
                .format({
                    show_label:          "{:.0f}",
                    "Currently Enrolled":"{:.0f}",
                    "Fill Rate":         "{:.1%}",
                })
                .applymap(
                    lambda v: "color: #E24B4A" if v == "Under"
                         else "color: #1D9E75" if v == "On Track"
                         else "color: #BA7517",
                    subset=["Status"],
                ),
                use_container_width=True,
                height=240,
            )

# ── TAB 2 ─────────────────────────────────────────────────────────────────────
with tab2:
    st.subheader("School Risk Tier Distribution")

    tier_order  = ["High", "Medium", "Low"]
    tier_colors = {"High": "#E24B4A", "Medium": "#BA7517", "Low": "#1D9E75"}

    col1, col2 = st.columns(2)
    with col1:
        tier_counts = risk["risk_final"].value_counts().reset_index()
        tier_counts.columns = ["Tier", "Count"]
        fig_bar = px.bar(
            tier_counts.set_index("Tier").reindex(tier_order).reset_index(),
            x="Tier", y="Count", color="Tier",
            color_discrete_map=tier_colors, text="Count",
        )
        fig_bar.update_traces(textposition="outside")
        fig_bar.update_layout(
            height=320, showlegend=False,
            yaxis_title="Number of Schools",
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            margin=dict(t=20, b=10),
        )
        st.plotly_chart(fig_bar, use_container_width=True)

    with col2:
        fig_box = px.box(
            risk, x="risk_final", y="drop_rate",
            color="risk_final", color_discrete_map=tier_colors,
            category_orders={"risk_final": tier_order},
            labels={"risk_final": "Risk Tier", "drop_rate": "CA Drop Rate"},
        )
        fig_box.update_layout(
            height=320, showlegend=False,
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            margin=dict(t=20, b=10),
        )
        st.plotly_chart(fig_box, use_container_width=True)

    st.subheader("Tier Attrition and Survival Rates")
    tier_summary = (
        risk.groupby("risk_final")
        .agg(
            Schools       = ("School Name",  "count"),
            Avg_Drop_Rate = ("drop_rate",    "mean"),
            Avg_Survival  = ("survival_rate","mean"),
            Avg_Enrolled  = ("avg_enrolled", "mean"),
        )
        .reindex(tier_order)
        .reset_index()
        .rename(columns={"risk_final": "Tier"})
    )
    st.dataframe(
        tier_summary.style
        .format({
            "Avg_Drop_Rate": "{:.1%}",
            "Avg_Survival":  "{:.1%}",
            "Avg_Enrolled":  "{:.1f}",
        })
        .applymap(
            lambda v: "color: #E24B4A" if v == "High"
                 else "color: #1D9E75" if v == "Low"
                 else "color: #BA7517",
            subset=["Tier"],
        ),
        use_container_width=True,
        hide_index=True,
    )

    st.subheader("Drop Rate vs. Avg Enrollment per CA")
    fig_scatter = px.scatter(
        risk, x="avg_enrolled", y="drop_rate",
        color="risk_final", color_discrete_map=tier_colors,
        hover_name="School Name",
        hover_data={"enroll_cv": ":.2f", "late_drop_rate": ":.2f"},
        labels={
            "avg_enrolled": "Avg Enrolled per CA",
            "drop_rate":    "CA Drop Rate",
            "risk_final":   "Risk Tier",
        },
        opacity=0.7,
        category_orders={"risk_final": tier_order},
    )
    fig_scatter.update_layout(
        height=380,
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        margin=dict(t=10, b=10),
    )
    st.plotly_chart(fig_scatter, use_container_width=True)

# ── TAB 3 ─────────────────────────────────────────────────────────────────────
with tab3:
    st.subheader("Schools Requiring SST Intervention")
    st.caption(
        "High-risk schools with active CAs, or schools showing squatting behavior. "
        "Sorted by expected enrollment — lowest first indicates highest urgency."
    )

    term_flags = flags[flags["Term Name"] == selected_term].copy()

    if term_flags.empty:
        st.success(f"No intervention flags for {selected_term}.")
    else:
        def urgency_label(row):
            if row["flag_squatting"]:
                return "Squatting"
            if row["expected"] < 2:
                return "Critical"
            return "High Risk"

        term_flags["Urgency"] = term_flags.apply(urgency_label, axis=1)

        c1, c2, c3 = st.columns(3)
        c1.metric("Total Flags",        len(term_flags))
        c2.metric("Critical (< 2 exp)", (term_flags["expected"] < 2).sum())
        c3.metric("Squatting",          term_flags["flag_squatting"].sum())

        st.dataframe(
            term_flags[[
                "Urgency", "School Name", "Course Name",
                "predicted_enrollment", "expected",
                "flag_high_risk", "flag_squatting",
            ]].rename(columns={
                "predicted_enrollment": "Predicted",
                "expected":             "Expected (x survival)",
                "flag_high_risk":       "High Risk",
                "flag_squatting":       "Squatting",
            })
            .sort_values("Expected (x survival)")
            .style.format({
                "Predicted":            "{:.1f}",
                "Expected (x survival)":"{:.1f}",
            }),
            use_container_width=True,
            height=400,
        )

        csv = term_flags.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="Download intervention list as CSV",
            data=csv,
            file_name=f"sst_flags_{selected_term.replace(' ', '_')}.csv",
            mime="text/csv",
        )

# ── TAB 4 ─────────────────────────────────────────────────────────────────────
with tab4:
    st.subheader("CA Threshold: Old Model vs New Model")
    st.caption(
        "Old model: Seat Goal divided by program-level avg (18.2 students per CA).  "
        "New model: Seat Goal divided by risk-weighted expected enrollment per CA.  "
        "Positive delta = old model was underestimating the number of CAs required."
    )

    t_thresh = thresholds[thresholds["Term Name"] == selected_term].copy()
    if not is_historical and active_only:
        t_thresh = t_thresh[t_thresh["n_active_ca"] > 0]

    if t_thresh.empty:
        st.info("No courses found for this term.")
    else:
        fig_thresh = go.Figure()
        fig_thresh.add_trace(go.Bar(
            name="Old Threshold",
            x=t_thresh["Course Name"],
            y=t_thresh["old_ca_threshold"],
            marker_color="rgba(136,135,128,0.5)",
        ))
        fig_thresh.add_trace(go.Bar(
            name="New Threshold",
            x=t_thresh["Course Name"],
            y=t_thresh["dynamic_ca_threshold"],
            marker_color="#534AB7",
        ))
        fig_thresh.update_layout(
            barmode="group", height=400, xaxis_tickangle=-40,
            yaxis_title="CA Threshold",
            legend=dict(orientation="h", y=1.08),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            margin=dict(t=30, b=10),
        )
        st.plotly_chart(fig_thresh, use_container_width=True)

        st.subheader("Threshold Delta (New minus Old)")
        t_thresh_sorted = t_thresh.sort_values("threshold_delta", ascending=False)
        fig_delta = px.bar(
            t_thresh_sorted,
            x="Course Name", y="threshold_delta",
            color="threshold_delta",
            color_continuous_scale=["#1D9E75", "#BA7517", "#E24B4A"],
            labels={"threshold_delta": "Delta (CAs)"},
            text="threshold_delta",
        )
        fig_delta.update_traces(textposition="outside")
        fig_delta.update_layout(
            height=360, xaxis_tickangle=-40,
            yaxis_title="Additional CAs Needed",
            coloraxis_showscale=False,
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            margin=dict(t=10, b=10),
        )
        st.plotly_chart(fig_delta, use_container_width=True)

        st.subheader("Delta Summary")
        col_s1, col_s2, col_s3, col_s4 = st.columns(4)
        col_s1.metric("Mean delta",              f"+{t_thresh['threshold_delta'].mean():.1f} CAs")
        col_s2.metric("Max delta",               f"+{t_thresh['threshold_delta'].max():.0f} CAs")
        col_s3.metric("Underestimated courses",  f"{(t_thresh['threshold_delta'] > 0).sum()}")
        col_s4.metric("Correctly estimated",     f"{(t_thresh['threshold_delta'] == 0).sum()}")