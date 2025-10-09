-- Beauty Trends Dashboard - Database Schema
-- SQLite database for storing skincare ingredient trends,
-- Reddit community sentiment, and product launch data.

CREATE TABLE IF NOT EXISTS ingredients (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    category TEXT,          -- 'acid', 'vitamin', 'peptide', 'oil', 'extract', 'mineral', 'other'
    description TEXT
);

CREATE TABLE IF NOT EXISTS google_trends (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
    date DATE NOT NULL,
    interest_score INTEGER CHECK(interest_score BETWEEN 0 AND 100),
    UNIQUE(ingredient_id, date)
);

CREATE TABLE IF NOT EXISTS reddit_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subreddit TEXT NOT NULL,
    title TEXT NOT NULL,
    score INTEGER DEFAULT 0,
    num_comments INTEGER DEFAULT 0,
    created_date DATE,
    sentiment TEXT CHECK(sentiment IN ('positive', 'negative', 'neutral'))
);

CREATE TABLE IF NOT EXISTS reddit_ingredient_mentions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL REFERENCES reddit_posts(id),
    ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
    UNIQUE(post_id, ingredient_id)
);

CREATE TABLE IF NOT EXISTS product_launches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    brand TEXT NOT NULL,
    product_name TEXT NOT NULL,
    launch_date DATE,
    primary_ingredient_id INTEGER REFERENCES ingredients(id),
    category TEXT          -- 'serum', 'moisturizer', 'cleanser', 'toner', 'sunscreen', 'mask'
);

-- Indexes for common query patterns
CREATE INDEX IF NOT EXISTS idx_google_trends_ingredient ON google_trends(ingredient_id);
CREATE INDEX IF NOT EXISTS idx_google_trends_date ON google_trends(date);
CREATE INDEX IF NOT EXISTS idx_reddit_posts_subreddit ON reddit_posts(subreddit);
CREATE INDEX IF NOT EXISTS idx_reddit_posts_date ON reddit_posts(created_date);
CREATE INDEX IF NOT EXISTS idx_reddit_mentions_post ON reddit_ingredient_mentions(post_id);
CREATE INDEX IF NOT EXISTS idx_reddit_mentions_ingredient ON reddit_ingredient_mentions(ingredient_id);
CREATE INDEX IF NOT EXISTS idx_product_launches_date ON product_launches(launch_date);
CREATE INDEX IF NOT EXISTS idx_product_launches_ingredient ON product_launches(primary_ingredient_id);
