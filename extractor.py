"""
Contract Note Extractor - Extraction Engine
============================================
Handles TWO IIFL contract note formats automatically:

FORMAT A - FY 2025-26 "CONTRACT NOTE CUM TAX INVOICE"
  - Separate scrip summary table, trades in annexure section
  - Date format: "Apr 09 2026"

FORMAT B - FY 2024-25 "CONTRACT NOTE"
  - Trades in PDF table (pdfplumber table extraction required)
  - Security name includes ISIN e.g. "EDELWEISS - INE532F01054"
  - Date format: "07/04/2025"
  - Charges in table rows on last page

Version 1.6 | Auto-detects format per file
"""

import re
from collections import defaultdict
from datetime import datetime
import pdfplumber


def _num(s):
    if s is None:
        return 0.0
    s = str(s).replace(",", "").replace("`", "").strip()
    if s in ("", "-", "--"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _cell(row, idx):
    """Safely get a cell value from a table row."""
    try:
        v = row[idx]
        return (v or "").strip() if v else ""
    except (IndexError, TypeError):
        return ""


# ================================================================
# FORMAT A  -  FY 2025-26  "CONTRACT NOTE CUM TAX INVOICE"
# ================================================================

CHARGE_LABELS_A = [
    ("Payin / Payout Obligation",       "payin_payout"),
    ("Brokerage-(Taxable",              "brokerage"),
    ("Exchange Transaction Charges",    "exch_txn_charges"),
    ("Clearing Charge",                 "clearing_charge"),
    ("SEBI Turnover Fees",              "sebi_fees"),
    ("Investor Protection Fund",        "ipf"),
    ("SGST*",                           "sgst"),
    ("CGST*",                           "cgst"),
    ("IGST*",                           "igst"),
    ("Stamp Duty",                      "stamp_duty"),
    ("Security Transaction Tax",        "stt"),
    ("Net Amount Payable by Client",    "net_amount"),
    ("Net Amount Receivable by Client", "net_amount"),
]

SUMMARY_RE = re.compile(
    r"^(IN[EF][A-Z0-9]{9})\s+(\S+)\s+"
    r"([\d,]+)\s+([\d,.]+)\s+([\d,.]+)\s+([\d,.]+)\s+([\d,.]+)\s+"
    r"([\d,]+)\s+([\d,.]+)\s+([\d,.]+)\s+([\d,.]+)\s+([\d,.]+)\s+"
    r"(-?[\d,]+)\s+(-?[\d,.]+)$"
)

TRADE_RE_A = re.compile(
    r"^(\d{10,})\s+(\d{2}:\d{2}:\d{2})\s+(\d+)\s+(\d{2}:\d{2}:\d{2})\s+"
    r"(.+?)\s+(NSE|BSE)-(BUY|SELL)\s+(-?[\d,]+)\s+([\d,.]+)\s+(-?[\d,.]+)"
    r"(?:\s+(\S.*))?$"
)


def _parse_format_a(lines, full_text):
    summary, trades, charges, meta = [], [], {}, {}

    m = re.search(r"TRADE DATE\s+([A-Za-z]{3}\s+\d{1,2}\s+\d{4})", full_text)
    if m:
        meta["trade_date"] = m.group(1)
        try:
            meta["trade_date_iso"] = datetime.strptime(m.group(1), "%b %d %Y").strftime("%Y-%m-%d")
        except ValueError:
            pass
    m = re.search(r"Contract Note No\s+(\S+)", full_text)
    if m: meta["contract_note_no"] = m.group(1)
    m = re.search(r"Settlement No\s+(\S+)", full_text)
    if m: meta["settlement_no"] = m.group(1)
    m = re.search(r"Settlement Date\s+(\d{2}/\d{2}/\d{4})", full_text)
    if m: meta["settlement_date"] = m.group(1)
    m = re.search(r"Client Code\s*:\s*(\S+)", full_text)
    if m: meta["client_code"] = m.group(1)
    m = re.search(r"PAN No\.\s*:\s*([A-Z]{5}\d{4}[A-Z])", full_text)
    if m: meta["pan"] = m.group(1)

    for ln in lines:
        m = SUMMARY_RE.match(ln)
        if m:
            g = m.groups()
            summary.append({
                "isin": g[0], "symbol": g[1],
                "buy_qty": int(_num(g[2])), "buy_wap": _num(g[3]),
                "buy_brokerage_per_share": _num(g[4]),
                "buy_wap_after_brok": _num(g[5]), "buy_value": _num(g[6]),
                "sell_qty": int(_num(g[7])), "sell_wap": _num(g[8]),
                "sell_brokerage_per_share": _num(g[9]),
                "sell_wap_after_brok": _num(g[10]), "sell_value": _num(g[11]),
                "net_qty": int(_num(g[12])), "net_obligation": _num(g[13]),
            })

    annexure_started = False
    for ln in lines:
        if "Annexure/Transactions" in ln:
            annexure_started = True
        m = TRADE_RE_A.match(ln)
        if m and annexure_started:
            g = m.groups()
            trades.append({
                "order_no": g[0], "order_time": g[1],
                "trade_no": g[2], "trade_time": g[3],
                "symbol": g[4].strip(), "exchange": g[5], "buy_sell": g[6],
                "qty": int(_num(g[7])), "rate": _num(g[8]),
                "gross_value": _num(g[9]), "remarks": (g[10] or "").strip(),
            })

    for ln in lines:
        for label, key in CHARGE_LABELS_A:
            if ln.startswith(label.split("-(")[0]) and label.split("*")[0] in ln:
                nums = re.findall(r"-?[\d,]+\.\d{2}", ln)
                if nums:
                    val = _num(nums[-1])
                    if key == "net_amount":
                        charges["net_amount"] = val
                        charges["net_dr_cr"] = "Dr" if " Dr" in ln else ("Cr" if " Cr" in ln else "")
                    else:
                        charges.setdefault(key, val)
                break
    for i, ln in enumerate(lines):
        if ln.startswith("Exchange Transaction Charges") and "exch_txn_charges" not in charges:
            for j in (i+1, i+2):
                if j < len(lines):
                    nums = re.findall(r"-?[\d,]+\.\d{2}", lines[j])
                    if nums and not re.match(r"^[A-Za-z]", lines[j]):
                        charges["exch_txn_charges"] = _num(nums[-1]); break
        if ln.startswith("Investor Protection Fund") and "ipf" not in charges:
            for j in (i+1, i+2):
                if j < len(lines):
                    nums = re.findall(r"-?[\d,]+\.\d{2}", lines[j])
                    if nums and not re.match(r"^[A-Za-z]", lines[j]):
                        charges["ipf"] = _num(nums[-1]); break

    return summary, trades, charges, meta


# ================================================================
# FORMAT B  -  FY 2024-25  "CONTRACT NOTE"
# Uses pdfplumber TABLE extraction (text extraction truncates rows)
# ================================================================

# Security field: "EDELWEISS - INE532F01054" or "HAL - INE066F01020"
SEC_RE = re.compile(r"^(.+?)\s*-\s*(IN[EF][A-Z0-9]{9})$")
# Exchange-direction cell: "NSE - Buy" / "BSE - Sell"
EXCH_RE = re.compile(r"^(NSE|BSE)\s*-\s*(Buy|Sell)$", re.IGNORECASE)

CHARGE_MAP_B = {
    "Pay In/ Pay Out Obligation":                           "payin_payout",
    "Taxable value of supply -(Brokerage)":                 "brokerage",
    "Taxable value of supply -(Exchange Transaction Charges)": "exch_txn_charges",
    "Taxable value of supply -(Clearing Charge)":           "clearing_charge",
    "Taxable value of supply -(SEBI Turnover Fees)":        "sebi_fees",
    "Investor Protection Fund":                             "ipf",
    "Stamp Duty Rs.":                                       "stamp_duty",
    "Security Transaction Tax Rs.":                         "stt",
}


def _parse_format_b(pdf_path, lines, full_text):
    trades, charges, meta = [], {}, {}

    # --- header from text ---
    m = re.search(r"Trade Date\s+(\d{2}/\d{2}/\d{4})", full_text)
    if m:
        meta["trade_date"] = m.group(1)
        try:
            meta["trade_date_iso"] = datetime.strptime(m.group(1), "%d/%m/%Y").strftime("%Y-%m-%d")
        except ValueError:
            pass
    m = re.search(r"Contract Note No\.\s+(\S+)", full_text)
    if m: meta["contract_note_no"] = m.group(1)
    m = re.search(r"Settlement No\.\s+NSE\s+(\S+)", full_text)
    if m: meta["settlement_no"] = m.group(1)
    m = re.search(r"Settlement Date\s+(\d{2}/\d{2}/\d{4})", full_text)
    if m: meta["settlement_date"] = m.group(1)
    m = re.search(r"UCC / Trading Back office code\s+(\S+)", full_text)
    if m: meta["client_code"] = m.group(1)
    m = re.search(r"PAN of Client\s+([A-Z]{5}\d{4}[A-Z])", full_text)
    if m: meta["pan"] = m.group(1)

    # --- extract ALL tables from ALL pages ---
    all_rows = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            for tbl in (page.extract_tables() or []):
                all_rows.extend(tbl)

    # --- parse table rows ---
    agg = {}  # (symbol, isin, exchange, bs) -> {qty, value}

    for row in all_rows:
        if not row or not any(row):
            continue

        # Identify trade row: first cell is a long numeric order number
        c0 = _cell(row, 0)
        if re.match(r"^\d{10,}$", c0):
            # Determine column layout (page 1 has an extra None col vs pages 2+)
            # Identify the security column by scanning for "- INE" pattern
            sec_col = exch_col = qty_col = rate_col = val_col = None
            trade_no_col = order_time_col = trade_time_col = None

            for ci, cell in enumerate(row):
                cv = (cell or "").strip()
                if SEC_RE.match(cv):
                    sec_col = ci
                elif EXCH_RE.match(cv):
                    exch_col = ci
                elif re.match(r"^\d{2}:\d{2}:\d{2}$", cv) and order_time_col is None:
                    order_time_col = ci
                elif re.match(r"^\d{2}:\d{2}:\d{2}$", cv) and trade_time_col is None:
                    trade_time_col = ci

            if sec_col is None or exch_col is None:
                continue

            # qty is right after exch_col
            qty_col  = exch_col + 1
            rate_col = exch_col + 2
            val_col  = len(row) - 1  # last column = Net Total

            sec_val  = _cell(row, sec_col)
            exch_val = _cell(row, exch_col)
            qty_val  = _cell(row, qty_col)
            rate_val = _cell(row, rate_col)
            val_val  = _cell(row, val_col)

            sm = SEC_RE.match(sec_val)
            em = EXCH_RE.match(exch_val)
            if not sm or not em:
                continue

            symbol   = sm.group(1).strip()
            isin     = sm.group(2)
            exchange = em.group(1).upper()
            bs       = em.group(2).upper()
            qty      = int(_num(qty_val)) if qty_val else 0
            rate     = _num(rate_val)
            val      = abs(_num(val_val))

            if qty == 0:
                continue

            # trade number: look for 9-digit number between order_time and sec_col
            trade_no = ""
            for ci in range(1, sec_col):
                cv = _cell(row, ci)
                if re.match(r"^\d{8,}$", cv) and ci != 0:
                    trade_no = cv
                    break

            trades.append({
                "order_no": c0, "order_time": _cell(row, 1) if order_time_col else "",
                "trade_no": trade_no, "trade_time": "",
                "symbol": symbol, "isin": isin,
                "exchange": exchange, "buy_sell": bs,
                "qty": qty, "rate": rate, "gross_value": val,
                "remarks": "",
            })

            key = (symbol, isin, exchange, bs)
            if key not in agg:
                agg[key] = {"qty": 0, "value": 0.0}
            agg[key]["qty"]   += qty
            agg[key]["value"] += val

        else:
            # Charge rows
            label = c0
            for cmap_label, cmap_key in CHARGE_MAP_B.items():
                if label.startswith(cmap_label):
                    # value is in column 1, 2, or 4 depending on layout
                    for ci in range(1, len(row)):
                        cv = _cell(row, ci)
                        if cv and re.match(r"^-?[\d,.]+$", cv):
                            charges.setdefault(cmap_key, abs(_num(cv)))
                            break
                    break

            # GST row: "GST Amount(Rs.)" → SGST CGST IGST
            if label.startswith("GST Amount"):
                vals = [_num(_cell(row, ci)) for ci in range(1, min(5, len(row)))]
                vals = [v for v in vals if v > 0]
                if len(vals) >= 2:
                    charges.setdefault("sgst", vals[0])
                    charges.setdefault("cgst", vals[1])
                    if len(vals) >= 3:
                        charges.setdefault("igst", vals[2])

            # Net amount row
            if "Net amount payable" in label or "Net amount receivable" in label:
                m2 = re.search(r"Rs\.\s*([\d,]+\.[\d]+)\s*(Dr|Cr)", label, re.IGNORECASE)
                if m2:
                    charges["net_amount"] = _num(m2.group(1))
                    charges["net_dr_cr"]  = m2.group(2).capitalize()

    # build summary from agg
    scrip_data = {}
    for (sym, isin, exch, bs), v in agg.items():
        if (sym, isin) not in scrip_data:
            scrip_data[(sym, isin)] = {
                "buy_qty": 0, "buy_value": 0.0,
                "sell_qty": 0, "sell_value": 0.0,
            }
        if bs == "BUY":
            scrip_data[(sym, isin)]["buy_qty"]   += v["qty"]
            scrip_data[(sym, isin)]["buy_value"]  += v["value"]
        else:
            scrip_data[(sym, isin)]["sell_qty"]  += v["qty"]
            scrip_data[(sym, isin)]["sell_value"] += v["value"]

    summary = []
    for (sym, isin), d in sorted(scrip_data.items()):
        bq, bv = d["buy_qty"], round(d["buy_value"], 2)
        sq, sv = d["sell_qty"], round(d["sell_value"], 2)
        summary.append({
            "isin": isin, "symbol": sym,
            "buy_qty": bq, "buy_wap": round(bv/bq, 4) if bq else 0.0,
            "buy_brokerage_per_share": 0.0,
            "buy_wap_after_brok": round(bv/bq, 4) if bq else 0.0,
            "buy_value": bv,
            "sell_qty": sq, "sell_wap": round(sv/sq, 4) if sq else 0.0,
            "sell_brokerage_per_share": 0.0,
            "sell_wap_after_brok": round(sv/sq, 4) if sq else 0.0,
            "sell_value": sv,
            "net_qty": bq - sq,
            "net_obligation": round(bv - sv, 2),
        })

    return summary, trades, charges, meta


# ================================================================
# DISPATCHER
# ================================================================

def parse_contract_note(pdf_path, source_name=None):
    source_name = source_name or str(pdf_path)
    full_text_pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            full_text_pages.append(page.extract_text() or "")
    full_text = "\n".join(full_text_pages)
    lines = [ln.strip() for ln in full_text.split("\n")]

    is_format_b = (
        "CONTRACT NOTE CUM TAX INVOICE" not in full_text and
        "CONTRACT NOTE" in full_text and
        "Trade Date" in full_text
    )

    result = {
        "source_file": source_name,
        "format": "B-2024-25" if is_format_b else "A-2025-26",
        "trade_date": None, "trade_date_iso": None,
        "contract_note_no": None, "settlement_no": None,
        "settlement_date": None, "client_code": None, "pan": None,
        "summary": [], "trades": [], "charges": {}, "warnings": [],
    }

    if is_format_b:
        summary, trades, charges, meta = _parse_format_b(pdf_path, lines, full_text)
    else:
        summary, trades, charges, meta = _parse_format_a(lines, full_text)

    result.update(meta)
    result["summary"]  = summary
    result["trades"]   = trades
    result["charges"]  = charges

    if not result["summary"]:
        result["warnings"].append("No scrip summary rows extracted - verify PDF layout.")
    if not result["trades"]:
        result["warnings"].append("No trade rows extracted - verify PDF layout.")

    if not is_format_b:
        ann = defaultdict(lambda: {"buy": 0, "sell": 0})
        for t in result["trades"]:
            if t["buy_sell"] == "BUY":
                ann[t["symbol"]]["buy"] += t["qty"]
            else:
                ann[t["symbol"]]["sell"] += abs(t["qty"])
        for s in result["summary"]:
            a = ann.get(s["symbol"])
            if a and (a["buy"] != s["buy_qty"] or a["sell"] != s["sell_qty"]):
                result["warnings"].append(
                    f"{s['symbol']}: summary qty mismatch "
                    f"(B{s['buy_qty']}/S{s['sell_qty']} vs annexure B{a['buy']}/S{a['sell']})"
                )

    return result


def parse_multiple(pdf_paths):
    results = []
    for p in pdf_paths:
        try:
            results.append(parse_contract_note(p))
        except Exception as e:
            results.append({
                "source_file": str(p), "format": "unknown", "error": str(e),
                "summary": [], "trades": [], "charges": {}, "warnings": [f"Parse failed: {e}"],
                "trade_date": None, "trade_date_iso": None, "contract_note_no": None,
                "settlement_no": None, "settlement_date": None,
                "client_code": None, "pan": None,
            })
    results.sort(key=lambda r: r.get("trade_date_iso") or "9999")
    return results
