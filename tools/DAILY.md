# Daily price and stock update (MoneyWorks -> website)

Run once a day (scheduled task). MoneyWorks must be open on Dean's PC (MoneyWorks connector).
Nothing here needs the customer password. Never put a password, price list or MoneyWorks export in this repo:
only `data/live.json` and `data/pricelist.json` (both encrypted), `keys/pub.txt`, the blank brochure template in `pdf/` (public half of the key) and these tools are committed.

## 1. Export from MoneyWorks (read only)

Large results are saved by the connector to a file under /tmp/claude-tool-results/; use those file paths.
If a result comes back inline instead, write it to a file in /tmp/kk/ with the Write tool.

a. Products (one call), `export_records`:
   - table `product`, search `type="P"`, limit `2500`
   - format `[code]\t[sellpricee]\t[selldiscountmode]\t[selldiscount]\t[stockonhand]\t[description]\t[comment]\t[supplier]\t[barcode]\t[category1]\t[category2]\n`
     (the extra columns only make the result big enough to be saved to a file)

b. Open sales orders, `export_records`, format `xml`, search `type="SOI"` (SOI = open; SOC = closed, never use it here),
   limit `10`, start `0`, then `10`, `20`, ... until a page has fewer than 10 transactions (found= shows the total).
   Never ask for more than 10 per call (bigger pages fail).

c. Sales for the last ~3 months, two `evaluate_expression` calls (server side, ~30 s each):
```
Replace(Val(`Analyse("transaction", "product", "SequenceNumber>0", "product.code", "2", ` + PeriodOffset(CurrentPer, -3) + `, ` + PeriodOffset(CurrentPer, -2) + `, "IU")`, true), "
", "........................................................................................................................|
")
```
   and the same with `PeriodOffset(CurrentPer, -1)` and `CurrentPer`. (The dots only make the result big enough to be saved to a file.)
   Do not ask for all four periods in one call - it times out.

## 2. Build and publish

```
python3 tools/kk_live.py --products <products file> --orders <order page files...> \
  --sales <sales file 1> <sales file 2> --since <first day of the month 3 months ago, yyyy-mm-dd>
```
Check the printed summary: about 1300 prices, "0 web codes not in MoneyWorks" (or a short list), and
in/low/out counts that look sensible. If the products export has fewer than 1000 rows the script stops - don't publish.

Then make the PDF price list (today's level E prices written into the brochure, locked the same way):
```
python3 tools/kk_pdf.py --products <products file>
```
It prints the number of prices and any colour groups whose colours now have different prices.

Then commit `data/live.json` and `data/pricelist.json` only, and push to `main`. GitHub Pages serves it at
https://kingkeysupplies.github.io/kingkey-data/data/live.json within a few minutes.

## Rules

- Prices: Electric2 level (`sellpricee`). Promos: sell discount mode 3, price x (1 - discount %), until the end date in
  `tools/promo.json` (update `end` and `label` each month when the promos change).
- Stock: available = on hand - still owed on open sales orders (orderqty - prevshipqty).
  Out (3) if available <= 0, low (2) if available <= max(2, 2 weeks of average sales), else in stock (1).
- The page ignores stock labels older than 4 days, and ignores the file completely if it is older than the price list edition.
- When the customer password changes, the locker makes a new key: update `keys/pub.txt` from `pub:"..."` in the new page code.

## PDF price list template (once per edition)

`pdf/template.pdf` is the brochure with blank price boxes and `pdf/positions.json` says where each price goes.
Both are made from the price list build kit with KK_DAILY=1 (see bro_build.py) when a new edition is built.
`tools/kk_pdf.py` writes `sellpricee` (Electric level E, no promo discount) into the boxes and the date on the cover.
