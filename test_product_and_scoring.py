import unittest
import sqlite3
from product_identifier import identify_product, assess_condition
from ebay_scanner import _get_or_create_product
from opportunity_scoring import score_opportunity
from ebay_scanner import _canonical_ebay_url

class ProductAndScoringTests(unittest.TestCase):
    def test_identifies_power_tool(self):
        result = identify_product("DeWalt DCD796 cordless drill")
        self.assertEqual(result["category"], "Power Tools")
        self.assertEqual(result["brand"], "DeWalt")
        self.assertEqual(result["model"], "DCD796")

    def test_phone_category_takes_priority_over_component_keywords(self):
        result = identify_product("Apple iPhone 7 32GB with SSD storage")
        self.assertEqual(result["category"], "Phones and Tablets")

    def test_identifies_playstation_digital_edition(self):
        result = identify_product("Sony PlayStation 5 Digital Edition 1TB")
        self.assertEqual(result["brand"], "Sony")
        self.assertEqual(result["model"], "PlayStation 5 Digital Edition")
        self.assertEqual(result["category"], "Games Consoles")

    def test_identifies_samsung_galaxy_variant(self):
        result = identify_product("Samsung Galaxy S23 Ultra 256GB Unlocked")
        self.assertEqual(result["brand"], "Samsung")
        self.assertEqual(result["model"], "Galaxy S23 Ultra")

    def test_identifies_google_pixel_variant(self):
        result = identify_product("Google Pixel 8 Pro 128GB")
        self.assertEqual(result["brand"], "Google")
        self.assertEqual(result["model"], "Pixel 8 Pro")

    def test_identifies_makita_tool_model(self):
        result = identify_product("Makita DHP486 18V Brushless Combi Drill")
        self.assertEqual(result["brand"], "Makita")
        self.assertEqual(result["model"], "DHP486")

    def test_flags_untested_listing(self):
        result = assess_condition("Untested - sold as seen")
        self.assertEqual(result["risk_level"], "High")

    def test_no_verified_valuation_cannot_be_eligible(self):
        profit = {"net_profit": 20, "roi": 30, "purchase_price": 30, "recommended": True}
        score = score_opportunity(profit, {"valuation_available": False}, {"confidence": .8}, {"risk_level": "Low"})
        self.assertFalse(score["eligible"])

    def test_empty_box_is_not_a_resale_product(self):
        result = identify_product("Apple Original iPhone 14 Empty Box - Charging Cable & SIM Pin Optional")
        self.assertFalse(result["is_resale_item"])

    def test_replacement_screen_is_not_a_resale_product(self):
        result = identify_product("Genuine Original Apple iPhone 14 LCD Screen OLED Touch Display Grade A")
        self.assertFalse(result["is_resale_item"])

    def test_magsafe_case_is_not_misidentified_as_a_complete_phone(self):
        result = identify_product("GENUINE APPLE IPHONE 14 / 14 PRO / 14 PRO MAX SILICONE MAGSAFE CASE")
        self.assertFalse(result["is_resale_item"])

    def test_scanner_reuses_product_when_model_spacing_differs(self):
        import sqlite3
        from ebay_scanner import _get_or_create_product
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute("CREATE TABLE products (id INTEGER PRIMARY KEY, brand TEXT, model TEXT, category TEXT, description TEXT)")
        connection.execute("INSERT INTO products (brand,model,category) VALUES ('Sony','PlayStation5','Games Consoles')")
        identity = {"brand":"Sony","model":"PlayStation 5","category":"Games Consoles","is_resale_item":True}
        product_id = _get_or_create_product(connection, identity)
        self.assertEqual(product_id, 1)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 1)
        connection.close()

    def test_existing_product_category_is_corrected(self):
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute("CREATE TABLE products (id INTEGER PRIMARY KEY, brand TEXT, model TEXT, category TEXT, description TEXT)")
        connection.execute("INSERT INTO products (brand,model,category) VALUES ('Apple','iPhone 7','Computer Components')")
        identity = identify_product("Apple iPhone 7 32GB smartphone")
        product_id = _get_or_create_product(connection, identity)
        category = connection.execute("SELECT category FROM products WHERE id=?", (product_id,)).fetchone()[0]
        self.assertEqual(category, "Phones and Tablets")
        connection.close()

    def test_unidentified_listing_does_not_create_empty_product(self):
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute("CREATE TABLE products (id INTEGER PRIMARY KEY, brand TEXT, model TEXT, category TEXT, description TEXT)")
        identity = identify_product("Assorted used household item")
        self.assertIsNone(_get_or_create_product(connection, identity))
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 0)
        connection.close()

    def test_accessory_is_not_attached_to_complete_phone_product(self):
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute("CREATE TABLE products (id INTEGER PRIMARY KEY, brand TEXT, model TEXT, category TEXT, description TEXT)")
        identity = identify_product("GENUINE APPLE IPHONE 14 / 14 PRO / 14 PRO MAX SILICONE MAGSAFE CASE")
        self.assertIsNone(_get_or_create_product(connection, identity))
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 0)
        connection.close()

    def test_playstation_game_is_not_a_console_resale_product(self):
        result = identify_product("EA SPORTS FC 27 - Sony PlayStation 5 (PS5) BRAND NEW SEALED")
        self.assertEqual(result["category"], "Games Consoles")
        self.assertFalse(result["is_resale_item"])

    def test_playstation_hardware_title_without_console_word_is_accepted(self):
        result = identify_product("Sony PlayStation 5 Digital Edition 1TB")
        self.assertTrue(result["is_resale_item"])

    def test_playstation_console_is_a_resale_product(self):
        result = identify_product("Sony PlayStation 5 PS5 Slim Disc Edition 1TB Console")
        self.assertTrue(result["is_resale_item"])

    def test_playstation_camera_accessory_is_not_a_console_resale_product(self):
        result = identify_product("Official Sony PS5 HD Camera for PlayStation 5 with USB Cable")
        self.assertFalse(result["is_resale_item"])

    def test_complete_phone_remains_a_resale_product(self):
        result = identify_product("Apple iPhone 14 128GB Unlocked Smartphone")
        self.assertTrue(result["is_resale_item"])

    def test_non_standalone_item_cannot_be_strong_or_eligible(self):
        profit = {"net_profit": 180, "roi": 600, "purchase_price": 27, "recommended": True}
        identity = {"confidence": .9, "is_resale_item": False}
        valuation = {"valuation_available": True, "confidence_score": 90, "sales_count": 10}
        score = score_opportunity(profit, valuation, identity, {"risk_level": "Low"})
        self.assertFalse(score["eligible"])
        self.assertEqual(score["rating"], "PASS")

    def test_ebay_tracking_parameters_are_removed(self):
        url = "https://www.ebay.co.uk/itm/197876470884?_skw=iPhone&hash=abc"
        self.assertEqual(_canonical_ebay_url(url), "https://www.ebay.co.uk/itm/197876470884")

    def test_three_sales_are_review_not_buy_eligible(self):
        profit = {"net_profit": 180, "roi": 600, "purchase_price": 27, "recommended": True}
        identity = {"confidence": .9, "is_resale_item": True}
        valuation = {"valuation_available": True, "confidence_score": 60, "sales_count": 3,
                     "freshness": "recent", "recent_sales_count": 3}
        score = score_opportunity(profit, valuation, identity, {"risk_level": "Low"})
        self.assertFalse(score["eligible"])
        self.assertEqual(score["rating"], "REVIEW")

    def test_stale_sales_cannot_be_buy_eligible(self):
        profit = {"net_profit": 180, "roi": 600, "purchase_price": 27, "recommended": True}
        identity = {"confidence": .9, "is_resale_item": True}
        valuation = {"valuation_available": True, "confidence_score": 90, "sales_count": 6,
                     "freshness": "stale", "recent_sales_count": 0}
        score = score_opportunity(profit, valuation, identity, {"risk_level": "Low"})
        self.assertFalse(score["eligible"])
        self.assertIn("Insufficient recent evidence for a buy recommendation: require at least 3 completed sales within the last 90 days", score["reasons"])

    def test_three_recent_sales_and_four_total_sales_can_be_eligible(self):
        profit = {"net_profit": 20, "roi": 30, "purchase_price": 30, "recommended": True}
        identity = {"confidence": .9, "is_resale_item": True}
        valuation = {"valuation_available": True, "confidence_score": 90, "sales_count": 4,
                     "freshness": "recent", "recent_sales_count": 3}
        score = score_opportunity(profit, valuation, identity, {"risk_level": "Low"})
        self.assertTrue(score["eligible"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
