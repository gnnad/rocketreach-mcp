import asyncio
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse

from rocketreach_mcp import runner, server
from rocketreach_mcp.filters import build_search_url


class BuildSearchUrlTests(unittest.TestCase):
    def test_builds_url_from_single_and_list_filters(self) -> None:
        url = build_search_url({
            "location": "United States",
            "role": ["General Counsel", "Partner"],
            "department": "Legal",
            "management_levels": ["C-Level", "Vice President"],
            "industry": "Law Firms & Legal Services - General",
            "grade": "a-",
        })
        parsed = urlparse(url)
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.netloc, "rocketreach.co")
        self.assertEqual(parsed.path, "/person")
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["geo[]"], ["United States"])
        self.assertEqual(qs["current_title[]"], ["General Counsel", "Partner"])
        self.assertEqual(qs["department[]"], ["Legal"])
        self.assertEqual(qs["management_levels[]"], ["C-Level", "Vice President"])
        self.assertEqual(qs["company_industry[]"], ["Law Firms & Legal Services - General"])
        self.assertEqual(qs["email_grade"], ["A-"])

    def test_rejects_invalid_grade_and_unknown_keys(self) -> None:
        with self.assertRaises(ValueError):
            build_search_url({"grade": "Z"})
        with self.assertRaises(ValueError):
            build_search_url({"unknown_field": "x"})
        with self.assertRaises(ValueError):
            build_search_url({})


class LimitAndServerTests(unittest.TestCase):
    def test_run_crawl_stops_at_limit_with_completed_status(self) -> None:
        async def fake_crawl(url, headless, num_pages, page_size, timeout, start, session_file, on_page, should_stop):
            await on_page(1, [
                {"email": "a@example.com", "title": "CEO"},
                {"email": "b@example.com", "title": "Partner"},
                {"email": "c@example.com", "title": "Counsel"},
            ])
            return {"success": True}

        with patch.object(runner.crawler, "crawl_rocketreach_web", side_effect=fake_crawl):
            res = asyncio.run(runner.run_crawl(
                "https://rocketreach.co/person?geo%5B%5D=US",
                start=1, num_pages=3, page_size=50, continuous=True, max_batches=0,
                headless=True, timeout=30, max_retries=1, retry_delay=0,
                exponential_backoff=False, max_seconds=0, limit=2,
            ))

        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["count"], 2)
        self.assertEqual([c["email"] for c in res["contacts"]], ["a@example.com", "b@example.com"])

    def test_crawl_contacts_requires_filters_or_url_and_builds_url(self) -> None:
        with patch.object(server, "SESSION_FILE", Path(__file__)):
            missing = asyncio.run(server.crawl_contacts())
            self.assertEqual(missing["status"], "failed")

            mock_run = AsyncMock(return_value={
                "status": "completed", "count": 0, "contacts": [],
                "pages": 0, "batches": 1, "next_start": 1, "error": None,
            })
            with patch.object(server, "run_crawl", mock_run):
                asyncio.run(server.crawl_contacts(filters={"location": "US", "grade": "A"}))
            called_url = mock_run.call_args.args[0]
            self.assertIn("geo%5B%5D=US", called_url)
            self.assertIn("email_grade=A", called_url)
            self.assertEqual(mock_run.call_args.kwargs["limit"], 100)

    def test_mcp_resources_expose_skill_and_filters(self) -> None:
        filters_doc = server.get_filter_presets()
        skill_doc = server.get_search_skill()
        self.assertIn("Law Firms & Legal Services - General", filters_doc)
        self.assertIn("crawl_contacts", skill_doc)




class FilterValuesToolTests(unittest.TestCase):
    def test_search_finds_metro_area_preset(self) -> None:
        result = server.get_filter_values(search="chicago")
        values = [m["value"] for m in result["matches"]["location"]]
        self.assertIn("IL > Chicago Area", values)

    def test_field_returns_section_and_unknown_field_errors(self) -> None:
        self.assertIn("C-Level", server.get_filter_values(field="management_levels")["values"])
        self.assertIn("error", server.get_filter_values(field="nope"))

    def test_no_args_returns_guide(self) -> None:
        result = server.get_filter_values()
        self.assertIn("crawl_contacts", result["guide"])
        self.assertIn("location", result["fields"])


if __name__ == "__main__":
    unittest.main()
