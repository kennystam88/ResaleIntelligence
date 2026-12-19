RESALE INTELLIGENCE — CURRENT DEPLOYMENT NOTES
================================================

LIVE APPLICATION
Public URL: https://resale-intelligence-vqjp.onrender.com
Health check: /health
API documentation: /docs
GitHub repository: kennystam88/ResaleIntelligence (main branch)

CURRENT CAPABILITIES
- Collects active UK eBay listings through the official eBay Browse API.
- Applies the £15–£80 total acquisition-price filter (including quoted shipping).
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

DATA RETENTION / RENDER
The current Render service is on the free plan and uses the local SQLite database. Render's free service filesystem is ephemeral: data can be lost when the service restarts, redeploys or is moved to another host. The CSV export endpoint provides a manual backup of completed-sale records, but it does not make the live database persistent. Do not treat the current free deployment as a durable data store.

A persistent Render disk requires a paid service. Alternatively, a managed PostgreSQL database would require a planned database migration and a suitable provider. No paid upgrade or external database has been enabled. Before collecting a substantial verified-sales dataset, choose and configure durable storage.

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
- RESALE_ADMIN_TOKEN (required to enable protected manual sale import/export)

Do not put credentials in GitHub. Keep .env, database files and secrets out of the repository.

DEPLOYMENT
The GitHub main branch is connected to Render auto-deploy. Commits to main trigger a deployment. After the coordinated development phase is complete, perform one structured verification pass using /health, /scanner/status, /api/opportunities and the protected admin endpoints. Intermediate testing has intentionally been deferred as requested.

LOCAL TEST SUITE
Run from the project directory after dependencies are installed:
  python -m unittest -v test_profit_calculator test_market_valuation test_product_and_scoring test_sales_data


NOT YET IMPLEMENTED
- Automatic completed-sale data acquisition.
- Automatic ingestion from Gumtree, Facebook Marketplace or Vinted.
- Durable database storage on the current free Render service.
- Comprehensive product catalogue/variant matching.
- Automatic identification of ended/removed eBay listings.
- Image-based condition assessment or physical testing.
- A guaranteed profit outcome; scores are heuristic screening aids only.
