"""Offline tests. Run with python -m unittest discover google_scholar_crawler."""

from contextlib import chdir, redirect_stdout
from datetime import datetime
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import requests

from main import fetch_author, main


def profile():
    """Synthetic data in the format at https://serpapi.com/google-scholar-author-api."""
    return {
        "search_metadata": {"status": "Success"},
        "search_parameters": {"engine": "google_scholar_author", "author_id": "test"},
        "author": {"name": "Test Author", "affiliations": "Example University"},
        "cited_by": {
            "table": [
                {"citations": {"all": 42, "since_2021": 31}},
                {"h_index": {"all": 6, "since_2021": 4}},
                {"i10_index": {"all": 2, "since_2021": 1}},
            ],
            "graph": [{"year": 2024, "citations": "17"}],
        },
        "articles": [{
            "citation_id": "test:one", "title": "Example", "publication": "Venue", "year": "2024",
            "cited_by": {"value": 12, "link": "https://scholar.google.com/scholar?cites=123"},
        }],
    }


def response(data, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(data).encode()
    return result


@patch.dict("os.environ", {"GOOGLE_SCHOLAR_ID": "test", "SERPAPI_KEY": "dummy-secret"})
@patch("main.requests.get")
class ProfileTests(TestCase):
    def test_author_and_badge_use_profile_total(self, get):
        data = profile()
        data["search_metadata"]["json_endpoint"] = "https://example.invalid/?api_key=dummy-secret"
        data["articles"].append({"citation_id": "test:two", "title": "Uncited"})
        get.return_value = response(data)
        with TemporaryDirectory() as directory, chdir(directory), redirect_stdout(StringIO()):
            main()
            author = json.loads(Path("results/gs_data.json").read_text())
            badge = json.loads(Path("results/gs_data_shieldsio.json").read_text())
        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], "https://serpapi.com/search.json")
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["engine"], "google_scholar_author")
        self.assertEqual(params["author_id"], "test")
        self.assertEqual(params["api_key"], "dummy-secret")
        self.assertEqual(params["hl"], "en")
        self.assertEqual(params["num"], 100)
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertNotIn("dummy-secret", json.dumps(author))
        self.assertEqual(author["scholar_id"], "test")
        self.assertEqual(author["citedby"], 42)
        self.assertEqual(author["citedby5y"], 31)
        self.assertEqual((author["hindex"], author["hindex5y"]), (6, 4))
        self.assertEqual((author["i10index"], author["i10index5y"]), (2, 1))
        self.assertEqual(author["cites_per_year"], {"2024": 17})
        datetime.strptime(author["updated"], "%Y-%m-%d %H:%M:%S.%f")
        paper = author["publications"]["test:one"]
        self.assertEqual(paper["author_pub_id"], "test:one")
        self.assertEqual(paper["num_citations"], 12)
        self.assertEqual(paper["bib"]["pub_year"], "2024")
        self.assertEqual(paper["cites_id"], ["123"])
        self.assertEqual(author["publications"]["test:two"]["num_citations"], 0)
        self.assertEqual(badge, {"schemaVersion": 1, "label": "citations", "message": "42"})

    def test_pagination(self, get):
        for offset in ("start", "cstart"):
            with self.subTest(offset=offset):
                get.reset_mock()
                first, second = profile(), profile()
                first["serpapi_pagination"] = {"next": f"https://example.invalid/?{offset}=1"}
                del second["author"], second["cited_by"]
                second["articles"][0]["citation_id"] = "test:two"
                get.side_effect = [response(first), response(second)]
                author = fetch_author("test", "dummy-secret")
                self.assertEqual(set(author["publications"]), {"test:one", "test:two"})
                self.assertEqual(get.call_count, 2)
                self.assertEqual(get.call_args.args[0], "https://serpapi.com/search.json")
                self.assertEqual(get.call_args.kwargs["params"]["start"], 1)

    def test_page_limit_stops_before_another_billable_request(self, get):
        data = profile()
        data["serpapi_pagination"] = {"next": "https://serpapi.com/search.json?start=1"}
        get.return_value = response(data)
        with patch("main.MAX_PAGES", 1), self.assertRaisesRegex(RuntimeError, "page limit"):
            fetch_author("test", "dummy-secret")
        get.assert_called_once()

    def test_reject_invalid_or_incomplete_results(self, get):
        for invalid in (
            {"search_parameters": {"author_id": "other"}},
            {"search_metadata": {"status": "Processing"}},
            {"cited_by": {"table": []}},
            {"cited_by": {"table": [{"citations": {"all": -1}}]}},
            {"articles": []},
            {"articles": [{"citation_id": "other:one", "title": "Wrong author"}]},
            {"articles": profile()["articles"] * 2},
            {"serpapi_pagination": {"next": "https://serpapi.com/search.json?start=0"}},
        ):
            with self.subTest(invalid=invalid):
                get.side_effect = [response(profile() | invalid)]
                with self.assertRaises((RuntimeError, ValueError)):
                    fetch_author("test", "dummy-secret")

    def test_failure_preserves_both_outputs_and_redacts_key(self, get):
        for error in (
            response({"error": "Invalid key dummy-secret"}, 401),
            response({"error": "Quota exceeded"}, 429),
            response({"error": "Query failed for dummy-secret"}),
            requests.Timeout("api_key=dummy-secret"),
        ):
            with self.subTest(error=type(error).__name__), TemporaryDirectory() as directory, chdir(directory):
                Path("results").mkdir()
                files = [Path("results/gs_data.json"), Path("results/gs_data_shieldsio.json")]
                for path in files:
                    path.write_text("previous")
                get.side_effect = [error]
                with redirect_stdout(StringIO()) as output, self.assertRaises(RuntimeError) as failure:
                    main()
                self.assertNotIn("dummy-secret", str(failure.exception) + output.getvalue())
                for path in files:
                    self.assertEqual(path.read_text(), "previous")

    def test_missing_key_makes_no_request(self, get):
        with patch.dict("os.environ", {"SERPAPI_KEY": ""}), self.assertRaises((RuntimeError, ValueError)):
            main()
        get.assert_not_called()
