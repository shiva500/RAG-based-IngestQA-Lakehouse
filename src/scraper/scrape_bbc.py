# src/scraper/scrape_bbc_rss.py

import feedparser
import requests
from bs4 import BeautifulSoup
import json
import os
import argparse
from typing import List, Dict

RSS_URL = "http://feeds.bbci.co.uk/news/rss.xml"
USER_AGENT = "Mozilla/5.0 (compatible; IngestQA-Lakehouse/1.0; +https://shivharibaral.com)"

def fetch_article_content(url: str) -> str:
    """
    Fetch the HTML at `url`, parse it, and extract the main text
    from the first <article> tag (or fall back to all <p>).
    """
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=10)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    # Try to find a semantic <article> container
    article = soup.find("article")
    if article:
        paras = article.find_all("p")
    else:
        # fallback: any <p> on the page
        paras = soup.find_all("p")

    # join and normalize whitespace
    text = "\n\n".join(p.get_text(strip=True) for p in paras if p.get_text(strip=True))
    return text

def scrape_bbc_rss() -> List[Dict]:
    """
    Fetch the BBC News RSS feed, extract headlines + URLs,
    then fetch each URL and pull down its main text.
    """
    feed = feedparser.parse(RSS_URL)
    items = []

    for entry in feed.entries:
        title = entry.title
        url   = entry.link

        # fetch and parse the article itself
        try:
            content = fetch_article_content(url)
        except Exception as e:
            print(f"Failed to fetch content for {url}: {e}")
            content = ""

        items.append({
            "title":   title,
            "url":     url,
            "content": content,
        })

    return items

def main(output_path: str):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    articles = scrape_bbc_rss()
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(articles, f, ensure_ascii=False, indent=2)
    print(f"Scraped {len(articles)} BBC articles to {output_path}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Scrape BBC News via RSS and include article text"
    )
    parser.add_argument(
        "-o", "--output",
        required=True,
        help="Path to save the JSON output"
    )
    args = parser.parse_args()
    main(args.output)
