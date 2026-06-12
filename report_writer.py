"""
KPD Contract Note Extractor - Excel Report Writer
==================================================
Generates a 4-sheet workbook:
  1. Scrip Summary   - per contract note, per ISIN buy/sell summary
  2. Trade Details   - scrip-wise consolidated totals per note
  3. Charges & Levies- obligation details per contract note
  4. Position Ledger - FIFO running position per scrip across all notes

KPD design language: Navy #1A365D headers, Steel Blue #2D5A87 accents.
"""

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

NAVY = "1A365D"
STEEL = "2D5A87"
LIGHT = "EBF1F8"
GREEN = "E8F5E9"
RED = "FDECEA"

HDR_FONT = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
HDR_FILL = PatternFill("solid", fgColor=NAVY)
SUB_FILL = PatternFill("solid", fgColor=STEEL)
ALT_FILL = PatternFill("solid", fgColor=LIGHT)
BUY_FILL = PatternFill("solid", fgColor=GREEN)
SELL_FILL = PatternFill("solid", fgColor=RED)
THIN = Border(*[Side(style="thin", color="B0BEC5")] * 4)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
RIGHT = Alignment(horizontal="right")

NUM_FMT = "#,##0.00"
QTY_FMT = "#,##0"


def _style_header(ws, row, ncols):
    for c in range(1, ncols + 1):
        cell = ws.cell(row=row, column=c)
        cell.font = HDR_FONT
        cell.fill = HDR_FILL
        cell.alignment = CENTER
        cell.border = THIN
    # Use coordinate string — ws.cell() creates the cell and inflates max_row
    from openpyxl.utils import get_column_letter
    ws.freeze_panes = f"A{row + 1}"


def _autosize(ws, widths):
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def build_workbook(results, out_path):
    wb = Workbook()

    # ---------------------------------------------------- Sheet 1: Scrip Summary
    ws = wb.active
    ws.title = "Scrip Summary"
    headers = ["Trade Date", "Contract Note No", "Settlement No", "Settlement Date",
               "ISIN", "Symbol",
               "Buy Qty", "Buy WAP", "Buy Value (after brok.)",
               "Sell Qty", "Sell WAP", "Sell Value (after brok.)",
               "Net Qty", "Net Obligation"]
    ws.append(headers)
    _style_header(ws, 1, len(headers))
    r = 2
    for res in results:
        for s in res["summary"]:
            ws.append([res["trade_date_iso"], res["contract_note_no"], res["settlement_no"],
                       res["settlement_date"], s["isin"], s["symbol"],
                       s["buy_qty"], s["buy_wap"], s["buy_value"],
                       s["sell_qty"], s["sell_wap"], s["sell_value"],
                       s["net_qty"], s["net_obligation"]])
            for c in range(1, len(headers) + 1):
                cell = ws.cell(row=r, column=c)
                cell.border = THIN
                if c >= 7:
                    cell.number_format = QTY_FMT if c in (7, 10, 13) else NUM_FMT
                    cell.alignment = RIGHT
            if r % 2 == 0:
                for c in range(1, len(headers) + 1):
                    ws.cell(row=r, column=c).fill = ALT_FILL
            r += 1
    # Totals row
    ws.append(["", "", "", "", "", "TOTAL",
               f"=SUM(G2:G{r-1})", "", f"=SUM(I2:I{r-1})",
               f"=SUM(J2:J{r-1})", "", f"=SUM(L2:L{r-1})", "", f"=SUM(N2:N{r-1})"])
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=r, column=c)
        cell.font = Font(bold=True)
        cell.fill = SUB_FILL
        cell.font = Font(bold=True, color="FFFFFF")
        cell.border = THIN
        if c >= 7:
            cell.number_format = QTY_FMT if c in (7, 10, 13) else NUM_FMT
            cell.alignment = RIGHT
    _autosize(ws, [12, 24, 22, 14, 14, 14, 10, 11, 16, 10, 11, 16, 10, 16])

    # ---------------------------------------------------- Sheet 2: Trade Details
    # Scrip-wise consolidated view: one row per contract note / scrip / exchange /
    # buy-sell direction (individual trades aggregated; trade count retained).
    ws = wb.create_sheet("Trade Details")
    headers = ["Trade Date", "Contract Note No", "Exchange", "Symbol", "Buy/Sell",
               "No. of Trades", "Qty", "Avg Rate (WAP)", "Gross Value",
               "Total Expenses", "Net Amount", "Dr/Cr"]
    ws.append(headers)
    _style_header(ws, 1, len(headers))

    EXPENSE_KEYS = ["brokerage", "exch_txn_charges", "clearing_charge", "sebi_fees",
                    "ipf", "sgst", "cgst", "igst", "stamp_duty", "stt"]
    r = 2
    grand_gross = grand_exp = 0.0
    for res in results:
        if not res["trades"]:
            continue
        # aggregate: (symbol, buy_sell) -> count, qty, value (merged across exchanges)
        agg = {}
        for t in res["trades"]:
            key = (t["symbol"], t["buy_sell"])
            if key not in agg:
                agg[key] = {"n": 0, "qty": 0, "value": 0.0, "exch": set()}
            agg[key]["n"] += 1
            agg[key]["qty"] += t["qty"]
            agg[key]["value"] += t["gross_value"]
            agg[key]["exch"].add(t["exchange"])
        gross_total = 0.0
        first_row_of_note = r  # track for later
        for key in sorted(agg):  # sorted by symbol, then direction
            sym, bs = key
            a = agg[key]
            exch_label = "+".join(sorted(a["exch"]))
            wap = abs(a["value"] / a["qty"]) if a["qty"] else 0.0
            ws.append([res["trade_date_iso"], res["contract_note_no"], exch_label, sym, bs,
                       a["n"], a["qty"], round(wap, 4), round(a["value"], 2),
                       None, None, ""])
            gross_total += a["value"]
            for c in range(1, len(headers) + 1):
                cell = ws.cell(row=r, column=c)
                cell.border = THIN
                cell.font = Font(name="Calibri", size=11)
                if c in (6, 7, 8, 9):
                    cell.number_format = QTY_FMT if c in (6, 7) else NUM_FMT
                    cell.alignment = RIGHT
            # Buy/Sell colour only on Buy/Sell column (col 5)
            ws.cell(row=r, column=5).fill = BUY_FILL if bs == "BUY" else SELL_FILL
            ws.cell(row=r, column=5).font = Font(bold=True,
                color="2E7D32" if bs == "BUY" else "C62828")
            # Alternating row background — plain light/white only
            if (r - first_row_of_note) % 2 == 1:
                for c in range(1, len(headers) + 1):
                    if c != 5:  # don't overwrite Buy/Sell cell
                        ws.cell(row=r, column=c).fill = ALT_FILL
            r += 1
        # ----- per-contract-note subtotal row — NAVY background -----
        ch = res["charges"]
        expenses = sum(ch.get(k, 0.0) for k in EXPENSE_KEYS)
        ws.append([res["trade_date_iso"], res["contract_note_no"], "", "CONTRACT NOTE TOTAL",
                   "", None, None, None,
                   round(gross_total, 2), round(expenses, 2),
                   ch.get("net_amount", 0.0), ch.get("net_dr_cr", "")])
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=r, column=c)
            cell.fill = HDR_FILL                          # Navy — stands out clearly
            cell.font = Font(bold=True, color="FFFFFF")
            cell.border = THIN
            if c in (9, 10, 11):
                cell.number_format = NUM_FMT
                cell.alignment = RIGHT
        grand_gross += gross_total
        grand_exp += expenses
        r += 1
    # ----- grand total row — Steel Blue -----
    ws.append(["", "", "", "GRAND TOTAL", "", None, None, None,
               round(grand_gross, 2), round(grand_exp, 2), None, ""])
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=r, column=c)
        cell.fill = SUB_FILL                              # Steel blue — distinct from navy
        cell.font = Font(bold=True, color="FFFFFF")
        cell.border = THIN
        if c in (9, 10):
            cell.number_format = NUM_FMT
            cell.alignment = RIGHT
    _autosize(ws, [12, 24, 10, 22, 9, 12, 10, 14, 14, 14, 13, 7])

    # ---------------------------------------------------- Sheet 3: Charges & Levies
    ws = wb.create_sheet("Charges & Levies")
    headers = ["Trade Date", "Contract Note No", "Payin/Payout Obligation",
               "Brokerage", "Exch. Txn Charges", "Clearing Charge", "SEBI Fees", "IPF",
               "SGST 9%", "CGST 9%", "IGST 18%", "Stamp Duty", "STT",
               "Total Charges (Subtotal)", "Net Amount", "Dr/Cr"]
    ws.append(headers)
    _style_header(ws, 1, len(headers))
    r = 2
    charge_keys = ["brokerage", "exch_txn_charges", "clearing_charge",
                   "sebi_fees", "ipf", "sgst", "cgst", "igst", "stamp_duty", "stt"]
    for res in results:
        ch = res["charges"]
        ws.append([res["trade_date_iso"], res["contract_note_no"], ch.get("payin_payout", 0.0)] +
                  [ch.get(k, 0.0) for k in charge_keys] +
                  [f"=SUM(D{r}:M{r})", ch.get("net_amount", 0.0), ch.get("net_dr_cr", "")])
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=r, column=c)
            cell.border = THIN
            if 3 <= c <= 15:
                cell.number_format = NUM_FMT
                cell.alignment = RIGHT
        ws.cell(row=r, column=14).font = Font(bold=True, color=NAVY)
        if r % 2 == 0:
            for c in range(1, len(headers) + 1):
                ws.cell(row=r, column=c).fill = ALT_FILL
        r += 1
    # Totals (sum charge columns; net amount signed Dr(+)/Cr(-) totals omitted intentionally)
    ws.append(["TOTAL", ""] + [f"=SUM({get_column_letter(c)}2:{get_column_letter(c)}{r-1})"
                               for c in range(3, 15)] + ["", ""])
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=r, column=c)
        cell.fill = SUB_FILL
        cell.font = Font(bold=True, color="FFFFFF")
        cell.border = THIN
        if 3 <= c <= 14:
            cell.number_format = NUM_FMT
            cell.alignment = RIGHT
    _autosize(ws, [12, 24, 20, 11, 15, 13, 10, 8, 10, 10, 10, 11, 11, 16, 13, 7])

    # ---------------------------------------------------- Sheet 4: Position Ledger
    ws = wb.create_sheet("Position Ledger")
    headers = ["Symbol", "ISIN", "Total Buy Qty", "Total Buy Value", "Avg Buy Cost",
               "Total Sell Qty", "Total Sell Value", "Avg Sell Price",
               "Net Qty Held (per these notes)", "Net Cash Flow"]
    ws.append(headers)
    _style_header(ws, 1, len(headers))
    agg = {}
    for res in results:
        for s in res["summary"]:
            a = agg.setdefault(s["symbol"], {"isin": s["isin"], "bq": 0, "bv": 0.0, "sq": 0, "sv": 0.0})
            a["bq"] += s["buy_qty"]; a["bv"] += s["buy_value"]
            a["sq"] += s["sell_qty"]; a["sv"] += s["sell_value"]
    r = 2
    for sym in sorted(agg):
        a = agg[sym]
        ws.append([sym, a["isin"], a["bq"], a["bv"],
                   a["bv"] / a["bq"] if a["bq"] else 0,
                   a["sq"], a["sv"],
                   a["sv"] / a["sq"] if a["sq"] else 0,
                   a["bq"] - a["sq"], a["sv"] - a["bv"]])
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=r, column=c)
            cell.border = THIN
            if c >= 3:
                cell.number_format = QTY_FMT if c in (3, 6, 9) else NUM_FMT
                cell.alignment = RIGHT
        if r % 2 == 0:
            for c in range(1, len(headers) + 1):
                ws.cell(row=r, column=c).fill = ALT_FILL
        r += 1
    _autosize(ws, [14, 14, 13, 16, 13, 13, 16, 13, 16, 16])

    # ---------------------------------------------------- Sheet ordering
    # Trade Details first, followed by Scrip Summary, Charges & Levies, Position Ledger
    wb.move_sheet("Trade Details", offset=-wb.sheetnames.index("Trade Details"))
    wb.active = 0

    # ---------------------------------------------------- Sheet 5: Tally Import Guide
    ws = wb.create_sheet("Tally Import Guide")
    guide = [
        ("CONTRACT NOTE EXTRACTOR — TALLY PRIME IMPORT GUIDE", ""),
        ("", ""),
        ("WHAT THE XML FILE CONTAINS", ""),
        ("Part A — Masters (auto-created on import)", ""),
        ("  Stock Group", "Equity Shares"),
        ("  Stock Item per scrip", "Symbol as name, ISIN as alias, unit NOS"),
        ("  Ledger Group", "Equity Investments (under Investments)"),
        ("  Investment Ledger per scrip", "e.g. JSWINFRA — Equity Investment"),
        ("", ""),
        ("Part B — Journal Vouchers (one per contract note)", ""),
        ("  BUY entry", "Dr  <Scrip> — Equity Investment  [with qty & rate]"),
        ("  SELL entry", "Cr  <Scrip> — Equity Investment  [with qty & rate]"),
        ("  Charges entry", "Dr  SHARE TRADING CHARGES"),
        ("  Broker entry", "Cr  India Infoline Limited  (Dr note)"),
        ("               ", "Dr  India Infoline Limited  (Cr note)"),
        ("", ""),
        ("LEDGERS ASSUMED TO EXIST IN TALLY (not created by XML)", ""),
        ("  Broker Ledger", "India Infoline Limited  (Sundry Creditors)"),
        ("  Charges Ledger", "SHARE TRADING CHARGES  (Capital Account)"),
        ("", ""),
        ("HOW TO IMPORT INTO TALLY PRIME GOLD", ""),
        ("  Step 1", "Open Tally Prime → Select your Company"),
        ("  Step 2", "Gateway of Tally → Import → Data"),
        ("  Step 3", "Select the XML file generated by this tool"),
        ("  Step 4", "Tally will show import summary — verify counts"),
        ("  Step 5", "Press Enter to confirm import"),
        ("", ""),
        ("VERIFICATION AFTER IMPORT", ""),
        ("  Check 1", "Gateway → Display → Account Books → Journal Register"),
        ("           ", "Verify each contract note appears as one journal voucher"),
        ("  Check 2", "Gateway → Display → Inventory Books → Stock Item"),
        ("           ", "Verify scrip-wise quantity and value"),
        ("  Check 3", "India Infoline Limited ledger balance should match"),
        ("           ", "total net payable / receivable across all notes"),
        ("", ""),
        ("IMPORTANT NOTES", ""),
        ("  1", "If a ledger or stock item already exists in Tally,"),
        ("   ", "Tally skips creation — no duplicate or error"),
        ("  2", "If ledger name in Tally differs even by one space,"),
        ("   ", "Tally creates a new ledger — verify after import"),
        ("  3", "Voucher number = Contract Note number for easy tracing"),
        ("  4", "Run import on a test company first before live company"),
    ]
    ws.column_dimensions["A"].width = 42
    ws.column_dimensions["B"].width = 55
    for i, (col_a, col_b) in enumerate(guide, start=1):
        ws.cell(row=i, column=1).value = col_a
        ws.cell(row=i, column=2).value = col_b
        if i == 1:
            ws.cell(row=i, column=1).font = Font(bold=True, color=NAVY, size=13)
        elif col_a.startswith("WHAT") or col_a.startswith("LEDGER") or \
             col_a.startswith("HOW") or col_a.startswith("VERIF") or \
             col_a.startswith("IMPORT") or col_a.startswith("Part") or \
             col_a.startswith("CONTRACT"):
            ws.cell(row=i, column=1).font = Font(bold=True, color=NAVY)
            ws.cell(row=i, column=1).fill = ALT_FILL

    # ---------------------------------------------------- Sheet ordering
    wb.move_sheet("Trade Details", offset=-wb.sheetnames.index("Trade Details"))
    wb.active = 0

    wb.save(out_path)
    return out_path
