import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

import claude_research
import database
import main


class FreeLimitTests(unittest.TestCase):
    def test_repeat_ai_research_is_not_billed_twice(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        reply = {"content": [{"type": "text", "text": "No sold evidence."}]}
        with patch.object(database, "DATABASE_PATH", Path(directory.name) / "t.db"), \
                patch.dict(os.environ, {"DATABASE_URL": "", "CLAUDE_API_KEY": "x", "SOLDCOMPS_API_KEY": ""}), \
                patch("claude_research._refresh_verified_evidence", return_value={}), \
                patch("claude_research._request_research", return_value=reply) as request:
            database.initialise_database()
            listing = {"id": 1, "title": "DeWalt DCD796", "condition": "Used", "purchase_price": 40}
            first = claude_research.research_listing(dict(listing), {})
            second = claude_research.research_listing(dict(listing), {})
        self.assertEqual(request.call_count, 1)
        self.assertEqual((first["claude_invoked"], second["claude_invoked"]), (True, False))

    def test_assessments_are_rate_limited(self):
        main._assessment_calls.clear()
        self.addCleanup(main._assessment_calls.clear)
        for _ in range(20):
            main._limit_assessments()
        with self.assertRaises(HTTPException) as caught:
            main._limit_assessments()
        self.assertEqual(caught.exception.status_code, 429)
