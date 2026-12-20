import unittest

from product_matching import title_matches_product


class ProductMatchingTests(unittest.TestCase):
    def test_playstation_slim_is_not_standard_playstation_5(self):
        self.assertFalse(title_matches_product(
            "Sony PlayStation 5 Slim 1TB", "Sony", "PlayStation 5"
        ))

    def test_playstation_digital_is_not_standard_model(self):
        self.assertFalse(title_matches_product(
            "Sony PlayStation 5 Digital Edition", "Sony", "PlayStation 5"
        ))

    def test_exact_playstation_digital_edition_matches(self):
        self.assertTrue(title_matches_product(
            "Sony PlayStation 5 Digital Edition 1TB", "Sony", "PlayStation 5 Digital Edition"
        ))

    def test_exact_iphone_14_matches(self):
        self.assertTrue(title_matches_product(
            "Apple iPhone 14 128GB Midnight Unlocked", "Apple", "iPhone 14"
        ))

    def test_iphone_14_pro_is_not_standard_iphone_14(self):
        self.assertFalse(title_matches_product(
            "Apple iPhone 14 Pro 128GB Space Black", "Apple", "iPhone 14"
        ))

    def test_iphone_14_variant_after_capacity_is_rejected(self):
        self.assertFalse(title_matches_product(
            "Apple iPhone 14 128GB Pro Midnight", "Apple", "iPhone 14"
        ))

    def test_iphone_14_plus_is_not_standard_iphone_14(self):
        self.assertFalse(title_matches_product(
            "Apple iPhone 14 Plus Unlocked", "Apple", "iPhone 14"
        ))

    def test_iphone_14_pro_max_is_not_iphone_14_pro(self):
        self.assertFalse(title_matches_product(
            "Apple iPhone 14 Pro Max 256GB", "Apple", "iPhone 14 Pro"
        ))

    def test_iphone_14_pro_max_after_capacity_is_rejected(self):
        self.assertFalse(title_matches_product(
            "Apple iPhone 14 Pro 256GB Max Deep Purple", "Apple", "iPhone 14 Pro"
        ))

    def test_exact_iphone_14_pro_matches(self):
        self.assertTrue(title_matches_product(
            "Apple iPhone 14 Pro 256GB", "Apple", "iPhone 14 Pro"
        ))

    def test_extract_storage_capacity_gb(self):
        from product_matching import extract_storage_capacity
        self.assertEqual(extract_storage_capacity("Apple iPhone 14 128GB"), 128)
        self.assertEqual(extract_storage_capacity("Samsung Galaxy 1TB"), 1024)
        self.assertIsNone(extract_storage_capacity("Apple iPhone 14"))
        self.assertEqual(extract_storage_capacity("Laptop 16GB RAM 512GB SSD"), 512)
        self.assertIsNone(extract_storage_capacity("Laptop 16GB RAM"))

    def test_legacy_dyson_model_with_brand_prefix_matches(self):
        self.assertTrue(title_matches_product(
            "Dyson V7 Animal Cordless Vacuum Cleaner", "Dyson", "Dyson V7"
        ))

    def test_legacy_playstation5_model_without_space_matches(self):
        self.assertTrue(title_matches_product(
            "Sony PlayStation 5 PS5 Console 1TB", "Sony", "PlayStation5"
        ))

    def test_wrong_brand_is_rejected(self):
        self.assertFalse(title_matches_product(
            "Samsung iPhone 14 128GB", "Apple", "iPhone 14"
        ))


if __name__ == "__main__":
    unittest.main(verbosity=2)
