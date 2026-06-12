============================================================
 KPD CONTRACT NOTE EXTRACTOR v1.0
 K P D & Associates, Chartered Accountants
============================================================

PURPOSE
-------
Extracts equity BUY/SELL transactions from IIFL Capital
"Contract Note cum Tax Invoice" PDFs via a browser-based
front-end, with multi-file upload and Excel output.

INSTALLATION (one-time)
-----------------------
1. Install Python 3.9+ (https://www.python.org)
2. Open Command Prompt in this folder and run:
      pip install -r requirements.txt

RUNNING
-------
1. Double-click run.bat   (or run:  python app.py)
2. Open  http://127.0.0.1:5050  in Chrome/Edge
3. Drag & drop one or more DECRYPTED contract note PDFs
4. Click "Process Contract Notes"
5. Review on-screen summary; download the Excel workbook

NOTE ON PASSWORD-PROTECTED PDFs
-------------------------------
Broker PDFs are usually password-protected (PAN-based).
Decrypt them first (e.g. with the KPD Document Toolkit /
qpdf:  qpdf --password=XXXXX --decrypt in.pdf out.pdf),
then upload the decrypted files.

EXCEL OUTPUT (4 SHEETS)
-----------------------
2. Scrip Summary    - per note, per ISIN: buy/sell qty, WAP,
                      values after brokerage, net obligation
1. Trade Details    - scrip-wise totals per contract note:
                      exchange, direction, qty, WAP, gross value,
                      with per-note expense + net Dr/Cr subtotal
3. Charges & Levies - brokerage, exchange charges, SEBI fees,
                      SGST/CGST/IGST, stamp duty, STT, net Dr/Cr
4. Position Ledger  - aggregated buy/sell per scrip with
                      average cost and net quantity

BUILT-IN VALIDATION
-------------------
The parser cross-checks summary quantities against the
trade-level annexure for every scrip; mismatches surface
as on-screen warnings. Always verify extracted figures
against original contract notes before professional use.

FILES
-----
app.py              Flask server
extractor.py        PDF parsing engine (pdfplumber)
report_writer.py    Excel report generator (openpyxl)
templates/index.html  Browser front-end
run.bat             Windows launcher
============================================================
