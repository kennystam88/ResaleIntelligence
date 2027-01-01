import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from personal_research import personal_assessments


class PersonalResearchTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        self.item = dict(id=1, product_id=2, brand="Makita", model="DHP482", category="Power Tools",
                         condition="Used", title="Makita DHP482 cordless drill", purchase_price=40, is_demo=False)
        self.row = dict(item=self.item, identity={"confidence": 1, "is_resale_item": True},
                        condition={"risk_level": "Low"})
        self.costs = dict(fee=10, post=4, pack=1, repair=0, returns=0, target=10, roi=20)

    def sale(self, i, **changes):
        return dict(brand="Makita", model="DHP482", category="Power Tools", condition="Used",
                    title="Makita DHP482 cordless drill", sale_price=90+i, sold_at="2026-12-10",
                    evidence_url=f"https://www.ebay.co.uk/itm/{100000000+i}") | changes

    def test_existing_engine_calculates_personal_candidate(self):
        a = personal_assessments([self.row], [self.sale(i) for i in range(1, 5)], self.costs, self.now)["1"]
        self.assertEqual(a["estimate"], 92.5)
        self.assertEqual(a["profit"], 38.25)
        self.assertTrue(a["candidate"])

    def test_duplicate_condition_and_old_sales_do_not_qualify(self):
        sales = [self.sale(1), self.sale(1, evidence_url="https://www.ebay.co.uk/itm/name/100000001?x=2"),
                 self.sale(2, condition="New"), self.sale(3, sold_at="2025-01-01")]
        a = personal_assessments([self.row], sales, self.costs, self.now)["1"]
        self.assertEqual(a["count"], 2)
        self.assertFalse(a["candidate"])

    def test_unknown_shipping_withholds_personal_profit_and_candidate(self):
        self.row["shipping_unknown"] = True
        assessment = personal_assessments(
            [self.row], [self.sale(i) for i in range(1, 5)], self.costs, self.now
        )["1"]
        self.assertIsNone(assessment["profit"])
        self.assertFalse(assessment["sufficient"])
        self.assertFalse(assessment["candidate"])
        self.assertTrue(assessment["shipping_unknown"])

    def test_parts_and_different_configurations_do_not_count(self):
        sales = [self.sale(1, title="Makita DHP482 stator"), self.sale(2, title="Makita DHP482 bare tool")]
        self.assertEqual(personal_assessments([self.row], sales, self.costs, self.now), {})

    def test_demo_and_ambiguous_capacity_are_excluded(self):
        self.item["is_demo"] = True
        self.assertEqual(personal_assessments([self.row], [self.sale(1)], self.costs, self.now), {})
        self.item["is_demo"] = False
        self.item["title"] += " 128GB / 256GB"
        self.assertEqual(personal_assessments([self.row], [self.sale(1)], self.costs, self.now), {})

    def test_api_models_and_audit_page(self):
        from main import PersonalResearchInput, personal_assessments_api, feature_audit_page
        today = datetime.now(timezone.utc).date().isoformat()
        request = PersonalResearchInput(sales=[self.sale(i, sold_at=today) for i in range(1, 5)], costs=self.costs)
        with patch("main.build_opportunities", return_value=[self.row]):
            result = personal_assessments_api(request)
        self.assertTrue(result["assessments"]["1"]["candidate"])
        self.assertEqual(feature_audit_page().body.count(b"<li>"), 60)
