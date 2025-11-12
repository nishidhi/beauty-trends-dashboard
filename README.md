# Skincare & Beauty Trends Analytics Dashboard

**Author:** Nishidhi Thulkar  
**Date:** January 2026  
**Tools:** Python, SQL, Streamlit, Plotly, Google Trends API, Reddit API

---

## Abstract

This project investigates the dynamics of skincare ingredient popularity by combining Google Trends search data, Reddit community sentiment, and product launch timelines. The goal is to identify which ingredients are gaining traction, how early search demand signals appear relative to brand launches, and what drives positive consumer sentiment in the skincare space.

## Motivation

I have been deeply interested in skincare since high school -- not just as a consumer, but as someone who reads ingredient lists, follows dermatology research, and tracks how formulations evolve across brands. When I started studying economics, I realized the beauty industry is a fascinating case study in consumer behavior, information asymmetry, and trend diffusion. Ingredients like niacinamide and snail mucin go from niche Reddit discussions to mainstream Sephora shelves in a matter of months. I wanted to quantify that pipeline.

This project sits at the intersection of my personal passion for skincare and my professional interest in data analytics. It demonstrates skills in data collection (APIs, web scraping), ETL pipelines, SQL database design, statistical analysis, and interactive visualization -- all applied to a domain I genuinely care about.

---

## ETL Pipeline Architecture

```mermaid
flowchart LR
    A[Google Trends API] -->|pytrends| B[Raw Trend Data]
    C[Reddit API] -->|PRAW| D[Raw Post Data]
    B --> E[Data Cleaning & Normalization]
    D --> E
    E --> F[Ingredient Extraction]
    E --> G[Sentiment Classification]
    F --> H[(SQLite Database)]
    G --> H
    H --> I[Streamlit Dashboard]
    H --> J[Jupyter Analysis]
    I --> K[Interactive Charts]
    J --> L[Statistical Findings]

    style A fill:#4285F4,color:#fff
    style C fill:#FF4500,color:#fff
    style H fill:#003B57,color:#fff
    style I fill:#FF4B4B,color:#fff
```

## Database Schema

```mermaid
erDiagram
    INGREDIENTS {
        int id PK
        text name
        text category
        text description
    }
    GOOGLE_TRENDS {
        int id PK
        int ingredient_id FK
        date date
        int interest_score
    }
    REDDIT_POSTS {
        int id PK
        text subreddit
        text title
        int score
        int num_comments
        date created_date
        text sentiment
    }
    REDDIT_INGREDIENT_MENTIONS {
        int id PK
        int post_id FK
        int ingredient_id FK
    }
    PRODUCT_LAUNCHES {
        int id PK
        text brand
        text product_name
        date launch_date
        int primary_ingredient_id FK
        text category
    }

    INGREDIENTS ||--o{ GOOGLE_TRENDS : "tracked in"
    INGREDIENTS ||--o{ REDDIT_INGREDIENT_MENTIONS : "mentioned in"
    REDDIT_POSTS ||--o{ REDDIT_INGREDIENT_MENTIONS : "contains"
    INGREDIENTS ||--o{ PRODUCT_LAUNCHES : "featured in"
```

---

## Key Findings

1. **Ceramides and peptides are the fastest-growing ingredients**, with year-over-year search interest increases of approximately 140% and 95% respectively between 2022 and 2024.

2. **Search demand surges 2-3 months before major product launches.** When brands like CeraVe or The Ordinary release new formulations, Google Trends data shows the primary ingredient already climbing weeks earlier -- suggesting that consumer demand leads, not follows, brand strategy.

3. **Reddit sentiment is a leading indicator for product success.** Ingredients with a high ratio of positive-to-negative mentions on r/SkincareAddiction tend to appear in successful product launches within the following quarter.

4. **Snail mucin experienced the largest absolute growth** (+180% YoY), driven heavily by Asian beauty crossover into Western markets and TikTok virality.

5. **Seasonal patterns are pronounced**: SPF interest peaks every May-June, while heavier ingredients (ceramides, squalane) spike in October-November as consumers shift to winter routines.

---

## Dashboard Preview

The Streamlit dashboard provides three interactive views:

- **Trend Explorer**: Select ingredients from a sidebar, choose a date range, and view normalized Google Trends data as interactive Plotly line charts. Includes a seasonal heatmap showing month-by-month intensity.

- **Reddit Sentiment**: Bar charts and word clouds breaking down community sentiment by ingredient. Filterable by subreddit and time period.

- **Product Launch Timeline**: A timeline overlay showing when major brands launched products alongside ingredient search trends. Highlights the lead-time gap between demand signal and product availability.

---

## How to Run

### Prerequisites

- Python 3.9+
- Reddit API credentials (for live data collection)
- Google account (for pytrends access)

### Setup

```bash
# Clone the repository
git clone https://github.com/nishidhi-thulkar/beauty-trends-dashboard.git
cd beauty-trends-dashboard

# Create a virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Initialize the database
sqlite3 data/beauty_trends.db < sql/schema.sql

# Run the ETL pipeline (requires API credentials)
python src/etl.py

# Launch the dashboard
streamlit run src/dashboard.py
```

### Running the Analysis Notebook

```bash
jupyter notebook notebooks/analysis.ipynb
```

### Environment Variables (for live data collection)

Create a `.env` file in the project root:

```
REDDIT_CLIENT_ID=your_client_id
REDDIT_CLIENT_SECRET=your_client_secret
REDDIT_USER_AGENT=beauty-trends-dashboard/1.0
```

---

## Data Sources

| Source | Description | Access |
|--------|-------------|--------|
| [Google Trends](https://trends.google.com/) | Search interest over time for skincare ingredients | Via `pytrends` Python library |
| [Reddit (r/SkincareAddiction)](https://www.reddit.com/r/SkincareAddiction/) | 2M+ member community discussing skincare routines and products | Via PRAW (Reddit API) |
| [Reddit (r/AsianBeauty)](https://www.reddit.com/r/AsianBeauty/) | 1.5M+ member community focused on Asian beauty products | Via PRAW (Reddit API) |
| Product launch dates | Manually curated from brand press releases and Sephora/Ulta listings | CSV seed data |

---

## Project Structure

```
beauty-trends-dashboard/
├── README.md
├── requirements.txt
├── LICENSE
├── .gitignore
├── data/
│   └── ingredients.csv
├── notebooks/
│   └── analysis.ipynb
├── sql/
│   └── schema.sql
└── src/
    ├── etl.py
    ├── scraper.py
    └── dashboard.py
```

---

## Technologies

- **Data Collection**: pytrends, PRAW, BeautifulSoup4, requests
- **Data Processing**: pandas, NumPy, SQLAlchemy
- **Database**: SQLite
- **Visualization**: Plotly, Matplotlib, Seaborn, Streamlit
- **Analysis**: Jupyter Notebook

---

## Future Work

- Integrate TikTok trending data via hashtag analysis
- Build a predictive model for ingredient breakout timing
- Add price tracking from major retailers (Sephora, Ulta, Amazon)
- Expand to makeup and haircare ingredient trends
- Deploy the Streamlit dashboard to Streamlit Cloud for public access

---

## License

This project is released under the MIT License. See [LICENSE](LICENSE) for details.
