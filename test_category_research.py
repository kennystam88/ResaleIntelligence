import unittest
from urllib.parse import parse_qs, urlsplit

from category_research import category_performance, model_research_links, research_url, prioritise_researched_terms
from datetime import datetime, timezone
from ebay_scanner import scan_terms_for_cycle
from model_catalogue import GROUPS, MODELS
from focused_search import focused_candidate, FOCUSED_TERMS
from product_identifier import identify_product


class CategoryResearchTests(unittest.TestCase):
    def test_catalogue_and_rotation_cover_all_models(self):
        self.assertEqual(len(GROUPS), 10)
        self.assertEqual(len(MODELS), 100)
        self.assertEqual(len(set(FOCUSED_TERMS)), 100)
        batches = [scan_terms_for_cycle(FOCUSED_TERMS, 900, i * 900) for i in range(5)]
        self.assertTrue(all(len(batch) == 20 for batch in batches))
        self.assertEqual(set(sum(batches, [])), set(FOCUSED_TERMS))

    def test_research_links_are_uk_sold_searches(self):
        self.assertEqual(len(model_research_links()), 100)
        parsed = urlsplit(research_url("Canon EF 50mm f/1.8 STM"))
        self.assertEqual(parsed.hostname, "www.ebay.co.uk")
        self.assertEqual(parse_qs(parsed.query)["tabName"], ["SOLD"])

    def test_recent_verified_demand_prioritises_without_dropping_models(self):
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        sales = [{"brand": "Sony", "model": "WH-1000XM4", "sold_at": "2026-12-10"},
                 {"brand": "Makita", "model": "DHP482", "sold_at": "2024-01-01"}]
        terms = prioritise_researched_terms(FOCUSED_TERMS, sales, now)
        self.assertEqual(terms[0], "Sony WH-1000XM4")
        self.assertEqual(set(terms), set(FOCUSED_TERMS))

    def test_parts_are_excluded(self):
        for title in ("Canon EF 50mm f/1.8 STM lens cap", "Samsung 990 PRO SSD enclosure",
                      "DeWalt DCD796 empty case", "LEGO 75300 minifigure only"):
            with self.subTest(title=title):
                self.assertFalse(focused_candidate(title, identify_product(title), "Used"))

    def test_profit_ranking_requires_eligible_evidence(self):
        def row(brand, model, profit, eligible):
            return {"item": {"is_demo": False}, "identity": {"brand": brand, "model": model},
                    "valuation": {"valuation_available": profit is not None},
                    "profit": None if profit is None else {"net_profit": profit, "roi": 30},
                    "score": {"eligible": eligible}}
        result = category_performance([row("DeWalt", "DCD796", 20, True),
                                       row("Sony", "WH-1000XM4", 100, False),
                                       row("Makita", "DHP482", 40, True)])
        self.assertEqual(result[0]["category"], "Power tools")
        self.assertEqual(result[0]["median_net_profit"], 30)
        audio = next(c for c in result if c["category"] == "Premium audio")
        self.assertIsNone(audio["median_net_profit"])
        self.assertEqual(audio["eligible"], 0)
