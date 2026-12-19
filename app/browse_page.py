"""Browse approved postings: filters, a sortable table (newest first), a pay-over-time chart you can click for a posting."""
import altair as alt
import pandas as pd
import streamlit as st

from common import get_conn, level_label
from salaries.postings import LEVELS, PE_OPTIONS, as_posted_text, experience_text, load

def _md(text):
    """Escape dollar signs so Streamlit doesn't read a pay range as math."""
    return str(text).replace("$", "\\$")


def _bullets(text):
    items = [line.strip() for line in str(text).split("\n") if line.strip()]
    return "\n".join(f"- {_md(i)}" for i in items)


def show_details(row):
    """The panel under the table for the posting someone clicked."""
    with st.container(border=True):
        st.subheader(row["title"])
        where = f"{row['employer']} · {row['location']}"
        if isinstance(row["url"], str) and row["url"]:
            where += f" · [Open the posting]({row['url']})"
        st.markdown(_md(where))
        facts = [as_posted_text(row["pay_min"], row["pay_max"], row["pay_period"]),
                 experience_text(row["years_exp_min"], row["years_exp_max"]),
                 f"PE {row['pe_required'].lower()}" if isinstance(row["pe_required"], str) else None,
                 level_label(row["level"]) if isinstance(row["level"], str) else None]
        st.markdown(_md(" · ".join(f for f in facts if f)))
        if isinstance(row.get("summary"), str) and row["summary"]:
            st.markdown(_md(row["summary"]))
        cols = st.columns(3)
        shown = False
        for col, (field, label) in zip(cols, [("responsibilities", "What you'd do"),
                                               ("qualifications", "Required"),
                                               ("desired_traits", "Desired traits")]):
            value = row.get(field)
            if isinstance(value, str) and value.strip():
                col.markdown(f"**{label}**\n\n{_bullets(value)}")
                shown = True
        if not shown and not (isinstance(row.get("summary"), str) and row["summary"]):
            st.caption("No description captured for this posting yet. Open the posting "
                       "for the full text.")
        notes = row.get("notes")
        if isinstance(notes, str) and notes:
            st.caption(_md(notes))
        archive = row.get("description")
        if isinstance(archive, str) and archive.strip():
            when = row.get("archived_at")
            label = "Archived posting"
            if when is not None and not pd.isna(when):
                label += f" (saved {pd.Timestamp(when):%b %d, %Y})"
            with st.expander(label):
                st.caption("The posting's text as it read when saved, kept in case the link "
                           "stops working.")
                st.text(archive)


LEVEL_COLORS = ["#3b8f6b", "#1f6f8b", "#6a4fa3", "#b0493a"]   # Entry, Mid, Senior, Lead

st.title("Front Range Engineering Pay")
st.caption("Civil and water-resources job postings along the Front Range, from the CASFM "
           "Help Wanted board and postings people have added. Hourly pay is converted to "
           "annual at 2,080 hours.")

conn = get_conn()
try:
    df = load(conn)
finally:
    conn.close()

if df.empty:
    st.info("No postings yet. Use **Add a posting** to enter the first one.")
    st.stop()

# ---- Filters ----------------------------------------------------------------
c1, c2, c3, c4, c5 = st.columns([2, 1.6, 1.6, 1.6, 1.4])
query = c1.text_input("Search", placeholder="Title, employer, city")
year_options = sorted(df["posted_month"].dropna().dt.year.unique().tolist(), reverse=True)
years = c2.multiselect("Year posted", year_options, placeholder="All years")
levels = c3.multiselect("Level", LEVELS, placeholder="All levels", format_func=level_label)
pe = c4.multiselect("PE", PE_OPTIONS + ["Not listed"], placeholder="Any")
compare = c5.number_input("Compare a salary ($/yr)", min_value=0, step=1000, value=0,
                          help="Counts how many ranges it falls in, and draws a line on the pay-over-time chart.")

view = df.copy()
if query:
    text = (view["title"] + " " + view["employer"] + " " + view["location"]).str.lower()
    view = view[text.str.contains(query.lower(), regex=False)]
if years:
    view = view[view["posted_month"].dt.year.isin(years)]
if levels:
    view = view[view["level"].isin(levels)]
if pe:
    pe_col = view["pe_required"].fillna("Not listed")
    view = view[pe_col.isin(pe)]

paid = view.dropna(subset=["annual_min", "annual_max"])

# ---- Summary ----------------------------------------------------------------
m = st.columns(4)
m[0].metric("Postings", len(view))
if not paid.empty:
    mid = ((paid["annual_min"] + paid["annual_max"]) / 2).median()
    m[1].metric("Median midpoint", f"${mid:,.0f}")
    # "\$" keeps Streamlit from reading a pair of dollar signs as math.
    m[2].metric("Lowest to highest", f"\\${paid['annual_min'].min() / 1000:,.0f}k–"
                                     f"\\${paid['annual_max'].max() / 1000:,.0f}k")
    if compare:
        inside = ((paid["annual_min"] <= compare) & (paid["annual_max"] >= compare)).sum()
        below = (paid["annual_min"] > compare).sum()
        m[3].metric(f"${compare:,.0f} is inside", f"{inside} of {len(paid)} ranges",
                    help=f"Below the bottom of {below} ranges.")

chart_pick = None

# ---- Pay over time (open by default) ----------------------------------------
if not paid.empty:
    with st.expander("Pay over time: yearly summary and chart", expanded=True):
        by_year = paid.assign(year=paid["posted_month"].dt.year,
                              mid=(paid["annual_min"] + paid["annual_max"]) / 2)
        summary = by_year.groupby("year").agg(
            Postings=("title", "size"), low=("annual_min", "median"),
            high=("annual_max", "median"), Midpoint=("mid", "median"))
        levels_mid = by_year.pivot_table(index="year", columns="level", values="mid",
                                         aggfunc="median").reindex(columns=LEVELS)
        summary = summary.join(levels_mid).sort_index(ascending=False)
        summary.index = summary.index.astype(int).astype(str)
        money = st.column_config.NumberColumn(format="$%,.0f")
        st.markdown("**Median pay by year**")
        st.dataframe(summary, width="stretch", column_config={
            "year": st.column_config.TextColumn("Year"),
            "low": st.column_config.NumberColumn("Typical low", format="$%,.0f"),
            "high": st.column_config.NumberColumn("Typical high", format="$%,.0f"),
            "Midpoint": money, **{lv: st.column_config.NumberColumn(f"{level_label(lv)} midpoint", format="$%,.0f")
                                  for lv in LEVELS}})
        st.caption("Medians of the posted ranges. \"None\" means no postings at that "
                   "level that year. Early years have few postings, so treat them as rough.")

        # One bar per posting, grouped by year and sorted by pay within each year.
        chart_df = paid.assign(level=paid["level"].map(level_label).fillna("Not set"),
                               year=paid["posted_month"].dt.year.astype("Int64").astype(str),
                               mid=(paid["annual_min"] + paid["annual_max"]) / 2,
                               row_id=paid.index)
        chart_df = chart_df[["title", "employer", "posted_month", "annual_min", "annual_max",
                             "level", "year", "mid", "row_id"]]
        chart_df["slot"] = chart_df.groupby("year")["mid"].rank(method="first")
        pick = alt.selection_point(name="pick", fields=["row_id"], on="click")
        bars = alt.Chart(chart_df).mark_bar(width={"band": 0.75}, cornerRadius=3).encode(
            x=alt.X("year:O", title=None, axis=alt.Axis(labelAngle=0, labelFontSize=13)),
            xOffset=alt.XOffset("slot:O", sort="ascending"),
            y=alt.Y("annual_min:Q", title="Annual pay", scale=alt.Scale(zero=False),
                    axis=alt.Axis(format="$,.0f", gridColor="#e6e9ec")),
            y2="annual_max:Q",
            color=alt.Color("level:N", title="Level",
                            legend=alt.Legend(orient="top", direction="horizontal"),
                            scale=alt.Scale(domain=[level_label(lv) for lv in LEVELS] + ["Not set"],
                                            range=LEVEL_COLORS + ["#97a4ad"])),
            tooltip=[alt.Tooltip("title:N", title="Posting"),
                     alt.Tooltip("employer:N", title="Employer"),
                     alt.Tooltip("posted_month:T", title="Posted", format="%b %Y"),
                     alt.Tooltip("annual_min:Q", title="From", format="$,.0f"),
                     alt.Tooltip("annual_max:Q", title="To", format="$,.0f"),
                     alt.Tooltip("level:N", title="Level")],
            opacity=alt.condition(pick, alt.value(1.0), alt.value(0.3)),
        ).add_params(pick)
        layers = [bars]
        if compare:
            layers.append(alt.Chart(pd.DataFrame({"y": [compare]}))
                          .mark_rule(color="#1f6f8b", strokeDash=[4, 3], size=2).encode(y="y:Q"))
        st.markdown("**Each posting's range, by year posted**")
        clicked = st.altair_chart(alt.layer(*layers).properties(height=380), width="stretch",
                                  key="pay_chart", on_select="rerun", selection_mode="pick")
        st.caption("Hover a bar to see the posting, or click it to open the full posting here "
                   "and highlight it in the table. Click empty space to clear. The dashed line "
                   "is the salary you entered to compare.")
        picked_ids = [p.get("row_id") for p in
                      (clicked.selection.get("pick", []) if clicked is not None else [])]
        chart_pick = next((i for i in picked_ids if i in view.index), None)
        if chart_pick is not None:
            show_details(view.loc[chart_pick])

# ---- Table ------------------------------------------------------------------
st.subheader("Postings")
table = pd.DataFrame({
    "Posting": view["title"],
    "Employer": view["employer"],
    "Date": view["posted_month"],
    "Level": view["level"].map(level_label),
    "Annual min": view["annual_min"],
    "Annual max": view["annual_max"],
    "Experience": [experience_text(a, b) or "Not listed"
                   for a, b in zip(view["years_exp_min"], view["years_exp_max"])],
    "PE": view["pe_required"].fillna("Not listed"),
    "As posted": [as_posted_text(a, b, p) for a, b, p in
                  zip(view["pay_min"], view["pay_max"], view["pay_period"])],
    "Location": view["location"],
    "Source": view["source"],
    "Link": view["url"],
})
if chart_pick is not None:
    # Put the posting clicked on the chart at the top of the table and shade it.
    first = [chart_pick] + [i for i in table.index if i != chart_pick]
    table, view = table.loc[first], view.loc[first]
    shown = table.style.apply(
        lambda r: ["background-color: #fff3c4" if r.name == chart_pick else ""] * len(r), axis=1)
else:
    shown = table
picked = st.dataframe(
    shown, hide_index=True, width="stretch", key=f"postings_table_{chart_pick}",
    on_select="rerun", selection_mode="single-row",
    column_config={
        "Date": st.column_config.DateColumn("Date", format="MMM YYYY",
                                            help="Month posted, or first seen on CASFM"),
        "Annual min": st.column_config.NumberColumn(format="$%,.0f"),
        "Annual max": st.column_config.NumberColumn(format="$%,.0f"),
        "Link": st.column_config.LinkColumn("Link", display_text="Open"),
    },
)
st.caption("Click a row to see what the job asks for. Click a column heading to sort. Level is "
           "inferred from the job title and experience when the posting doesn't say.")
rows = picked.selection.rows if picked is not None else []
if rows:
    show_details(view.iloc[rows[0]])
else:
    st.info("Select a posting in the table to see its summary, duties, required "
            "qualifications and desired traits here.")

st.download_button("Download these postings (CSV)", table.to_csv(index=False).encode(),
                   file_name="front_range_engineering_pay.csv", mime="text/csv")
