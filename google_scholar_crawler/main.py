"""Fetch the public Scholar profile and publish only validated data."""

from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
import requests
from scholarly.author_parser import AuthorParser


class ProfilePages:
    """Provide scholarly's parser with bounded, single-page requests."""

    logger = logging.getLogger(__name__)

    def __init__(self, scholar_id, api_key=None):
        self.scholar_id = scholar_id
        self.api_key = api_key
        self.pages = 0

    def _get_soup(self, path):
        # AuthorParser requests another page only for profiles with >100 papers.
        self.pages += 1
        if self.pages > 10:
            raise RuntimeError("Unexpected pagination. Refusing to publish partial results.")

        url = "https://scholar.google.com" + path
        try:
            return self.get_profile("Scholar", url, timeout=(5, 20))
        except RuntimeError as error:
            if not self.api_key:
                raise
            print(f"{error} Trying the configured ScraperAPI endpoint once.", flush=True)

        return self.get_profile(
            "ScraperAPI", "https://api.scraperapi.com/",
            params={"api_key": self.api_key, "url": url},
            timeout=(5, 75), allow_redirects=False,
        )

    def get_profile(self, source, url, **options):
        try:
            response = requests.get(url, **options)
        except requests.RequestException as error:
            # A requests exception can contain the entire URL, including the API key.
            raise RuntimeError(f"{source} request failed ({type(error).__name__}).") from None
        if response.status_code != 200:
            raise RuntimeError(f"{source} returned HTTP {response.status_code}.")

        soup = BeautifulSoup(response.content.decode("utf-8", errors="replace").replace("\xa0", " "), "html.parser")
        canonical = soup.select_one('link[rel="canonical"][href]')
        if not canonical or not soup.select_one("tr.gsc_a_tr"):
            raise RuntimeError(f"{source} did not return a publication list.")
        if parse_qs(urlsplit(canonical["href"]).query).get("user") != [self.scholar_id]:
            raise ValueError("Wrong Scholar profile. Refusing to publish.")
        return soup


def fetch_author(scholar_id, api_key=None):
    # search_author_id() followed by fill() would request the same profile twice.
    parser = AuthorParser(ProfilePages(scholar_id, api_key))
    author = parser.fill(
        parser.get_author(scholar_id),
        sections=["basics", "indices", "counts", "publications"],
    )
    if author["scholar_id"] != scholar_id or not isinstance(author.get("citedby"), int) or author["citedby"] < 0:
        raise ValueError("Invalid Scholar identity or citation total.")
    papers = {paper["author_pub_id"]: paper for paper in author["publications"]}
    if not papers or len(papers) != len(author["publications"]) or any(
        not key.startswith(scholar_id + ":") for key in papers
    ):
        raise ValueError("Empty, duplicate, or unrelated publication records.")
    author["publications"] = papers
    author["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")
    return author


def main():
    author = fetch_author(os.environ["GOOGLE_SCHOLAR_ID"], os.environ.get("SCRAPER_API_KEY"))
    badge = {"schemaVersion": 1, "label": "citations", "message": str(author["citedby"])}
    output = Path("results")
    output.mkdir(exist_ok=True)
    (output / "gs_data.json").write_text(json.dumps(author, ensure_ascii=False), encoding="utf-8")
    (output / "gs_data_shieldsio.json").write_text(json.dumps(badge), encoding="utf-8")
    print(f"Fetched {len(author['publications'])} publications and {author['citedby']} citations.")


if __name__ == "__main__":
    main()
