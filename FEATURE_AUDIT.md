# Resale Intelligence feature audit

This is an inventory of features found in the current application. The original
60-plus proposal was not available in the accessible conversation history, so
this inventory cannot establish a one-to-one match with that proposal.

**Public** means the dashboard exposes the feature. **Workspace** means the
existing workspace contains the feature. **Partial** identifies a limitation.
These labels describe the implementation. They do not imply every workspace
interaction has been exercised on the live service.

## Discovery

1. Public — eBay listing discovery
2. Public — model and category search
3. Public — category filtering
4. Public — price sorting
5. Public — recently seen sorting
6. Public — listing links
7. Public — observed asking-price history
8. Public — accessory and part exclusion
9. Public — listing freshness labels
10. Partial — scan rotation depends on hosting availability and eBay responses

## Evidence and valuation

11. Public — sold-search links
12. Public — free Product Research links
13. Public — priority model groups
14. Public — reviewed-sale entry
15. Public — CSV template download
16. Public — CSV import with review
17. Public — evidence CSV export
18. Public — personal estimates through the app valuation engine
19. Public — duplicate, condition and capacity checks
20. Partial — automatic third-party sold-price feed is unavailable

## Decisions and economics

21. Public — personal opportunity ranking
22. Public — net profit calculation
23. Public — return on investment
24. Public — maximum purchase price
25. Public — postage and packaging costs
26. Public — repair costs and returns allowance
27. Public — fee and profit targets
28. Workspace — side-by-side comparison
29. Workspace — travel cost calculator
30. Workspace — negotiation scenarios

## Tracking

31. Public — saved listings
32. Public — listing stages
33. Public — personal notes
34. Public — actual profit entry
35. Public — expected and actual sale prices
36. Public — forecast error summary
37. Public — notes export and import
38. Workspace — inventory reporting
39. Workspace — time-to-sell reporting
40. Workspace — stock reconciliation

## Monitoring and research

41. Public — optional browser price reminders while open
42. Workspace — saved searches
43. Workspace — watchlist price drops
44. Workspace — listing review inbox
45. Workspace — specification checklist
46. Workspace — photo review
47. Workspace — category concentration
48. Workspace — cash-flow calendar
49. Workspace — weekly review
50. Workspace — search performance reporting

## Marketplaces and planning

51. Public — Gumtree search links
52. Public — Vinted search links
53. Workspace — manual marketplace listings
54. Workspace — cross-market comparisons
55. Workspace — marketplace fee assumptions
56. Workspace — bundle valuation
57. Workspace — repair economics
58. Workspace — loss-limit planning
59. Workspace — growth simulator
60. Partial — automatic Gumtree and Vinted monitoring is unavailable

## Evidence boundaries

Personal research is stored in the browser and sent to the app for calculation.
It is never inserted into the server's verified-sales table by this workflow.
Export the CSV and browser notes for backup. The existing server import is a
separate workflow. Browser reminders require an open page. Hosting may sleep.
No feature proves a profit until actual resale results have been recorded.
