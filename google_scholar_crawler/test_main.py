"""Offline regression tests. Run with python -m unittest discover google_scholar_crawler."""

import json
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import requests

from main import fetch_author, main


def page(status=200, user="test", paper="one", more=False):
    response = requests.Response()
    response.status_code = status
    response._content = f"""
        <link rel="canonical" href="https://scholar.google.com/citations?user={user}">
        <div id="gsc_prf_in">Test Author</div>
        <div class="gsc_prf_il">Example University</div>
        <div class="gsc_prf_il" id="gsc_prf_ivh">No verified email</div>
        <table><tr>{''.join(f'<td class="gsc_rsb_std">{i}</td>' for i in (42, 31, 6, 4, 2, 1))}</tr>
        <tr class="gsc_a_tr"><td>
            <a class="gsc_a_at" href="/citations?citation_for_view={user}:{paper}">Example</a>
            <a class="gsc_a_ac" href="/scholar?cites=123">12</a>
        </td></tr></table>
        <button id="gsc_bpf_more" {'' if more else 'disabled'}></button>
    """.encode()
    return response


@patch("main.requests.get")
class ProfileTests(TestCase):
    def test_outputs_use_one_profile_request(self, get):
        get.return_value = page()
        with TemporaryDirectory() as directory, chdir(directory), patch.dict(
            "os.environ", {"GOOGLE_SCHOLAR_ID": "test", "SCRAPER_API_KEY": ""}
        ):
            main()
            author = json.loads(Path("results/gs_data.json").read_text())
            badge = json.loads(Path("results/gs_data_shieldsio.json").read_text())
        get.assert_called_once()
        self.assertEqual(author["publications"]["test:one"]["num_citations"], 12)
        self.assertEqual(author["citedby"], 42)
        self.assertEqual(badge, {"schemaVersion": 1, "label": "citations", "message": "42"})

    def test_configured_fallback(self, get):
        get.side_effect = [page(503), page()]
        self.assertEqual(fetch_author("test", "dummy")["citedby"], 42)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.args[0], "https://api.scraperapi.com/")
        self.assertEqual(get.call_args.kwargs["params"]["url"], get.call_args_list[0].args[0])

    def test_failed_fetch_leaves_previous_results_intact(self, get):
        get.side_effect = [page(429), requests.Timeout("api_key=dummy")]
        with TemporaryDirectory() as directory, chdir(directory), patch.dict(
            "os.environ", {"GOOGLE_SCHOLAR_ID": "test", "SCRAPER_API_KEY": "dummy"}
        ):
            Path("results").mkdir()
            old = Path("results/gs_data.json")
            old.write_text("previous")
            with self.assertRaisesRegex(RuntimeError, "ScraperAPI") as failure:
                main()
            self.assertNotIn("dummy", str(failure.exception))
            self.assertEqual(old.read_text(), "previous")
            self.assertFalse(Path("results/gs_data_shieldsio.json").exists())
        self.assertEqual(get.call_count, 2)

    def test_reject_wrong_profile(self, get):
        get.return_value = page(user="someone_else")
        with self.assertRaisesRegex(ValueError, "Wrong Scholar profile"):
            fetch_author("test")
        get.assert_called_once()

    def test_pagination(self, get):
        get.side_effect = [page(more=True), page(paper="two")]
        papers = fetch_author("test")["publications"]
        self.assertEqual(set(papers), {"test:one", "test:two"})
        self.assertEqual(get.call_count, 2)
