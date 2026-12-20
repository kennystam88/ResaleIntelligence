import unittest
from evidence_queue import build_evidence_queue


class EvidenceQueueTests(unittest.TestCase):
    def row(self, product=1, price=30):
        return {"item": {"product_id": product, "title": "Apple iPhone 14 128GB",
                         "condition": "Used", "purchase_price": price, "is_demo": 0,
                         "listing_url": "https://www.ebay.co.uk/itm/123"},
                "identity": {"brand": "Apple", "model": "iPhone 14", "is_resale_item": True},
                "valuation": {"sales_count": 2, "recent_sales_count": 2},
                "condition": {"risk_level": "Low"}, "score": {"eligible": False}}

    def test_groups_matching_listings_and_keeps_lowest_price(self):
        groups = build_evidence_queue([self.row(price=35), self.row(price=25), self.row(2)], lambda _: 128)
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0]["listing_count"], 2)
        self.assertEqual(groups[0]["lowest_purchase_price"], 25)
        self.assertIn("128GB", groups[0]["query"])

    def test_excludes_demo_risk_and_ambiguous_capacity(self):
        demo, risk = self.row(), self.row(2)
        demo["item"]["is_demo"] = 1
        risk["condition"]["risk_level"] = "High"
        self.assertEqual(build_evidence_queue([demo, risk], lambda _: 128), [])
        self.assertEqual(build_evidence_queue([self.row()], lambda _: -1), [])

    def test_excludes_sufficient_evidence(self):
        row = self.row()
        row["valuation"] = {"valuation_available": True, "sales_count": 4,
                            "recent_sales_count": 4, "confidence_score": 75}
        self.assertEqual(build_evidence_queue([row], lambda _: 128), [])

    def test_removes_repeated_brand_from_search(self):
        row = self.row()
        row["identity"].update(brand="Dyson", model="Dyson V7")
        self.assertEqual(build_evidence_queue([row], lambda _: None)[0]["query"], "Dyson V7")
