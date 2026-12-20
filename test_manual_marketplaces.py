import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database
from manual_marketplaces import ManualListing, save_manual_listing, manual_listings, archive_manual_listing
from main import opportunities_api


class ManualMarketplaceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = patch.object(database, "DATABASE_PATH", Path(self.directory.name) / "test.db")
        self.path.start()
        self.env = patch.dict(os.environ, {"DATABASE_URL": "", "RESALE_ADMIN_TOKEN": "local-test-workspace"})
        self.env.start()
        database.initialise_database()

    def tearDown(self):
        self.env.stop()
        self.path.stop()
        self.directory.cleanup()

    def test_record_update_and_archive_both_marketplaces(self):
        for market, url in (("Gumtree", "https://www.gumtree.com/p/test/123456789"),
                            ("Vinted", "https://www.vinted.co.uk/items/123456789")):
            data = dict(marketplace=market, title="Nike Air Max 90 trainers", brand="Nike", model="Air Max 90",
                        category="Clothing and Footwear", condition="Used", url=url,
                        asking_price=30, delivery=3, buyer_fee=2)
            result = save_manual_listing(ManualListing(**data), "local-test-workspace")
            self.assertEqual(result["purchase_price"], 35)
            data.update(listing_id=result["listing_id"], asking_price=25)
            updated = save_manual_listing(ManualListing(**data), "local-test-workspace")
            self.assertEqual(updated["listing_id"], result["listing_id"])
        self.assertEqual(len(manual_listings()), 2)
        rows = opportunities_api(limit=100, offset=0)["opportunities"]
        self.assertEqual({r["marketplace"] for r in rows}, {"Gumtree", "Vinted"})
        self.assertTrue(all(r["manual"] and r["purchase_price"] == 30 for r in rows))
        archive_manual_listing(rows[0]["listing_id"], "local-test-workspace")
        self.assertEqual(opportunities_api(limit=100, offset=0)["total"], 1)


if __name__ == "__main__":
    unittest.main()
