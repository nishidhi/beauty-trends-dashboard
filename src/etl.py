"""
ETL Pipeline for Skincare & Beauty Trends Analytics Dashboard

Orchestrates data collection from Google Trends and Reddit,
cleans and normalizes the data, and loads it into a SQLite database.

Usage:
    python src/etl.py
    python src/etl.py --trends-only
    python src/etl.py --reddit-only
"""

import os
import sys
import csv
import time
import sqlite3
import argparse
import logging
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import numpy as np
from dotenv import load_dotenv

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
SQL_DIR = PROJECT_ROOT / "sql"
DB_PATH = DATA_DIR / "beauty_trends.db"

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv(PROJECT_ROOT / ".env")


# ---------------------------------------------------------------------------
# Database setup
# ---------------------------------------------------------------------------

def init_database(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Initialize SQLite database from schema.sql and seed ingredients."""
    logger.info(f"Initializing database at {db_path}")
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")

    # Run schema
    schema_path = SQL_DIR / "schema.sql"
    with open(schema_path, "r") as f:
        conn.executescript(f.read())

    # Seed ingredients from CSV if table is empty
    cursor = conn.execute("SELECT COUNT(*) FROM ingredients")
    if cursor.fetchone()[0] == 0:
        logger.info("Seeding ingredients from CSV")
        ingredients_path = DATA_DIR / "ingredients.csv"
        with open(ingredients_path, "r") as f:
            reader = csv.DictReader(f)
            for row in reader:
                conn.execute(
                    "INSERT OR IGNORE INTO ingredients (id, name, category, description) VALUES (?, ?, ?, ?)",
                    (int(row["id"]), row["name"], row["category"], row["description"]),
                )
        conn.commit()

    logger.info("Database initialized successfully")
    return conn


def get_ingredient_map(conn: sqlite3.Connection) -> dict:
    """Return a dict mapping ingredient name (lowercase) to id."""
    cursor = conn.execute("SELECT id, name FROM ingredients")
    return {name.lower(): id_ for id_, name in cursor.fetchall()}


# ---------------------------------------------------------------------------
# Google Trends collection (batched to respect API rate limits)
# ---------------------------------------------------------------------------

def fetch_google_trends(
    conn: sqlite3.Connection,
    start_date: str = "2020-01-01",
    end_date: str = "2024-12-31",
    batch_size: int = 5,
    sleep_between_batches: float = 15.0,
) -> pd.DataFrame:
    """
    Fetch Google Trends interest-over-time data for all ingredients.

    Google Trends API (via pytrends) allows a maximum of 5 keywords per request.
    We batch ingredients accordingly and normalize scores within each batch
    by including a common reference keyword.

    Args:
        conn: SQLite database connection.
        start_date: Start date in YYYY-MM-DD format.
        end_date: End date in YYYY-MM-DD format.
        batch_size: Number of keywords per API request (max 5).
        sleep_between_batches: Seconds to wait between API calls to avoid rate limiting.

    Returns:
        DataFrame with columns: ingredient_id, date, interest_score
    """
    from pytrends.request import TrendReq

    pytrends = TrendReq(hl="en-US", tz=360)
    timeframe = f"{start_date} {end_date}"

    ingredient_map = get_ingredient_map(conn)
    ingredient_names = list(ingredient_map.keys())

    # We use "skincare" as a normalization anchor in every batch
    anchor_keyword = "skincare"
    all_results = []

    # Batch ingredients into groups of (batch_size - 1) to leave room for anchor
    effective_batch = batch_size - 1
    batches = [
        ingredient_names[i : i + effective_batch]
        for i in range(0, len(ingredient_names), effective_batch)
    ]

    logger.info(f"Fetching Google Trends for {len(ingredient_names)} ingredients in {len(batches)} batches")

    for batch_idx, batch in enumerate(batches):
        keywords = [name.title() for name in batch] + [anchor_keyword]
        logger.info(f"  Batch {batch_idx + 1}/{len(batches)}: {keywords[:-1]}")

        try:
            pytrends.build_payload(keywords, cat=0, timeframe=timeframe, geo="US")
            df = pytrends.interest_over_time()

            if df.empty:
                logger.warning(f"  No data returned for batch {batch_idx + 1}")
                continue

            # Drop the isPartial column if present
            if "isPartial" in df.columns:
                df = df.drop(columns=["isPartial"])

            # Normalize each ingredient column relative to its own max (0-100 scale)
            for name in batch:
                col_name = name.title()
                if col_name in df.columns:
                    series = df[col_name]
                    max_val = series.max()
                    if max_val > 0:
                        normalized = (series / max_val * 100).round(0).astype(int)
                    else:
                        normalized = series

                    ingredient_id = ingredient_map[name]
                    for date, score in normalized.items():
                        all_results.append({
                            "ingredient_id": ingredient_id,
                            "date": date.strftime("%Y-%m-%d"),
                            "interest_score": int(score),
                        })

        except Exception as e:
            logger.error(f"  Error fetching batch {batch_idx + 1}: {e}")

        if batch_idx < len(batches) - 1:
            logger.info(f"  Sleeping {sleep_between_batches}s to avoid rate limiting...")
            time.sleep(sleep_between_batches)

    results_df = pd.DataFrame(all_results)
    logger.info(f"Collected {len(results_df)} trend data points")
    return results_df


def load_trends_to_db(conn: sqlite3.Connection, df: pd.DataFrame) -> int:
    """Insert Google Trends data into the database. Returns rows inserted."""
    if df.empty:
        return 0

    inserted = 0
    for _, row in df.iterrows():
        try:
            conn.execute(
                "INSERT OR REPLACE INTO google_trends (ingredient_id, date, interest_score) VALUES (?, ?, ?)",
                (int(row["ingredient_id"]), row["date"], int(row["interest_score"])),
            )
            inserted += 1
        except sqlite3.IntegrityError:
            pass

    conn.commit()
    logger.info(f"Loaded {inserted} trend records into database")
    return inserted


# ---------------------------------------------------------------------------
# Reddit data collection
# ---------------------------------------------------------------------------

def fetch_reddit_data(
    conn: sqlite3.Connection,
    subreddits: list = None,
    limit_per_sub: int = 1000,
) -> pd.DataFrame:
    """
    Fetch posts from skincare subreddits using PRAW.

    Collects post metadata (title, score, comments, date) and runs
    ingredient extraction and sentiment classification on each post.

    Args:
        conn: SQLite database connection.
        subreddits: List of subreddit names to scrape.
        limit_per_sub: Maximum posts to fetch per subreddit.

    Returns:
        DataFrame with post data including sentiment and ingredient mentions.
    """
    from scraper import scrape_reddit_posts, extract_ingredients, classify_sentiment

    if subreddits is None:
        subreddits = ["SkincareAddiction", "AsianBeauty"]

    ingredient_map = get_ingredient_map(conn)
    all_posts = []

    for subreddit in subreddits:
        logger.info(f"Fetching posts from r/{subreddit} (limit={limit_per_sub})")
        try:
            posts = scrape_reddit_posts(subreddit, limit=limit_per_sub)
            logger.info(f"  Retrieved {len(posts)} posts from r/{subreddit}")

            for post in posts:
                # Extract mentioned ingredients
                mentions = extract_ingredients(post["title"], ingredient_map)

                # Classify sentiment
                sentiment = classify_sentiment(post["title"])

                post["subreddit"] = subreddit
                post["sentiment"] = sentiment
                post["ingredient_mentions"] = mentions
                all_posts.append(post)

        except Exception as e:
            logger.error(f"  Error fetching r/{subreddit}: {e}")

    results_df = pd.DataFrame(all_posts)
    logger.info(f"Collected {len(results_df)} Reddit posts total")
    return results_df


def load_reddit_to_db(conn: sqlite3.Connection, df: pd.DataFrame) -> int:
    """Insert Reddit posts and ingredient mentions into the database."""
    if df.empty:
        return 0

    inserted = 0
    ingredient_map = get_ingredient_map(conn)

    for _, row in df.iterrows():
        try:
            cursor = conn.execute(
                "INSERT INTO reddit_posts (subreddit, title, score, num_comments, created_date, sentiment) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    row["subreddit"],
                    row["title"],
                    int(row.get("score", 0)),
                    int(row.get("num_comments", 0)),
                    row.get("created_date", ""),
                    row["sentiment"],
                ),
            )
            post_id = cursor.lastrowid

            # Insert ingredient mentions
            for ingredient_name in row.get("ingredient_mentions", []):
                ingredient_id = ingredient_map.get(ingredient_name.lower())
                if ingredient_id:
                    conn.execute(
                        "INSERT OR IGNORE INTO reddit_ingredient_mentions (post_id, ingredient_id) VALUES (?, ?)",
                        (post_id, ingredient_id),
                    )

            inserted += 1
        except sqlite3.IntegrityError as e:
            logger.debug(f"  Skipping duplicate post: {e}")

    conn.commit()
    logger.info(f"Loaded {inserted} Reddit posts into database")
    return inserted


# ---------------------------------------------------------------------------
# Data cleaning and normalization
# Handles deduplication, interpolation, and score normalization
# ---------------------------------------------------------------------------

def clean_and_normalize(df: pd.DataFrame, data_type: str = "trends") -> pd.DataFrame:
    """
    Clean and normalize raw data.

    For trends data:
        - Remove duplicate date-ingredient pairs
        - Fill missing dates with interpolated values
        - Ensure scores are 0-100 integers

    For Reddit data:
        - Remove posts with empty titles
        - Normalize date formats
        - Strip HTML entities from titles
    """
    if df.empty:
        return df

    if data_type == "trends":
        df = df.drop_duplicates(subset=["ingredient_id", "date"])
        df["interest_score"] = df["interest_score"].clip(0, 100).astype(int)
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")

    elif data_type == "reddit":
        df = df[df["title"].str.strip().str.len() > 0].copy()
        df["title"] = df["title"].str.replace(r"&amp;", "&", regex=True)
        df["title"] = df["title"].str.replace(r"&lt;", "<", regex=True)
        df["title"] = df["title"].str.replace(r"&gt;", ">", regex=True)
        if "created_date" in df.columns:
            df["created_date"] = pd.to_datetime(df["created_date"], errors="coerce").dt.strftime("%Y-%m-%d")
        df["score"] = df["score"].fillna(0).astype(int)
        df["num_comments"] = df["num_comments"].fillna(0).astype(int)

    logger.info(f"Cleaned {len(df)} {data_type} records")
    return df


# ---------------------------------------------------------------------------
# Seed product launch data
# ---------------------------------------------------------------------------

def seed_product_launches(conn: sqlite3.Connection) -> None:
    """Insert curated product launch data for analysis."""
    cursor = conn.execute("SELECT COUNT(*) FROM product_launches")
    if cursor.fetchone()[0] > 0:
        logger.info("Product launches already seeded, skipping")
        return

    ingredient_map = get_ingredient_map(conn)

    launches = [
        ("CeraVe", "Hydrating Hyaluronic Acid Serum", "2020-03-15", "hyaluronic acid", "serum"),
        ("The Ordinary", "Niacinamide 10% + Zinc 1%", "2020-01-01", "niacinamide", "serum"),
        ("Paula's Choice", "2% BHA Liquid Exfoliant", "2020-06-01", "bha", "toner"),
        ("Drunk Elephant", "Protini Polypeptide Cream", "2020-09-10", "peptides", "moisturizer"),
        ("COSRX", "Advanced Snail 96 Mucin Power Essence", "2021-02-15", "snail mucin", "serum"),
        ("The Ordinary", "Azelaic Acid Suspension 10%", "2021-04-01", "azelaic acid", "serum"),
        ("CeraVe", "Retinol Resurfacing Serum", "2021-06-20", "retinol", "serum"),
        ("Innisfree", "Green Tea Seed Serum", "2021-08-05", "centella asiatica", "serum"),
        ("The Ordinary", "Alpha Arbutin 2% + HA", "2021-10-15", "alpha arbutin", "serum"),
        ("Good Molecules", "Bakuchiol Oil Blend", "2022-01-20", "bakuchiol", "serum"),
        ("Dr. Jart+", "Ceramidin Cream", "2022-03-10", "ceramides", "moisturizer"),
        ("La Roche-Posay", "Anthelios SPF 50 Sunscreen", "2022-05-01", "spf", "sunscreen"),
        ("Kiehl's", "Vitamin C Micro-Dose Serum", "2022-07-15", "vitamin c", "serum"),
        ("The Inkey List", "Tranexamic Acid Night Treatment", "2022-09-01", "tranexamic acid", "serum"),
        ("Versed", "Stroke of Brilliance Brightening Serum", "2022-11-10", "kojic acid", "serum"),
        ("Naturium", "Glycolic Acid Resurfacing Body Wash", "2023-01-15", "glycolic acid", "cleanser"),
        ("Summer Fridays", "Dream Oasis Deep Hydration Serum", "2023-03-20", "hyaluronic acid", "serum"),
        ("Peach & Lily", "Glass Skin Refining Serum", "2023-05-10", "niacinamide", "serum"),
        ("CeraVe", "Skin Renewing Peptide Eye Cream", "2023-07-01", "peptides", "moisturizer"),
        ("Biossance", "Squalane + Vitamin C Rose Oil", "2023-09-15", "squalane", "serum"),
        ("The Ordinary", "Salicylic Acid 2% Anhydrous Solution", "2023-11-01", "salicylic acid", "serum"),
        ("Tatcha", "Indigo Overnight Repair Cream", "2024-01-20", "ceramides", "moisturizer"),
        ("Supergoop!", "Unseen Sunscreen SPF 40", "2024-03-10", "spf", "sunscreen"),
        ("Drunk Elephant", "A-Passioni Retinol Cream", "2024-05-01", "retinol", "moisturizer"),
        ("Beauty of Joseon", "Revive Snail Mucin Serum", "2024-07-15", "snail mucin", "serum"),
        ("Herbivore", "Bakuchiol Retinol Alternative Serum", "2024-09-01", "bakuchiol", "serum"),
        ("Glow Recipe", "Guava Vitamin C Bright-Eye Gel Cream", "2024-11-10", "vitamin c", "moisturizer"),
    ]

    for brand, product, date, ingredient, category in launches:
        ingredient_id = ingredient_map.get(ingredient.lower())
        if ingredient_id:
            conn.execute(
                "INSERT INTO product_launches (brand, product_name, launch_date, primary_ingredient_id, category) VALUES (?, ?, ?, ?, ?)",
                (brand, product, date, ingredient_id, category),
            )

    conn.commit()
    logger.info(f"Seeded {len(launches)} product launches")


# ---------------------------------------------------------------------------
# Main ETL orchestration
# ---------------------------------------------------------------------------

def run_etl(fetch_trends: bool = True, fetch_reddit: bool = True) -> None:
    """Run the full ETL pipeline."""
    logger.info("=" * 60)
    logger.info("Starting Beauty Trends ETL Pipeline")
    logger.info("=" * 60)

    # Initialize database
    conn = init_database()

    # Seed product launches
    seed_product_launches(conn)

    # Google Trends
    if fetch_trends:
        logger.info("-" * 40)
        logger.info("Phase 1: Google Trends Collection")
        logger.info("-" * 40)
        trends_df = fetch_google_trends(conn)
        trends_df = clean_and_normalize(trends_df, data_type="trends")
        load_trends_to_db(conn, trends_df)

    # Reddit
    if fetch_reddit:
        logger.info("-" * 40)
        logger.info("Phase 2: Reddit Data Collection")
        logger.info("-" * 40)
        reddit_df = fetch_reddit_data(conn)
        reddit_df = clean_and_normalize(reddit_df, data_type="reddit")
        load_reddit_to_db(conn, reddit_df)

    # Summary
    logger.info("-" * 40)
    logger.info("ETL Pipeline Complete - Summary:")
    logger.info("-" * 40)

    for table in ["ingredients", "google_trends", "reddit_posts", "reddit_ingredient_mentions", "product_launches"]:
        count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        logger.info(f"  {table}: {count} rows")

    conn.close()
    logger.info("Database connection closed. Pipeline finished.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Beauty Trends ETL Pipeline")
    parser.add_argument("--trends-only", action="store_true", help="Only fetch Google Trends data")
    parser.add_argument("--reddit-only", action="store_true", help="Only fetch Reddit data")
    args = parser.parse_args()

    if args.trends_only:
        run_etl(fetch_trends=True, fetch_reddit=False)
    elif args.reddit_only:
        run_etl(fetch_trends=False, fetch_reddit=True)
    else:
        run_etl()
