RESALE INTELLIGENCE — CURRENT DEPLOYMENT NOTES
================================================

LIVE APPLICATION
Public URL: https://resale-intelligence-vqjp.onrender.com
Health check: /health
API documentation: /docs
GitHub repository: kennystam88/ResaleIntelligence (main branch)

CURRENT CAPABILITIES
- Collects active UK eBay listings through the official eBay Browse API.
- Applies the £15–£80 total acquisition-price filter when delivery cost is known.
- Retains listings with missing delivery costs for review but withholds profit and BUY recommendations.
- Refreshes the stored price/title/condition when a previously found listing is seen again.
- Identifies product categories and a limited set of brands/models.
- Calculates resale economics only when a verified completed-sale valuation exists.
- Requires at least 3 verified comparable completed sales before producing a market valuation.
- Provides an authenticated manual completed-sale import and CSV export.
- Does not scrape eBay or treat active asking prices as sold prices.

IMPORTANT LIMITATION
The public eBay Browse API returns active listings, not completed-sale history. eBay's Marketplace Insights API is restricted and is not generally available to new developers. Until an approved sold-data provider is available, completed-sale evidence must be entered manually. Do not enter asking prices as completed sales.

MANUAL COMPLETED-SALE IMPORT
1. In Render, open the Resale Intelligence service's Environment settings.
2. Add RESALE_ADMIN_TOKEN with a long, unique random value. Do not put the value in GitHub or share it in chat.
3. Save the environment change. Render will redeploy the service.
4. Open https://resale-intelligence-vqjp.onrender.com/docs.
5. Use GET /api/admin/products with the X-Admin-Token header to view existing product IDs.
6. Use POST /api/admin/completed-sales to add one completed sale. The API creates the product record if the exact brand/model does not already exist.
7. Supply the actual completed-sale evidence URL, sale date, sale price, condition, marketplace and exact brand/model. The endpoint accepts HTTPS evidence URLs only.
8. For multiple sales, use POST /api/admin/completed-sales/import-csv. The repository contains completed_sales_import_template.csv with the required column headings. Upload the CSV text as text/csv and use the same X-Admin-Token header. Imports are limited to 1 MB and 1,000 rows per request; the response lists rejected rows.
9. Use GET /api/admin/completed-sales.csv with the same header to export the recorded sales as a backup.

The import endpoint marks a submitted record verified because the authorised operator is attesting that the linked page is a genuine completed sale for that exact model and condition. This is not automatic verification by eBay. Check the evidence yourself. Avoid bundles, parts-only sales, materially different variants and listings with unclear final prices. A sale should not be imported if the final sold price cannot be established.

API EXAMPLE
Header:
  X-Admin-Token: <your private RESALE_ADMIN_TOKEN>

POST body:
{
  "brand": "DeWalt",
  "model": "DCD796",
  "category": "Power Tools",
  "marketplace": "eBay UK",
  "title": "DeWalt DCD796 18V XR cordless drill body",
  "sale_price": 52.00,
  "postage_price": 4.50,
  "condition": "Used - Working",
  "sold_at": "2026-12-15T12:00:00Z",
  "evidence_url": "https://www.ebay.co.uk/itm/REPLACE_WITH_REAL_COMPLETED_ITEM",
  "external_sale_id": "REPLACE_WITH_REAL_ITEM_ID"
}

The example values are illustrative. Replace them with real completed-sale evidence; never submit the example as a real sale.

DATABASE PERSISTENCE — NEON POSTGRESQL
The application now supports:
- SQLite for local development and tests (default when DATABASE_URL is absent).
- PostgreSQL for hosted deployment (when DATABASE_URL is set).
- Automatic PostgreSQL schema creation and safe additive schema migrations at startup.
- A guarded one-time migration script: migrate_sqlite_to_postgres.py.

Recommended hosting setup is Render Free + Neon Free. Neon Free currently includes
100 compute-hours per project/month, 1 GB PostgreSQL storage and 5 GB monthly
public network transfer. The compute automatically scales to zero after 5 minutes
of inactivity. These limits can change; monitor usage in the Neon Console.

NEON SETUP AND MIGRATION
1. Create a free project at https://neon.com and create/select its main database branch.
2. In Neon, open Connect and copy the POOLED connection string. Its hostname contains
   "-pooler". Use this for the running Render web application.
3. If you have a local SQLite database file that contains data you want to preserve,
   download/update the project locally and install dependencies:
     python -m pip install -r requirements.txt
4. Set DATABASE_URL in your local PowerShell session to the Neon pooled connection
   string (do not paste it into GitHub or ChatGPT):
     $env:DATABASE_URL = "YOUR_NEON_POOLED_CONNECTION_STRING"
5. If your SQLite file is not named resale_intelligence.db beside the project, set:
     $env:DATABASE_PATH = "C:\\path\\to\\your\\resale_intelligence.db"
6. Run the one-time migration:
     python migrate_sqlite_to_postgres.py
   It copies products, listings, price benchmarks, completed sales, profit
   calculations, analysis results and eBay notification audit records. It refuses
   to write if the target Neon database already contains data. The migration script
   does not delete or alter the source SQLite file.
7. In Render, open the service Environment settings and add DATABASE_URL with the
   same Neon POOLED connection string. Save it and allow the service to redeploy.
8. On startup, the application creates/updates its PostgreSQL schema and uses Neon
   instead of local SQLite. Leave DATABASE_PATH unset on Render.
9. Check the application health, scanner status and opportunity endpoints after
   the coordinated test phase.

IMPORTANT DATA-MIGRATION LIMITATION
The migration script copies a SQLite file available to the computer running the
script. It does not remotely extract Render's ephemeral SQLite database. If the
only important data is currently on Render and not in your local SQLite file,
do not assume this script will preserve it. The old Render filesystem is ephemeral
and may already have lost data after a restart or redeploy. The new Neon database
will be durable within its plan limits; it will not restore data that is no longer
available.

Use the Neon pooled connection string for the web app. Neon recommends a direct
connection for migrations that require a stable session; this migration script
uses ordinary transactional inserts and can use the pooled URL. Keep both the
pooled and direct URLs private.
RENDER ENVIRONMENT VARIABLES
Already required for live eBay scanning:
- EBAY_CLIENT_ID
- EBAY_CLIENT_SECRET
- EBAY_ENVIRONMENT=production
- EBAY_MARKETPLACE_ID=EBAY_GB
- EBAY_MIN_PRICE_GBP=15
- EBAY_MAX_PRICE_GBP=80
- EBAY_SCAN_INTERVAL_SECONDS=900

Optional:
- EBAY_SEARCH_TERMS (comma-separated override for the built-in terms)
- RESALE_ADMIN_TOKEN (required to enable protected manual sale import/export and sold-comps sync)\n- SOLDCOMPS_API_KEY (optional; enables explicit SoldComps.io UK completed-sale imports)
- CLAUDE_API_KEY (optional; enables admin-authenticated, on-demand Claude web research)
- CLAUDE_MODEL (optional; defaults to claude-sonnet-4-5)
- DATABASE_URL (Neon PostgreSQL connection string; use the pooled hostname in Render)

Do not put credentials in GitHub. Keep .env, database files and secrets out of the repository.

DEPLOYMENT
The GitHub main branch is connected to Render auto-deploy. Commits to main trigger a deployment. After the coordinated development phase is complete, perform one structured verification pass using /health, /scanner/status, /api/opportunities and the protected admin endpoints. Intermediate testing has intentionally been deferred as requested.

LOCAL TEST SUITE
Run from the project directory after dependencies are installed:
  python -m unittest -v test_profit_calculator test_market_valuation test_product_and_scoring test_sales_data test_database_backend


NOT YET IMPLEMENTED
- Automatic ingestion from Gumtree, Facebook Marketplace or Vinted.
- Automatic completed-sale data acquisition.
- Comprehensive product catalogue/variant matching.
- Automatic identification of ended/removed eBay listings.
- Image-based condition assessment or physical testing.
- A guaranteed profit outcome; scores are heuristic screening aids only.


Startup demo data
-----------------
The application no longer creates fictional demo listings on every startup by default.
Set SEED_DEMO_DATA=true only when you deliberately want the demo records seeded in that
environment. Existing demo rows are not deleted or changed by this setting.


### Capped SoldComps batch sync

A protected batch endpoint is available for staging:

POST /api/admin/sold-comps/batch/sync-candidates?product_limit=3&sales_limit=5

Send the staging RESALE_ADMIN_TOKEN in the X-Admin-Token header. The endpoint selects up to three products with active listings and no verified completed-sale records, prioritising products with the most active listings. It uses the existing strict model/title checks and duplicate protections.

The hard maximum is 3 searches x (20 search credits + 5 returned-sale credits) = 75 SoldComps credits per request. No batch calls run automatically; the endpoint only consumes credits when an administrator explicitly invokes it. Review imported model variants and storage capacity before relying on any resulting valuation.

Automatic sold collection
-------------------------
Set SOLD_COLLECTION_ENABLED=true to opt in once the SoldComps provider is configured.
The worker makes at most one search per UTC day, requesting at most twenty-five sales.
At the provider's documented rate this is at most 45 credits per day. It does not
purchase credits or change the provider plan. A product is not retried for seven days.
The daily attempt is recorded in the database, including failures, so restarts do not
repeat a charged search. Check /api/sold-collection/status for the latest result.
The default is disabled until explicitly enabled. Matching and valuation checks still
apply to imported sales. The provider is independent of eBay.

Claude web research
-------------------
Set CLAUDE_API_KEY to enable the "Ask Claude" action in the workspace evidence review.
The action is admin-authenticated and only available when there are fewer than four
matched verified sales, fewer than three recent sales, or confidence is below 70.
Claude uses web search for up to three searches per request. Its assessment and links
are advisory only: it never adds completed_sales rows, changes the valuation, or changes
BUY eligibility. Check whether each cited source really documents a completed sale,
the exact model/specification, condition and final price before importing any evidence.
Each action sends the listing title, purchase price, condition, identified brand/model
and up to eight existing verified sale summaries to Anthropic.

The dashboard's Top 10 bargains and opportunity API rank eligible listings by estimated
net profit, then ROI. Listings without sufficient evidence remain in review or unrated.

Listing freshness, Top 10 and email alerts
-----------------------------------------
The scanner records when an eBay listing was last seen. Listings not seen in
48 hours are excluded from the shortlist. Search results are capped, so this
means availability is unconfirmed, not that the listing has definitely ended.
A listing can return to the shortlist when seen again.

Open /bargains for the detailed Top 10. Only eligible, evidence-backed listings
are shown. Check /api/listing-freshness for the freshness summary.

Email alerts are off by default. To enable a daily digest, configure
EMAIL_ALERTS_ENABLED=true, ALERT_EMAIL_TO, ALERT_EMAIL_FROM, SMTP_HOST and
SMTP_PORT (default 465). SMTP_USERNAME and SMTP_PASSWORD are optional when the
relay requires them. Use the email provider's settings in the deployment
configuration. /api/email-alerts/status reports whether alerts are configured.
A digest contains up to ten newly strong opportunities. Listings already
reserved for a delivery are not sent again. An uncertain delivery is recorded
for review to avoid duplicate messages.

Buying workspace
----------------
Open /workspace and load the workspace using the existing admin token. Rules,
watchlists, purchases and comparison notes are stored in the app database and
shared across devices using that token. Saving rules changes scanner categories,
budget and profit assumptions for the whole app. An empty category selection scans
all configured categories. Price history records observed changes from the next scan.

Profit scenarios use the lowest, median and highest comparable sold prices after
valuation filtering. Recent comparable sales are a demand indicator, not a forecast
of time to sell. Purchase records calculate realised profit and variance against an
optional estimate. Marketplace searches open external sites for manual comparison;
recorded comparisons do not automatically become verified sales. The app does not
automatically collect listings from Gumtree, Facebook Marketplace or Vinted.

Set EMAIL_DAILY_SUMMARY_ENABLED=true alongside configured email alerts to send up
to ten eligible opportunities once per day, including previously sent listings.
With this option off, email alerts include only newly qualifying strong listings.
