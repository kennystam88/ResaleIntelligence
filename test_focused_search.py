import unittest
from unittest.mock import patch

from focused_search import FOCUSED_MODELS, focused_candidate, focused_search_enabled, review_candidate
from product_identifier import identify_product


class FocusedSearchTests(unittest.TestCase):
    def test_all_default_models_can_be_identified(self):
        for brand, model in FOCUSED_MODELS:
            prefix = "" if model.lower().startswith(brand.lower() + " ") else brand + " "
            descriptor = " vacuum cleaner" if brand == "Dyson" else " console" if brand == "Nintendo" else ""
            title = f"{prefix}{model}{descriptor} used working"
            with self.subTest(title=title):
                self.assertTrue(focused_candidate(title, identify_product(title), "Used"))

    def test_parts_faults_and_unidentified_items_are_rejected(self):
        for title in ("Dyson V7 battery vacuum cleaner", "DeWalt DCD796 drill faulty",
                      "Cordless drill 18V", "Makita DHP482 charger"):
            with self.subTest(title=title):
                self.assertFalse(focused_candidate(title, identify_product(title), "Used"))

    def test_identified_products_outside_catalogue_are_retained_only_for_review(self):
        title = "Makita DHP486 18V brushless combi drill"
        identity = identify_product(title)
        self.assertFalse(focused_candidate(title, identity, "Used"))
        self.assertTrue(review_candidate(title, identity, "Used"))
        self.assertFalse(review_candidate(title + " faulty", identity, "Used"))

    def test_accessories_are_not_review_candidates(self):
        title = "Makita DHP486 replacement motor"
        self.assertFalse(review_candidate(title, identify_product(title), "Used"))

    def test_custom_search_terms_keep_custom_behaviour(self):
        with patch.dict("os.environ", {"EBAY_SEARCH_TERMS": "camera lens"}):
            self.assertFalse(focused_search_enabled())
