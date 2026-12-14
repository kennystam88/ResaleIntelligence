RESALE INTELLIGENCE - DEPLOYMENT PREPARATION

WHAT CHANGED
- Added requirements.txt for the Python runtime dependencies.
- Added render.yaml for a Render web service with a persistent 1 GB disk.
- Added /health for deployment health checks.
- Made the SQLite database path configurable through DATABASE_PATH.
- Updated .env.example with the required environment-variable names.
- Added .gitignore to keep credentials, virtual environments and databases out of Git.
- Added scanner-side .env loading for consistent local configuration.

LOCAL SAFETY
- Keep your existing .env, .venv and resale_intelligence.db.
- Do not overwrite or upload your real .env.
- Do not replace your local database with a new empty database.
- The default database path remains beside database.py, so your existing local database is retained.

LOCAL TESTS
Run from the project directory:
  .\\.venv\\Scripts\\python.exe -m unittest -v test_profit_calculator test_market_valuation test_product_and_scoring

LOCAL START
  .\\.venv\\Scripts\\python.exe -m uvicorn main:app --reload

Then check:
  http://127.0.0.1:8000/
  http://127.0.0.1:8000/docs
  http://127.0.0.1:8000/health

RENDER DEPLOYMENT
1. Extract this ZIP into your existing project folder, replacing files when prompted.
   Do NOT replace .env, .venv or resale_intelligence.db.
2. Run the tests above and confirm they pass.
3. Push the project to a PRIVATE GitHub repository. Check that .env is not staged or committed.
4. In Render, create a new Blueprint and connect that private repository.
5. Review render.yaml. It defines a Starter web service and a persistent disk mounted at /var/data.
6. Add EBAY_CLIENT_ID and EBAY_CLIENT_SECRET as secret environment values in Render.
7. Leave EBAY_NOTIFICATION_ENDPOINT and EBAY_NOTIFICATION_VERIFICATION_TOKEN unset until the public service URL is known and the appropriate eBay notification/exemption route has been confirmed.
8. Deploy, then test the generated public /health URL and dashboard.

IMPORTANT LIMITATIONS / NOT YET DONE
- No real eBay production API call is guaranteed by this package. The earlier 401 invalid_client must be retested after the eBay keyset/compliance status is resolved.
- Browse API provides active listings, not completed-sale history. Do not treat asking prices as sold prices.
- The notification endpoint's challenge response was tested locally only. Signature verification has not been validated against a real eBay-signed notification.
- The current notification handler records a minimal audit row; it does not implement account-data deletion. Do not subscribe to Marketplace Account Deletion notifications until eBay confirms the applicable exemption/requirements and the handling logic is addressed if required.
- This is a single-instance deployment configuration. Do not scale the web service horizontally while using SQLite.
- Render Starter plus persistent disk is a paid service. Confirm current pricing in Render before creating it.
