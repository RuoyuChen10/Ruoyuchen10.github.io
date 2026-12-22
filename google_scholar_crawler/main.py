"""Update the site's two Google Scholar JSON files using SerpApi's author API."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

import requests


ENDPOINT = "https://serpapi.com/search.json"
MAX_PAGES = 10  # Bound the number of searches charged for a single run.


def fetch_page(scholar_id, api_key, start):
    params = {
        "engine": "google_scholar_author",
        "author_id": scholar_id,
        "hl": "en",
        "num": 100,
        "api_key": api_key,
    }
    if start:
        params["start"] = start
    try:
        response = requests.get(ENDPOINT, params=params, timeout=(5, 75), allow_redirects=False)
    except requests.RequestException as error:
        # Request exceptions can include the entire URL, including the private key.
        raise RuntimeError(f"SerpApi request failed ({type(error).__name__}).") from None
    if response.status_code != 200:
        raise RuntimeError(f"SerpApi returned HTTP {response.status_code}.")
    try:
        data = response.json()
    except ValueError:
        raise RuntimeError("SerpApi returned invalid JSON.") from None
    if not isinstance(data, dict) or data.get("error"):
        raise RuntimeError("SerpApi returned an error. Check the account's search history.")
    if (data.get("search_metadata") or {}).get("status") != "Success":
        raise RuntimeError("SerpApi did not return a successful author search.")
    if (data.get("search_parameters") or {}).get("author_id") != scholar_id:
        raise ValueError("Wrong Scholar profile. Refusing to publish.")
    return data


def count(value):
    # SerpApi returns integers for the table and strings for graph points.
    if isinstance(value, str) and value.isdecimal():
        value = int(value)
    if type(value) is not int or value < 0:
        raise ValueError("Invalid or missing Scholar count.")
    return value


def profile(data, scholar_id):
    info = data.get("author") or {}
    if not isinstance(info, dict) or not info.get("name"):
        raise ValueError("Missing Scholar author.")
    cited = data.get("cited_by") or {}
    author = {
        "container_type": "Author",
        "filled": ["basics", "publications", "indices", "counts"],
        "scholar_id": scholar_id,
        "source": "AUTHOR_PROFILE_PAGE",
        "name": info["name"],
        "affiliation": info.get("affiliations", ""),
        "interests": [item["title"] for item in info.get("interests") or [] if item.get("title")],
        "cites_per_year": {
            str(point["year"]): count(point.get("citations")) for point in cited.get("graph") or []
        },
        "publications": {},
    }
    if info.get("thumbnail"):
        author["url_picture"] = info["thumbnail"]
    if info.get("website") or info.get("homepage"):
        author["homepage"] = info.get("website") or info["homepage"]
    domain = re.search(r"([\w.-]+\.[\w-]+)$", info.get("email") or "")
    if domain:
        author["email_domain"] = "@" + domain.group(1)

    # The author total is independent of the per-paper counts.
    metrics = {name: values for row in cited.get("table") or [] for name, values in row.items()}
    for field, key in (("citations", "citedby"), ("h_index", "hindex"), ("i10_index", "i10index")):
        if field != "citations" and field not in metrics:
            continue
        values = metrics.get(field) or {}
        author[key] = count(values.get("all"))
        for period, value in values.items():
            if re.fullmatch(r"since_\d{4}", period):
                author[key + "5y"] = count(value)
    return author


def publication(article):
    cited = article.get("cited_by") or {}
    value = cited.get("value")
    bib = {"title": article["title"], "citation": article.get("publication", "")}
    if article.get("year"):
        bib["pub_year"] = str(article["year"])
    paper = {
        "container_type": "Publication",
        "source": "AUTHOR_PUBLICATION_ENTRY",
        "bib": bib,
        "filled": False,
        "author_pub_id": article["citation_id"],
        "num_citations": 0 if value in (None, "") else count(value),
    }
    if cited.get("link"):
        paper["citedby_url"] = cited["link"]
        cites = parse_qs(urlsplit(cited["link"]).query).get("cites")
        if cites:
            paper["cites_id"] = cites[0].split(",")
    return paper


def fetch_author(scholar_id, api_key=None):
    api_key = (api_key or "").strip()
    if not api_key:
        raise RuntimeError("Set SERPAPI_KEY in the repository's Actions secrets.")
    if not scholar_id:
        raise ValueError("Missing GOOGLE_SCHOLAR_ID.")

    start = 0
    for _ in range(MAX_PAGES):
        data = fetch_page(scholar_id, api_key, start)
        if start == 0:
            author = profile(data, scholar_id)
        papers = author["publications"]
        articles = data.get("articles")
        if not isinstance(articles, list) or not articles:
            raise ValueError("Missing Scholar publications. Refusing to publish.")
        for article in articles:
            if not isinstance(article, dict) or not article.get("title"):
                raise ValueError("Missing Scholar publication title.")
            key = str(article.get("citation_id") or "")
            owner, _, paper_id = key.partition(":")
            if owner != scholar_id or not paper_id or key in papers:
                raise ValueError("Invalid, duplicate, or unrelated publication.")
            papers[key] = publication(article)

        link = (data.get("serpapi_pagination") or {}).get("next")
        if not link:
            author["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")
            return author

        # Only consume the offset. Never send credentials to a URL from the response.
        query = parse_qs(urlsplit(link).query)
        start = len(papers)
        if query.get("start", query.get("cstart")) != [str(start)]:
            raise RuntimeError("Unexpected SerpApi page offset. Refusing to publish partial results.")
    raise RuntimeError("SerpApi page limit reached. Refusing to publish partial results.")


def main():
    author = fetch_author(os.environ["GOOGLE_SCHOLAR_ID"], os.environ.get("SERPAPI_KEY"))
    badge = {"schemaVersion": 1, "label": "citations", "message": str(author["citedby"])}
    output = Path("results")
    output.mkdir(exist_ok=True)
    (output / "gs_data.json").write_text(json.dumps(author, ensure_ascii=False), encoding="utf-8")
    (output / "gs_data_shieldsio.json").write_text(json.dumps(badge), encoding="utf-8")
    print(f"Fetched {len(author['publications'])} publications and {author['citedby']} citations.")


if __name__ == "__main__":
    main()
