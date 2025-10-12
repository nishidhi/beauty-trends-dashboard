"""
Data Collection Module for Skincare & Beauty Trends Dashboard

Handles Reddit post scraping, ingredient extraction from text,
and rule-based sentiment classification for skincare discussions.

This module can be used standalone or called from the ETL pipeline.

Usage:
    from scraper import scrape_reddit_posts, extract_ingredients, classify_sentiment
"""

import os
import re
import time
import logging
from datetime import datetime
from typing import Optional

import praw
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Reddit scraping
# ---------------------------------------------------------------------------

def get_reddit_client() -> praw.Reddit:
    """Create and return an authenticated Reddit client."""
    client_id = os.getenv("REDDIT_CLIENT_ID")
    client_secret = os.getenv("REDDIT_CLIENT_SECRET")
    user_agent = os.getenv("REDDIT_USER_AGENT", "beauty-trends-dashboard/1.0")

    if not client_id or not client_secret:
        raise EnvironmentError(
            "Reddit API credentials not found. "
            "Set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET in your .env file. "
            "Create an app at https://www.reddit.com/prefs/apps/"
        )

    return praw.Reddit(
        client_id=client_id,
        client_secret=client_secret,
        user_agent=user_agent,
    )


def scrape_reddit_posts(
    subreddit_name: str,
    limit: int = 1000,
    sort: str = "top",
    time_filter: str = "all",
) -> list[dict]:
    """
    Scrape posts from a subreddit.

    Args:
        subreddit_name: Name of the subreddit (without r/ prefix).
        limit: Maximum number of posts to retrieve.
        sort: Sort order - 'top', 'hot', 'new', or 'controversial'.
        time_filter: Time filter for 'top' sort - 'all', 'year', 'month', 'week', 'day'.

    Returns:
        List of dicts with keys: title, score, num_comments, created_date, url
    """
    reddit = get_reddit_client()
    subreddit = reddit.subreddit(subreddit_name)

    if sort == "top":
        submissions = subreddit.top(time_filter=time_filter, limit=limit)
    elif sort == "hot":
        submissions = subreddit.hot(limit=limit)
    elif sort == "new":
        submissions = subreddit.new(limit=limit)
    elif sort == "controversial":
        submissions = subreddit.controversial(time_filter=time_filter, limit=limit)
    else:
        raise ValueError(f"Invalid sort order: {sort}. Use 'top', 'hot', 'new', or 'controversial'.")

    posts = []
    for submission in submissions:
        created_date = datetime.utcfromtimestamp(submission.created_utc).strftime("%Y-%m-%d")
        posts.append({
            "title": submission.title,
            "score": submission.score,
            "num_comments": submission.num_comments,
            "created_date": created_date,
            "url": submission.url,
        })

    logger.info(f"Scraped {len(posts)} posts from r/{subreddit_name}")
    return posts


def scrape_reddit_posts_pushshift(
    subreddit_name: str,
    start_date: str = "2020-01-01",
    end_date: str = "2024-12-31",
    limit: int = 5000,
) -> list[dict]:
    """
    Alternative scraper using the Pushshift API for historical data.

    Pushshift provides access to historical Reddit data beyond what
    the standard Reddit API exposes. Useful for building a comprehensive
    dataset spanning multiple years.

    Args:
        subreddit_name: Name of the subreddit.
        start_date: Start date (YYYY-MM-DD).
        end_date: End date (YYYY-MM-DD).
        limit: Maximum posts to retrieve.

    Returns:
        List of post dicts.
    """
    import requests

    base_url = "https://api.pushshift.io/reddit/search/submission"
    start_ts = int(datetime.strptime(start_date, "%Y-%m-%d").timestamp())
    end_ts = int(datetime.strptime(end_date, "%Y-%m-%d").timestamp())

    posts = []
    after = start_ts

    while len(posts) < limit and after < end_ts:
        params = {
            "subreddit": subreddit_name,
            "after": after,
            "before": end_ts,
            "size": min(100, limit - len(posts)),
            "sort": "asc",
            "sort_type": "created_utc",
        }

        try:
            response = requests.get(base_url, params=params, timeout=30)
            response.raise_for_status()
            data = response.json().get("data", [])

            if not data:
                break

            for item in data:
                posts.append({
                    "title": item.get("title", ""),
                    "score": item.get("score", 0),
                    "num_comments": item.get("num_comments", 0),
                    "created_date": datetime.utcfromtimestamp(item["created_utc"]).strftime("%Y-%m-%d"),
                    "url": f"https://reddit.com{item.get('permalink', '')}",
                })

            after = data[-1]["created_utc"] + 1
            time.sleep(1)  # Rate limiting

        except Exception as e:
            logger.error(f"Pushshift API error: {e}")
            break

    logger.info(f"Scraped {len(posts)} historical posts from r/{subreddit_name}")
    return posts


# ---------------------------------------------------------------------------
# Ingredient extraction
# ---------------------------------------------------------------------------

# Mapping of ingredient names and common aliases to canonical names
INGREDIENT_ALIASES = {
    "retinol": ["retinol", "retinoid", "retin-a", "tretinoin", "adapalene", "vitamin a"],
    "niacinamide": ["niacinamide", "vitamin b3", "nicotinamide"],
    "hyaluronic acid": ["hyaluronic acid", "hyaluronic", "ha serum", "sodium hyaluronate"],
    "salicylic acid": ["salicylic acid", "salicylic", "sal acid"],
    "vitamin c": ["vitamin c", "vit c", "l-ascorbic", "ascorbic acid", "l ascorbic"],
    "ceramides": ["ceramide", "ceramides"],
    "peptides": ["peptide", "peptides", "copper peptide", "matrixyl"],
    "aha": ["aha", "alpha hydroxy"],
    "bha": ["bha", "beta hydroxy"],
    "glycolic acid": ["glycolic acid", "glycolic"],
    "lactic acid": ["lactic acid", "lactic"],
    "squalane": ["squalane", "squalene"],
    "bakuchiol": ["bakuchiol"],
    "azelaic acid": ["azelaic acid", "azelaic"],
    "snail mucin": ["snail mucin", "snail essence", "snail secretion", "cosrx snail"],
    "centella asiatica": ["centella", "cica", "centella asiatica", "tiger grass", "madecassoside"],
    "tranexamic acid": ["tranexamic acid", "tranexamic"],
    "alpha arbutin": ["alpha arbutin", "arbutin"],
    "kojic acid": ["kojic acid", "kojic"],
    "benzoyl peroxide": ["benzoyl peroxide", "bp cream", "benzoyl"],
    "tea tree oil": ["tea tree", "tea tree oil", "melaleuca"],
    "rosehip oil": ["rosehip oil", "rosehip", "rosa mosqueta"],
    "zinc": ["zinc oxide", "zinc", "zinc sunscreen"],
    "spf": ["spf", "sunscreen", "sun protection", "broad spectrum", "uv protection"],
    "collagen": ["collagen", "procollagen", "marine collagen"],
}


def extract_ingredients(text: str, ingredient_map: Optional[dict] = None) -> list[str]:
    """
    Extract skincare ingredient mentions from text.

    Uses a curated alias dictionary to match ingredient names and their
    common variations in natural language text. Case-insensitive matching
    with word boundary detection to avoid false positives.

    Args:
        text: Input text (e.g., Reddit post title or body).
        ingredient_map: Optional dict of {name: id} for filtering to known ingredients.

    Returns:
        List of canonical ingredient names found in the text.
    """
    if not text:
        return []

    text_lower = text.lower()
    found = set()

    for canonical_name, aliases in INGREDIENT_ALIASES.items():
        for alias in aliases:
            # Use word boundary matching to avoid partial matches
            pattern = r"\b" + re.escape(alias) + r"\b"
            if re.search(pattern, text_lower):
                # If an ingredient_map is provided, verify the ingredient exists
                if ingredient_map is None or canonical_name in ingredient_map:
                    found.add(canonical_name)
                break  # Found a match for this ingredient, move to next

    return sorted(found)


# ---------------------------------------------------------------------------
# Sentiment classification
# ---------------------------------------------------------------------------

# Curated word lists for skincare-specific sentiment analysis
POSITIVE_WORDS = {
    # General positive
    "love", "amazing", "holy grail", "hg", "best", "great", "excellent",
    "fantastic", "wonderful", "perfect", "favorite", "favourite", "obsessed",
    "recommend", "recommended", "miracle", "game changer", "game-changer",
    "life changing", "life-changing", "repurchase", "transformed",
    # Skincare-specific positive outcomes
    "cleared", "glowing", "hydrated", "smooth", "soft", "bright", "brightened",
    "radiant", "plump", "plumped", "healed", "faded", "improved", "helped",
    "reduced", "calmed", "soothing", "gentle", "moisturizing", "effective",
    "works", "worked", "results", "before and after", "progress",
}

NEGATIVE_WORDS = {
    # General negative
    "hate", "worst", "terrible", "horrible", "awful", "disappointing",
    "disappointed", "waste", "overrated", "overhyped", "regret",
    "not worth", "don't recommend", "avoid", "scam", "useless",
    # Skincare-specific negative outcomes
    "breakout", "broke out", "breaking out", "purging", "irritated",
    "irritation", "burning", "stinging", "redness", "rash", "reaction",
    "allergic", "clogged", "clogging", "peeling", "flaking", "drying",
    "dried out", "damaged", "worse", "worsened", "ruined", "destroyed",
    "acne", "pimples", "painful",
}


def classify_sentiment(text: str) -> str:
    """
    Classify the sentiment of skincare-related text.

    Uses a rule-based approach with curated positive and negative word lists
    specific to skincare discussions. This domain-specific approach outperforms
    generic sentiment classifiers for beauty content because it understands
    that words like "acid" and "peel" are neutral in skincare context.

    Args:
        text: Input text to classify.

    Returns:
        'positive', 'negative', or 'neutral'
    """
    if not text:
        return "neutral"

    text_lower = text.lower()

    positive_count = sum(1 for word in POSITIVE_WORDS if word in text_lower)
    negative_count = sum(1 for word in NEGATIVE_WORDS if word in text_lower)

    # Apply a simple scoring threshold
    if positive_count > negative_count and positive_count >= 1:
        return "positive"
    elif negative_count > positive_count and negative_count >= 1:
        return "negative"
    else:
        return "neutral"


def compute_sentiment_scores(texts: list[str]) -> dict:
    """
    Compute aggregate sentiment statistics for a collection of texts.

    Args:
        texts: List of text strings to analyze.

    Returns:
        Dict with keys: total, positive, negative, neutral,
        positive_ratio, negative_ratio, net_sentiment
    """
    sentiments = [classify_sentiment(t) for t in texts]
    total = len(sentiments)

    if total == 0:
        return {
            "total": 0,
            "positive": 0,
            "negative": 0,
            "neutral": 0,
            "positive_ratio": 0.0,
            "negative_ratio": 0.0,
            "net_sentiment": 0.0,
        }

    pos = sentiments.count("positive")
    neg = sentiments.count("negative")
    neu = sentiments.count("neutral")

    return {
        "total": total,
        "positive": pos,
        "negative": neg,
        "neutral": neu,
        "positive_ratio": round(pos / total, 3),
        "negative_ratio": round(neg / total, 3),
        "net_sentiment": round((pos - neg) / total, 3),
    }


# ---------------------------------------------------------------------------
# Standalone usage
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Demo: test ingredient extraction and sentiment classification
    sample_posts = [
        "Holy grail! The Ordinary Niacinamide 10% + Zinc cleared my acne in 2 weeks",
        "CeraVe moisturizer with ceramides broke me out badly, terrible reaction",
        "Has anyone tried snail mucin? Thinking about adding it to my routine",
        "Vitamin C serum + hyaluronic acid = glowing skin. Best combo ever!",
        "The retinol purge is real but my skin looks amazing after 3 months",
        "Salicylic acid cleanser caused burning and redness on my sensitive skin",
        "Bakuchiol is a great retinol alternative if you have sensitive skin",
        "SPF is non-negotiable. I use La Roche-Posay Anthelios every single day",
    ]

    print("=" * 70)
    print("Ingredient Extraction & Sentiment Classification Demo")
    print("=" * 70)

    for post in sample_posts:
        ingredients = extract_ingredients(post)
        sentiment = classify_sentiment(post)
        print(f"\nPost: {post}")
        print(f"  Ingredients: {ingredients}")
        print(f"  Sentiment:   {sentiment}")

    print("\n" + "=" * 70)
    scores = compute_sentiment_scores(sample_posts)
    print(f"Aggregate Sentiment: {scores}")
