import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import database
from database import get_connection, initialise_database
from market_valuation import get_market_valuation

class MarketValuationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_path = database.DATABASE_PATH
        database.DATABASE_PATH = Path(self.temp_dir.name) / "test.db"
        initialise_database()
        self.connection = get_connection()
        cursor = self.connection.execute("INSERT INTO products (brand,model,category) VALUES ('TEST','Temporary','Test')")
        self.product_id = cursor.lastrowid
        self.connection.commit()

    def tearDown(self):
        self.connection.close()
        database.DATABASE_PATH = self.original_path
        self.temp_dir.cleanup()

    def add_sales(self, prices, conditions=None, days_old=None, verified=1):
        conditions = conditions or ["Used"] * len(prices)
        days_old = days_old or [10] * len(prices)
        now = datetime.now(timezone.utc)
        for i, price in enumerate(prices):
            self.connection.execute("""INSERT INTO completed_sales
                (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
                VALUES (?,?,?,?,?,?,?,?)""",
                (self.product_id,"eBay",f"TEST Temporary Test sale {i}",price,conditions[i],(now-timedelta(days=days_old[i])).isoformat(),"Synthetic test",verified))
        self.connection.commit()

    def test_exact_condition(self):
        self.add_sales([60,70,80]); result=get_market_valuation(self.product_id,"Used")
        self.assertTrue(result["valuation_available"]); self.assertEqual(result["median_price"],70); self.assertEqual(result["exact_matches"],3)

    def test_condition_adjustment(self):
        self.add_sales([100,92,80],["New","Like new","Used"]); result=get_market_valuation(self.product_id,"Used")
        self.assertTrue(result["valuation_available"]); self.assertEqual(result["median_price"],80); self.assertEqual(result["adjusted_matches"],2)

    def test_outlier_removal(self):
        self.add_sales([60,70,80,70,1000]); result=get_market_valuation(self.product_id,"Used")
        self.assertTrue(result["valuation_available"]); self.assertEqual(result["outliers_removed"],1)

    def test_insufficient_sales(self):
        self.add_sales([60,70]); self.assertFalse(get_market_valuation(self.product_id,"Used")["valuation_available"])

    def test_old_sales_reduce_confidence(self):
        self.add_sales([60,70,80],days_old=[250,260,270]); result=get_market_valuation(self.product_id,"Used")
        self.assertEqual(result["freshness"],"stale"); self.assertEqual(result["recent_sales_count"],0)

    def test_unverified_sales_ignored(self):
        self.add_sales([60,70,80],verified=0); self.assertFalse(get_market_valuation(self.product_id,"Used")["valuation_available"])

    def test_storage_capacity_must_match_target_listing(self):
        self.connection.execute("UPDATE products SET category='Phones and Tablets' WHERE id=?", (self.product_id,))
        now = datetime.now(timezone.utc).isoformat()
        for i, price in enumerate([100, 110, 120]):
            self.connection.execute("""INSERT INTO completed_sales
                (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
                VALUES (?,?,?,?,?,?,?,?)""",
                (self.product_id,"eBay",f"TEST Temporary 128GB sale {i}",price,"Used",now,"Synthetic",1))
        self.connection.execute("""INSERT INTO completed_sales
            (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
            VALUES (?,?,?,?,?,?,?,?)""",
            (self.product_id,"eBay","TEST Temporary 256GB sale",250,"Used",now,"Synthetic",1))
        self.connection.commit()
        result = get_market_valuation(self.product_id, "Used", 128)
        self.assertTrue(result["valuation_available"])
        self.assertEqual(result["sales_count"], 3)
        self.assertEqual(result["median_price"], 110)
        self.assertEqual(result["mismatched_sales_excluded"], 1)

    def test_console_storage_capacity_is_matched(self):
        self.connection.execute("UPDATE products SET category='Games Consoles' WHERE id=?", (self.product_id,))
        now = datetime.now(timezone.utc).isoformat()
        for i, price in enumerate([200, 210, 220]):
            self.connection.execute("""INSERT INTO completed_sales
                (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
                VALUES (?,?,?,?,?,?,?,?)""",
                (self.product_id,"eBay",f"TEST Temporary 1TB console sale {i}",price,"Used",now,"Synthetic",1))
        self.connection.execute("""INSERT INTO completed_sales
            (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
            VALUES (?,?,?,?,?,?,?,?)""",
            (self.product_id,"eBay","TEST Temporary 2TB console",350,"Used",now,"Synthetic",1))
        self.connection.commit()
        result = get_market_valuation(self.product_id, "Used", 1024)
        self.assertTrue(result["valuation_available"])
        self.assertEqual(result["sales_count"], 3)
        self.assertEqual(result["median_price"], 210)
        self.assertEqual(result["mismatched_sales_excluded"], 1)

    def test_ambiguous_target_storage_capacity_is_blocked(self):
        self.connection.execute("UPDATE products SET category='Computers' WHERE id=?", (self.product_id,))
        self.add_sales([100,110,120])
        result = get_market_valuation(self.product_id, "Used", -1)
        self.assertFalse(result["valuation_available"])
        self.assertIn("multiple capacity values", result["reason"])

    def test_missing_target_storage_capacity_blocks_mixed_capacity_valuation(self):
        self.connection.execute("UPDATE products SET category='Phones and Tablets' WHERE id=?", (self.product_id,))
        self.add_sales([100,110,120])
        self.connection.execute("""INSERT INTO completed_sales
            (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
            VALUES (?,?,?,?,?,?,?,?)""",
            (self.product_id,"eBay","TEST Temporary 256GB",250,"Used",
             datetime.now(timezone.utc).isoformat(),"Synthetic",1))
        self.connection.commit()
        result = get_market_valuation(self.product_id, "Used")
        self.assertFalse(result["valuation_available"])
        self.assertIn("Storage capacity is not explicit", result["reason"])

    def test_accessory_sales_are_excluded_from_valuation(self):
        self.add_sales([60,70,80])
        self.connection.execute("""INSERT INTO completed_sales
            (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
            VALUES (?,?,?,?,?,?,?,?)""",
            (self.product_id,"eBay","TEST Temporary phone case",999,"Used",
             datetime.now(timezone.utc).isoformat(),"Synthetic",1))
        self.connection.commit()
        result = get_market_valuation(self.product_id,"Used")
        self.assertTrue(result["valuation_available"])
        self.assertEqual(result["sales_count"],3)
        self.assertEqual(result["mismatched_sales_excluded"],1)

    def test_playstation_controller_and_game_are_excluded_from_console_valuation(self):
        self.connection.execute(
            "UPDATE products SET brand='Sony', model='PlayStation 5', category='Games Consoles' WHERE id=?",
            (self.product_id,),
        )
        now = datetime.now(timezone.utc).isoformat()
        for i, title in enumerate([
            "Sony PlayStation 5 PS5 Console 1TB",
            "Sony PlayStation 5 PS5 Console Disc Edition",
            "Sony PlayStation 5 PS5 Console 1TB Bundle",
            "Sony PlayStation 5 PS5 Console 1TB Standard Edition",
        ]):
            self.connection.execute(
                """INSERT INTO completed_sales
                (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
                VALUES (?,?,?,?,?,?,?,?)""",
                (self.product_id, "eBay", title, 300 + i * 10, "Used", now, "Synthetic", 1),
            )
        for title, price in (
            ("Sony DualSense Wireless Controller for PlayStation 5", 49),
            ("Funko Fusion Sony PlayStation 5", 15),
        ):
            self.connection.execute(
                """INSERT INTO completed_sales
                (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
                VALUES (?,?,?,?,?,?,?,?)""",
                (self.product_id, "eBay", title, price, "Used", now, "Synthetic", 1),
            )
        self.connection.commit()
        result = get_market_valuation(self.product_id, "Used", 1024)
        self.assertTrue(result["valuation_available"])
        self.assertEqual(result["sales_count"], 3)
        self.assertEqual(result["median_price"], 320)
        self.assertEqual(result["mismatched_sales_excluded"], 3)

    def test_dyson_brush_head_and_filter_are_excluded_from_vacuum_valuation(self):
        self.connection.execute(
            "UPDATE products SET brand='Dyson', model='Dyson V7', category='Home Appliances' WHERE id=?",
            (self.product_id,),
        )
        now = datetime.now(timezone.utc).isoformat()
        for i, title in enumerate([
            "Dyson V7 Animal Cordless Vacuum Cleaner",
            "Dyson V7 Motorhead Cordless Vacuum Cleaner",
            "Dyson V7 Absolute Cordless Vacuum Cleaner",
        ]):
            self.connection.execute(
                """INSERT INTO completed_sales
                (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
                VALUES (?,?,?,?,?,?,?,?)""",
                (self.product_id, "eBay", title, 80 + i * 5, "Used", now, "Synthetic", 1),
            )
        for title, price in (
            ("Brush Head for Dyson V7 V8 V10 Motorhead Tool", 25),
            ("Filter Kit For Dyson V7 V8 Animal", 12),
            ("Genuine Dyson V7 V8 SV25 Vacuum Rubbish Bin Lid Bucket Part", 10),
        ):
            self.connection.execute(
                """INSERT INTO completed_sales
                (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
                VALUES (?,?,?,?,?,?,?,?)""",
                (self.product_id, "eBay", title, price, "Used", now, "Synthetic", 1),
            )
        self.connection.commit()
        result = get_market_valuation(self.product_id, "Used")
        self.assertTrue(result["valuation_available"])
        self.assertEqual(result["sales_count"], 3)
        self.assertEqual(result["median_price"], 85)
        self.assertEqual(result["mismatched_sales_excluded"], 3)

    def test_iphone_14_valuation_excludes_plus_and_pro_models(self):
        self.connection.execute(
            "UPDATE products SET brand='Apple', model='iPhone 14', category='Phones and Tablets' WHERE id=?",
            (self.product_id,),
        )
        now = datetime.now(timezone.utc).isoformat()
        valid = [
            ("Apple iPhone 14 128GB White Smartphone Mobile Phone", 230),
            ("Apple iPhone 14 128GB unlocked mint condition", 250),
            ("Apple iPhone 14 128GB Black Unlocked", 270),
        ]
        invalid = [
            ("Apple iPhone 14 Plus 128GB Unlocked", 350),
            ("Apple iPhone 14 Pro 128GB Space Black", 400),
            ("Apple iPhone 14 Pro Max 128GB", 450),
        ]
        for title, price in valid + invalid:
            self.connection.execute(
                """INSERT INTO completed_sales
                (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
                VALUES (?,?,?,?,?,?,?,?)""",
                (self.product_id, "eBay", title, price, "Used", now, "Synthetic", 1),
            )
        self.connection.commit()
        result = get_market_valuation(self.product_id, "Used", 128)
        self.assertTrue(result["valuation_available"])
        self.assertEqual(result["sales_count"], 3)
        self.assertEqual(result["median_price"], 250)
        self.assertEqual(result["mismatched_sales_excluded"], 3)

    def test_different_model_variant_is_excluded(self):
        self.add_sales([60,70,80])
        self.connection.execute("""INSERT INTO completed_sales
            (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
            VALUES (?,?,?,?,?,?,?,?)""",
            (self.product_id,"eBay","TEST Temporary Pro 256GB",999,"Used",
             datetime.now(timezone.utc).isoformat(),"SoldComps",1))
        self.connection.commit()
        result = get_market_valuation(self.product_id,"Used")
        self.assertTrue(result["valuation_available"])
        self.assertEqual(result["sales_count"],3)
        self.assertEqual(result["mismatched_sales_excluded"],1)

if __name__ == "__main__":
    unittest.main(verbosity=2)
