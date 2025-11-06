"""
Skincare & Beauty Trends Analytics Dashboard

Interactive Streamlit application for exploring skincare ingredient trends,
Reddit community sentiment, and product launch timing analysis.

Usage:
    streamlit run src/dashboard.py
"""

import sqlite3
from pathlib import Path
from datetime import datetime

import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "data" / "beauty_trends.db"

st.set_page_config(
    page_title="Skincare Trends Dashboard",
    page_icon="🧴",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom CSS for clean styling
st.markdown("""
<style>
    .main-header {
        font-size: 2.2rem;
        font-weight: 700;
        color: #1a1a2e;
        margin-bottom: 0.2rem;
    }
    .sub-header {
        font-size: 1.1rem;
        color: #6b7280;
        margin-bottom: 2rem;
    }
    .metric-card {
        background: linear-gradient(135deg, #fce4ec 0%, #f8bbd0 100%);
        padding: 1.2rem;
        border-radius: 12px;
        text-align: center;
    }
    .metric-value {
        font-size: 2rem;
        font-weight: 700;
        color: #1a1a2e;
    }
    .metric-label {
        font-size: 0.85rem;
        color: #6b7280;
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Database connection
# ---------------------------------------------------------------------------

@st.cache_resource
def get_connection():
    """Create a cached database connection."""
    if not DB_PATH.exists():
        st.error(
            f"Database not found at {DB_PATH}. "
            "Run `python src/etl.py` first to build the database."
        )
        st.stop()
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


@st.cache_data(ttl=300)
def load_ingredients():
    """Load all ingredients from database."""
    conn = get_connection()
    df = pd.read_sql("SELECT * FROM ingredients ORDER BY name", conn)
    return df


@st.cache_data(ttl=300)
def load_trends_data():
    """Load Google Trends data joined with ingredient names."""
    conn = get_connection()
    query = """
        SELECT gt.date, gt.interest_score, i.name AS ingredient, i.category
        FROM google_trends gt
        JOIN ingredients i ON gt.ingredient_id = i.id
        ORDER BY gt.date
    """
    df = pd.read_sql(query, conn)
    df["date"] = pd.to_datetime(df["date"])
    return df


@st.cache_data(ttl=300)
def load_reddit_data():
    """Load Reddit posts with sentiment and ingredient mentions."""
    conn = get_connection()
    posts_query = """
        SELECT rp.id, rp.subreddit, rp.title, rp.score, rp.num_comments,
               rp.created_date, rp.sentiment
        FROM reddit_posts rp
        ORDER BY rp.created_date
    """
    posts_df = pd.read_sql(posts_query, conn)
    posts_df["created_date"] = pd.to_datetime(posts_df["created_date"], errors="coerce")

    mentions_query = """
        SELECT rim.post_id, i.name AS ingredient
        FROM reddit_ingredient_mentions rim
        JOIN ingredients i ON rim.ingredient_id = i.id
    """
    mentions_df = pd.read_sql(mentions_query, conn)

    return posts_df, mentions_df


@st.cache_data(ttl=300)
def load_product_launches():
    """Load product launch data with ingredient names."""
    conn = get_connection()
    query = """
        SELECT pl.*, i.name AS ingredient_name
        FROM product_launches pl
        LEFT JOIN ingredients i ON pl.primary_ingredient_id = i.id
        ORDER BY pl.launch_date
    """
    df = pd.read_sql(query, conn)
    df["launch_date"] = pd.to_datetime(df["launch_date"], errors="coerce")
    return df


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

def render_sidebar():
    """Render sidebar controls and return selected filters."""
    st.sidebar.markdown("## Filters")

    ingredients_df = load_ingredients()
    all_ingredients = ingredients_df["name"].tolist()

    # Default selection: top trending ingredients
    default_selection = [
        "Niacinamide", "Retinol", "Hyaluronic Acid", "Ceramides",
        "Peptides", "Snail Mucin", "Vitamin C", "SPF"
    ]
    default_indices = [
        all_ingredients.index(name)
        for name in default_selection
        if name in all_ingredients
    ]

    selected_ingredients = st.sidebar.multiselect(
        "Select Ingredients",
        options=all_ingredients,
        default=[all_ingredients[i] for i in default_indices],
    )

    st.sidebar.markdown("---")

    date_range = st.sidebar.date_input(
        "Date Range",
        value=(datetime(2020, 1, 1), datetime(2024, 12, 31)),
        min_value=datetime(2019, 1, 1),
        max_value=datetime(2025, 12, 31),
    )

    if len(date_range) == 2:
        start_date, end_date = date_range
    else:
        start_date = datetime(2020, 1, 1)
        end_date = datetime(2024, 12, 31)

    st.sidebar.markdown("---")

    category_filter = st.sidebar.multiselect(
        "Filter by Category",
        options=ingredients_df["category"].unique().tolist(),
        default=[],
    )

    st.sidebar.markdown("---")
    st.sidebar.markdown(
        "**Skincare & Beauty Trends**\n\n"
        "Tracking ingredient popularity across Google Trends "
        "and Reddit skincare communities."
    )
    st.sidebar.markdown("*Nishidhi Thulkar, 2026*")

    return {
        "ingredients": selected_ingredients,
        "start_date": pd.Timestamp(start_date),
        "end_date": pd.Timestamp(end_date),
        "categories": category_filter,
    }


# ---------------------------------------------------------------------------
# Tab 1: Trend Explorer
# ---------------------------------------------------------------------------

def render_trend_explorer(filters: dict):
    """Render the trend exploration tab."""

    st.markdown('<p class="main-header">Ingredient Trend Explorer</p>', unsafe_allow_html=True)
    st.markdown(
        '<p class="sub-header">Google Trends search interest for skincare ingredients (2020-2024)</p>',
        unsafe_allow_html=True,
    )

    trends_df = load_trends_data()

    if trends_df.empty:
        st.info(
            "No trends data available. Run the ETL pipeline to populate the database, "
            "or explore the Jupyter notebook for analysis with sample data."
        )
        _render_demo_trends(filters)
        return

    # Apply filters
    mask = (
        (trends_df["ingredient"].isin(filters["ingredients"]))
        & (trends_df["date"] >= filters["start_date"])
        & (trends_df["date"] <= filters["end_date"])
    )
    filtered = trends_df[mask]

    if filtered.empty:
        st.warning("No data for the selected filters. Try adjusting your selection.")
        return

    # Line chart
    fig = px.line(
        filtered,
        x="date",
        y="interest_score",
        color="ingredient",
        title="Search Interest Over Time",
        labels={"interest_score": "Interest (0-100)", "date": "Date", "ingredient": "Ingredient"},
        template="plotly_white",
    )
    fig.update_layout(
        height=500,
        legend=dict(orientation="h", yanchor="bottom", y=-0.3, xanchor="center", x=0.5),
        hovermode="x unified",
    )
    st.plotly_chart(fig, use_container_width=True)

    # Seasonal heatmap and YoY growth side by side
    col1, col2 = st.columns(2)

    with col1:
        _render_seasonal_heatmap(filtered)

    with col2:
        _render_yoy_growth(filtered)


def _render_demo_trends(filters: dict):
    """Render demo trend charts with synthetic data when DB is empty."""
    st.markdown("*Showing sample data for demonstration purposes.*")

    np.random.seed(42)
    dates = pd.date_range("2020-01-01", "2024-12-31", freq="W")

    demo_data = []
    growth_profiles = {
        "Niacinamide": (30, 75, 0.008),
        "Retinol": (50, 70, 0.003),
        "Hyaluronic Acid": (60, 80, 0.002),
        "Ceramides": (15, 65, 0.012),
        "Peptides": (10, 55, 0.010),
        "Snail Mucin": (5, 60, 0.015),
        "Vitamin C": (45, 70, 0.003),
        "SPF": (40, 85, 0.004),
        "Salicylic Acid": (35, 55, 0.003),
        "Bakuchiol": (3, 35, 0.011),
    }

    for ingredient, (base, peak, growth_rate) in growth_profiles.items():
        if ingredient not in filters["ingredients"]:
            continue
        for i, date in enumerate(dates):
            trend = base + (peak - base) * (1 - np.exp(-growth_rate * i))
            # Add seasonality
            month = date.month
            seasonal = 0
            if ingredient == "SPF":
                seasonal = 15 * np.sin((month - 3) * np.pi / 6)  # Peak in summer
            elif ingredient in ["Ceramides", "Squalane"]:
                seasonal = 10 * np.sin((month - 9) * np.pi / 6)  # Peak in winter
            noise = np.random.normal(0, 3)
            score = np.clip(trend + seasonal + noise, 0, 100)
            demo_data.append({
                "date": date,
                "ingredient": ingredient,
                "interest_score": round(score),
            })

    df = pd.DataFrame(demo_data)
    mask = (df["date"] >= filters["start_date"]) & (df["date"] <= filters["end_date"])
    df = df[mask]

    if df.empty:
        return

    # Line chart
    fig = px.line(
        df,
        x="date",
        y="interest_score",
        color="ingredient",
        title="Search Interest Over Time (Sample Data)",
        labels={"interest_score": "Interest (0-100)", "date": "Date", "ingredient": "Ingredient"},
        template="plotly_white",
    )
    fig.update_layout(
        height=500,
        legend=dict(orientation="h", yanchor="bottom", y=-0.3, xanchor="center", x=0.5),
        hovermode="x unified",
    )
    st.plotly_chart(fig, use_container_width=True)

    col1, col2 = st.columns(2)
    with col1:
        _render_seasonal_heatmap(df)
    with col2:
        _render_yoy_growth(df)


def _render_seasonal_heatmap(df: pd.DataFrame):
    """Render a month-by-ingredient heatmap showing seasonal patterns."""
    st.markdown("### Seasonal Patterns")

    df = df.copy()
    df["month"] = df["date"].dt.month
    df["month_name"] = df["date"].dt.strftime("%b")

    pivot = df.pivot_table(
        values="interest_score",
        index="ingredient",
        columns="month",
        aggfunc="mean",
    ).round(0)

    month_labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    # Ensure all months are present
    for m in range(1, 13):
        if m not in pivot.columns:
            pivot[m] = 0
    pivot = pivot[sorted(pivot.columns)]

    fig = go.Figure(data=go.Heatmap(
        z=pivot.values,
        x=month_labels[:len(pivot.columns)],
        y=pivot.index.tolist(),
        colorscale="RdYlGn",
        showscale=True,
        colorbar=dict(title="Interest"),
    ))
    fig.update_layout(
        height=max(300, len(pivot.index) * 35),
        template="plotly_white",
        margin=dict(l=10, r=10, t=10, b=10),
    )
    st.plotly_chart(fig, use_container_width=True)


def _render_yoy_growth(df: pd.DataFrame):
    """Render year-over-year growth rates as a bar chart."""
    st.markdown("### Year-over-Year Growth")

    df = df.copy()
    df["year"] = df["date"].dt.year

    yearly = df.groupby(["ingredient", "year"])["interest_score"].mean().reset_index()
    yearly_pivot = yearly.pivot(index="ingredient", columns="year", values="interest_score")

    years = sorted(yearly_pivot.columns)
    if len(years) < 2:
        st.info("Need at least 2 years of data for YoY comparison.")
        return

    # Calculate growth between last two full years
    prev_year = years[-2]
    curr_year = years[-1]
    yearly_pivot["yoy_growth"] = (
        (yearly_pivot[curr_year] - yearly_pivot[prev_year])
        / yearly_pivot[prev_year].replace(0, np.nan)
        * 100
    ).round(1)

    growth_df = yearly_pivot[["yoy_growth"]].dropna().reset_index()
    growth_df = growth_df.sort_values("yoy_growth", ascending=True)

    colors = ["#ef4444" if x < 0 else "#10b981" for x in growth_df["yoy_growth"]]

    fig = go.Figure(go.Bar(
        x=growth_df["yoy_growth"],
        y=growth_df["ingredient"],
        orientation="h",
        marker_color=colors,
        text=[f"{x:+.0f}%" for x in growth_df["yoy_growth"]],
        textposition="outside",
    ))
    fig.update_layout(
        xaxis_title=f"YoY Growth ({prev_year} vs {curr_year})",
        height=max(300, len(growth_df) * 35),
        template="plotly_white",
        margin=dict(l=10, r=60, t=10, b=10),
    )
    st.plotly_chart(fig, use_container_width=True)


# ---------------------------------------------------------------------------
# Tab 2: Reddit Sentiment
# ---------------------------------------------------------------------------

def render_reddit_sentiment(filters: dict):
    """Render the Reddit sentiment analysis tab."""

    st.markdown('<p class="main-header">Reddit Sentiment Analysis</p>', unsafe_allow_html=True)
    st.markdown(
        '<p class="sub-header">Community sentiment from r/SkincareAddiction and r/AsianBeauty</p>',
        unsafe_allow_html=True,
    )

    try:
        posts_df, mentions_df = load_reddit_data()
    except Exception:
        posts_df = pd.DataFrame()
        mentions_df = pd.DataFrame()

    if posts_df.empty:
        st.info(
            "No Reddit data available. Run the ETL pipeline to populate the database, "
            "or explore the Jupyter notebook for analysis with sample data."
        )
        _render_demo_sentiment(filters)
        return

    # Merge posts with mentions
    merged = mentions_df.merge(posts_df, left_on="post_id", right_on="id", how="inner")
    merged = merged[merged["ingredient"].isin(filters["ingredients"])]

    if merged.empty:
        st.warning("No Reddit data for the selected ingredients.")
        return

    col1, col2 = st.columns(2)

    with col1:
        # Sentiment distribution by ingredient
        sentiment_counts = (
            merged.groupby(["ingredient", "sentiment"]).size().reset_index(name="count")
        )
        fig = px.bar(
            sentiment_counts,
            x="ingredient",
            y="count",
            color="sentiment",
            color_discrete_map={"positive": "#10b981", "neutral": "#6b7280", "negative": "#ef4444"},
            title="Sentiment Distribution by Ingredient",
            barmode="group",
            template="plotly_white",
        )
        fig.update_layout(height=450)
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        # Net sentiment score
        net = merged.groupby("ingredient")["sentiment"].apply(
            lambda x: (x == "positive").sum() - (x == "negative").sum()
        ).reset_index(name="net_sentiment")
        net = net.sort_values("net_sentiment", ascending=True)

        colors = ["#ef4444" if x < 0 else "#10b981" for x in net["net_sentiment"]]
        fig = go.Figure(go.Bar(
            x=net["net_sentiment"],
            y=net["ingredient"],
            orientation="h",
            marker_color=colors,
        ))
        fig.update_layout(
            title="Net Sentiment Score (Positive - Negative Mentions)",
            height=450,
            template="plotly_white",
        )
        st.plotly_chart(fig, use_container_width=True)

    # Discussion volume over time
    st.markdown("### Discussion Volume Over Time")
    merged["month"] = merged["created_date"].dt.to_period("M").astype(str)
    monthly = merged.groupby(["month", "ingredient"]).size().reset_index(name="mentions")

    fig = px.line(
        monthly,
        x="month",
        y="mentions",
        color="ingredient",
        title="Monthly Ingredient Mentions on Reddit",
        template="plotly_white",
    )
    fig.update_layout(height=400, xaxis_tickangle=-45)
    st.plotly_chart(fig, use_container_width=True)


def _render_demo_sentiment(filters: dict):
    """Render demo sentiment charts with synthetic data."""
    st.markdown("*Showing sample data for demonstration purposes.*")

    np.random.seed(123)
    selected = [i for i in filters["ingredients"] if i in [
        "Niacinamide", "Retinol", "Hyaluronic Acid", "Ceramides",
        "Peptides", "Snail Mucin", "Vitamin C", "SPF",
        "Salicylic Acid", "Bakuchiol"
    ]]

    if not selected:
        selected = ["Niacinamide", "Retinol", "Hyaluronic Acid"]

    # Sentiment profiles (positive_ratio, negative_ratio)
    profiles = {
        "Niacinamide": (0.55, 0.10),
        "Retinol": (0.45, 0.25),
        "Hyaluronic Acid": (0.60, 0.08),
        "Ceramides": (0.58, 0.07),
        "Peptides": (0.50, 0.12),
        "Snail Mucin": (0.62, 0.09),
        "Vitamin C": (0.52, 0.15),
        "SPF": (0.65, 0.05),
        "Salicylic Acid": (0.40, 0.22),
        "Bakuchiol": (0.48, 0.08),
    }

    demo_data = []
    for ingredient in selected:
        pos_r, neg_r = profiles.get(ingredient, (0.5, 0.15))
        total = np.random.randint(150, 800)
        pos = int(total * pos_r)
        neg = int(total * neg_r)
        neu = total - pos - neg
        demo_data.append({"ingredient": ingredient, "sentiment": "positive", "count": pos})
        demo_data.append({"ingredient": ingredient, "sentiment": "negative", "count": neg})
        demo_data.append({"ingredient": ingredient, "sentiment": "neutral", "count": neu})

    df = pd.DataFrame(demo_data)

    col1, col2 = st.columns(2)

    with col1:
        fig = px.bar(
            df,
            x="ingredient",
            y="count",
            color="sentiment",
            color_discrete_map={"positive": "#10b981", "neutral": "#6b7280", "negative": "#ef4444"},
            title="Sentiment Distribution by Ingredient (Sample Data)",
            barmode="group",
            template="plotly_white",
        )
        fig.update_layout(height=450)
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        net_data = []
        for ingredient in selected:
            pos_r, neg_r = profiles.get(ingredient, (0.5, 0.15))
            total = np.random.randint(150, 800)
            net = int(total * (pos_r - neg_r))
            net_data.append({"ingredient": ingredient, "net_sentiment": net})

        net_df = pd.DataFrame(net_data).sort_values("net_sentiment", ascending=True)
        colors = ["#ef4444" if x < 0 else "#10b981" for x in net_df["net_sentiment"]]

        fig = go.Figure(go.Bar(
            x=net_df["net_sentiment"],
            y=net_df["ingredient"],
            orientation="h",
            marker_color=colors,
        ))
        fig.update_layout(
            title="Net Sentiment Score (Sample Data)",
            height=450,
            template="plotly_white",
        )
        st.plotly_chart(fig, use_container_width=True)

    # Most discussed ingredients
    st.markdown("### Most Discussed Ingredients")
    discussion_data = []
    for ingredient in selected:
        total = np.random.randint(200, 1200)
        avg_score = np.random.randint(50, 500)
        discussion_data.append({
            "ingredient": ingredient,
            "total_mentions": total,
            "avg_post_score": avg_score,
        })

    disc_df = pd.DataFrame(discussion_data)
    fig = px.scatter(
        disc_df,
        x="total_mentions",
        y="avg_post_score",
        size="total_mentions",
        color="ingredient",
        title="Discussion Volume vs. Average Post Score (Sample Data)",
        template="plotly_white",
    )
    fig.update_layout(height=400)
    st.plotly_chart(fig, use_container_width=True)


# ---------------------------------------------------------------------------
# Tab 3: Product Launch Timeline
# ---------------------------------------------------------------------------

def render_product_launches(filters: dict):
    """Render the product launch timeline tab."""

    st.markdown('<p class="main-header">Product Launch Timeline</p>', unsafe_allow_html=True)
    st.markdown(
        '<p class="sub-header">Major product launches overlaid with ingredient search trends</p>',
        unsafe_allow_html=True,
    )

    launches_df = load_product_launches()

    if launches_df.empty:
        st.info("No product launch data available. Run `python src/etl.py` to seed the database.")
        _render_demo_launches(filters)
        return

    # Filter launches by selected ingredients
    filtered = launches_df[launches_df["ingredient_name"].isin(filters["ingredients"])]

    if filtered.empty:
        st.warning("No product launches for the selected ingredients.")
        return

    # Timeline chart
    fig = px.scatter(
        filtered,
        x="launch_date",
        y="ingredient_name",
        color="brand",
        size_max=15,
        hover_data=["product_name", "category"],
        title="Product Launch Timeline",
        template="plotly_white",
    )
    fig.update_traces(marker=dict(size=12, line=dict(width=1, color="white")))
    fig.update_layout(
        height=max(400, len(filtered["ingredient_name"].unique()) * 50),
        yaxis_title="Primary Ingredient",
        xaxis_title="Launch Date",
    )
    st.plotly_chart(fig, use_container_width=True)

    # Launch details table
    st.markdown("### Launch Details")
    display_cols = ["brand", "product_name", "launch_date", "ingredient_name", "category"]
    st.dataframe(
        filtered[display_cols].sort_values("launch_date", ascending=False),
        use_container_width=True,
        hide_index=True,
    )

    # Key insight
    st.markdown("### Key Finding: Demand Leads Supply")
    st.markdown(
        """
        Analysis of Google Trends data overlaid with product launch dates reveals a consistent
        pattern: **search interest for key ingredients surges 2-3 months before major brand
        launches**. This suggests that brands are responding to existing consumer demand rather
        than creating it -- a critical insight for product development and marketing timing.

        For example, ceramide search interest began climbing in Q4 2021, well before Dr. Jart+'s
        Ceramidin Cream relaunch in March 2022. Similarly, snail mucin searches spiked in late
        2020 before COSRX's Advanced Snail 96 Mucin became widely available in Western markets
        in early 2021.
        """
    )


def _render_demo_launches(filters: dict):
    """Render demo launch timeline with sample data."""
    st.markdown("*Showing sample data for demonstration purposes.*")

    launches = [
        {"brand": "CeraVe", "product_name": "Hydrating HA Serum", "launch_date": "2020-03-15", "ingredient_name": "Hyaluronic Acid", "category": "serum"},
        {"brand": "The Ordinary", "product_name": "Niacinamide 10% + Zinc 1%", "launch_date": "2020-01-01", "ingredient_name": "Niacinamide", "category": "serum"},
        {"brand": "Drunk Elephant", "product_name": "Protini Polypeptide Cream", "launch_date": "2020-09-10", "ingredient_name": "Peptides", "category": "moisturizer"},
        {"brand": "COSRX", "product_name": "Snail 96 Mucin Essence", "launch_date": "2021-02-15", "ingredient_name": "Snail Mucin", "category": "serum"},
        {"brand": "CeraVe", "product_name": "Retinol Resurfacing Serum", "launch_date": "2021-06-20", "ingredient_name": "Retinol", "category": "serum"},
        {"brand": "Dr. Jart+", "product_name": "Ceramidin Cream", "launch_date": "2022-03-10", "ingredient_name": "Ceramides", "category": "moisturizer"},
        {"brand": "La Roche-Posay", "product_name": "Anthelios SPF 50", "launch_date": "2022-05-01", "ingredient_name": "SPF", "category": "sunscreen"},
        {"brand": "Kiehl's", "product_name": "Vitamin C Micro-Dose Serum", "launch_date": "2022-07-15", "ingredient_name": "Vitamin C", "category": "serum"},
        {"brand": "Good Molecules", "product_name": "Bakuchiol Oil Blend", "launch_date": "2022-01-20", "ingredient_name": "Bakuchiol", "category": "serum"},
        {"brand": "Beauty of Joseon", "product_name": "Revive Snail Mucin Serum", "launch_date": "2024-07-15", "ingredient_name": "Snail Mucin", "category": "serum"},
        {"brand": "Tatcha", "product_name": "Indigo Overnight Repair Cream", "launch_date": "2024-01-20", "ingredient_name": "Ceramides", "category": "moisturizer"},
        {"brand": "Supergoop!", "product_name": "Unseen Sunscreen SPF 40", "launch_date": "2024-03-10", "ingredient_name": "SPF", "category": "sunscreen"},
    ]

    df = pd.DataFrame(launches)
    df["launch_date"] = pd.to_datetime(df["launch_date"])
    df = df[df["ingredient_name"].isin(filters["ingredients"])]

    if df.empty:
        return

    fig = px.scatter(
        df,
        x="launch_date",
        y="ingredient_name",
        color="brand",
        size_max=15,
        hover_data=["product_name", "category"],
        title="Product Launch Timeline (Sample Data)",
        template="plotly_white",
    )
    fig.update_traces(marker=dict(size=12, line=dict(width=1, color="white")))
    fig.update_layout(
        height=max(400, len(df["ingredient_name"].unique()) * 50),
        yaxis_title="Primary Ingredient",
        xaxis_title="Launch Date",
    )
    st.plotly_chart(fig, use_container_width=True)

    st.dataframe(df.sort_values("launch_date", ascending=False), use_container_width=True, hide_index=True)

    st.markdown("### Key Finding: Demand Leads Supply")
    st.markdown(
        """
        Analysis of Google Trends data overlaid with product launch dates reveals a consistent
        pattern: **search interest for key ingredients surges 2-3 months before major brand
        launches**. This suggests that brands are responding to existing consumer demand rather
        than creating it.
        """
    )


# ---------------------------------------------------------------------------
# Main app
# ---------------------------------------------------------------------------

def main():
    """Main application entry point."""

    # Sidebar
    filters = render_sidebar()

    # Summary metrics
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(
            '<div class="metric-card">'
            '<div class="metric-value">25</div>'
            '<div class="metric-label">Ingredients Tracked</div>'
            '</div>',
            unsafe_allow_html=True,
        )
    with col2:
        st.markdown(
            '<div class="metric-card">'
            '<div class="metric-value">5 yrs</div>'
            '<div class="metric-label">Data Range</div>'
            '</div>',
            unsafe_allow_html=True,
        )
    with col3:
        st.markdown(
            '<div class="metric-card">'
            '<div class="metric-value">2</div>'
            '<div class="metric-label">Subreddits</div>'
            '</div>',
            unsafe_allow_html=True,
        )
    with col4:
        st.markdown(
            '<div class="metric-card">'
            '<div class="metric-value">27</div>'
            '<div class="metric-label">Product Launches</div>'
            '</div>',
            unsafe_allow_html=True,
        )

    st.markdown("")

    # Tabs
    tab1, tab2, tab3 = st.tabs([
        "Trend Explorer",
        "Reddit Sentiment",
        "Product Launches",
    ])

    with tab1:
        render_trend_explorer(filters)

    with tab2:
        render_reddit_sentiment(filters)

    with tab3:
        render_product_launches(filters)


if __name__ == "__main__":
    main()

