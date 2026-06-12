"""
Contract Note Extractor — Tally Prime XML Generator  (v1.8)
============================================================
Generates a TallyPrime-compatible import XML containing:

PART A — MASTERS:
  1. Unit          : NOS
  2. Stock Group   : "Equity Shares"
  3. Stock Items   : one per scrip (ISIN stored as alias via NAME.LIST)
  4. Ledger Group  : "Equity Investments" under "Investments"
  5. Ledgers       : one per scrip, e.g. "JSWINFRA - Equity Investment"
                     with AFFECTSSTOCK = Yes  (mandatory: allows the
                     Journal voucher to carry inventory allocations)
     (SHARE TRADING CHARGES and India Infoline Limited assumed to exist)

PART B — VOUCHERS (Journal, one per contract note):
  Dr  <Scrip> - Equity Investment    [buy value + inventory allocation]
  Cr  <Scrip> - Equity Investment    [sell value + inventory allocation]
  Dr  SHARE TRADING CHARGES          [total charges]
  Cr/Dr  India Infoline Limited      [exact balancing entry]

v1.8 FIXES (vs v1.7)
--------------------
F1  INVENTORYENTRIES.LIST  ->  INVENTORYALLOCATIONS.LIST with the
    correct child structure (RATE, AMOUNT, ACTUALQTY, BILLEDQTY,
    BATCHALLOCATIONS.LIST -> GODOWNNAME/BATCHNAME).  The invalid
    RATEDETAILS.LIST / GSTRATE / DISCOUNT block is removed.
    [Cause of vouchers importing as exceptions WITHOUT amounts.]
F2  Scrip ledgers now carry <AFFECTSSTOCK>Yes</AFFECTSSTOCK> so the
    Journal voucher's inventory allocations are accepted.
F3  Ledger names use plain ASCII hyphen "-" (was em-dash) and the
    file is written WITH an explicit UTF-8 XML declaration —
    eliminates encoding-related name mismatches.
F4  Broker balancing entry is computed from the ROUNDED per-entry
    amounts actually written, guaranteeing every voucher sums to
    exactly zero (no paise residue).
F5  Stock-item alias (ISIN) registered via LANGUAGENAME.LIST /
    NAME.LIST (the bare <ALIAS> tag is ignored on import).
F6  TALLYMESSAGE elements carry xmlns:UDF="TallyUDF".

Import path in TallyPrime:
  Gateway of Tally -> Import -> Data (Masters/Transactions) -> XML file
"""

from decimal import Decimal, ROUND_HALF_UP
import xml.etree.ElementTree as ET
from xml.dom import minidom

# ---------------------------------------------------------------- constants
BROKER_LEDGER   = "India Infoline Limited"          # existing in Tally
CHARGES_LEDGER  = "SHARE TRADING CHARGES"           # existing in Tally
INVEST_GROUP    = "Equity Investments"              # auto-created
STOCK_GROUP     = "Equity Shares"                   # auto-created
PARENT_GROUP    = "Investments"                     # standard Tally group
GODOWN_NAME     = "Main Location"                   # TallyPrime default godown
BATCH_NAME      = "Primary Batch"                   # TallyPrime default batch

EXPENSE_KEYS = ["brokerage", "exch_txn_charges", "clearing_charge",
                "sebi_fees", "ipf", "sgst", "cgst", "igst",
                "stamp_duty", "stt"]

TWOPLACES = Decimal("0.01")


# ---------------------------------------------------------------- helpers
def _ledger_name(symbol):
    # F3: plain ASCII hyphen — never an em-dash
    return f"{symbol} - Equity Investment"


def _tally_date(iso_date):
    """Convert YYYY-MM-DD to YYYYMMDD for Tally."""
    if not iso_date:
        return "20260101"
    return iso_date.replace("-", "")


def _d(value):
    """Decimal rounded to 2 places, half-up (banker-safe for currency)."""
    return Decimal(str(value)).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def _amt(dec):
    """Render a Decimal as Tally amount text, e.g. '108473.08'."""
    return f"{dec:.2f}"


def _sub(parent, tag, text=None):
    el = ET.SubElement(parent, tag)
    if text is not None and text != "":
        el.text = str(text)
    return el


def _msg():
    """New TALLYMESSAGE element with the UDF namespace Tally expects."""
    m = ET.Element("TALLYMESSAGE")
    m.set("xmlns:UDF", "TallyUDF")
    return m


def _pretty(root):
    raw = ET.tostring(root, encoding="unicode")
    return minidom.parseString(raw).toprettyxml(indent=" ")


# ---------------------------------------------------------------- masters
def _build_masters(results):
    """
    MASTERS segment: unit, stock group, stock items (ISIN alias),
    ledger group, and one investment ledger per scrip with
    AFFECTSSTOCK = Yes (F2).
    """
    scrips = {}
    for res in results:
        for s in res["summary"]:
            scrips[s["symbol"]] = s.get("isin", "")

    messages = []

    # 1. Unit of Measure — NOS
    m = _msg()
    unit = _sub(m, "UNIT")
    unit.set("NAME", "NOS")
    unit.set("ACTION", "Create")
    _sub(unit, "NAME", "NOS")
    _sub(unit, "ISSIMPLEUNIT", "Yes")
    _sub(unit, "DECIMALPLACES", "0")
    messages.append(m)

    # 2. Stock Group: Equity Shares (under Primary)
    m = _msg()
    sg = _sub(m, "STOCKGROUP")
    sg.set("NAME", STOCK_GROUP)
    sg.set("ACTION", "Create")
    _sub(sg, "NAME", STOCK_GROUP)
    _sub(sg, "PARENT", "")          # Primary
    _sub(sg, "ISADDABLE", "Yes")
    messages.append(m)

    # 3. Stock Items — one per scrip, ISIN as alias (F5)
    for symbol, isin in sorted(scrips.items()):
        m = _msg()
        si = _sub(m, "STOCKITEM")
        si.set("NAME", symbol)
        si.set("ACTION", "Create")
        lang = _sub(si, "LANGUAGENAME.LIST")
        nl   = _sub(lang, "NAME.LIST")
        nl.set("TYPE", "String")
        _sub(nl, "NAME", symbol)
        if isin:
            _sub(nl, "NAME", isin)              # alias = ISIN
        _sub(lang, "LANGUAGEID", "1033")
        _sub(si, "PARENT", STOCK_GROUP)
        _sub(si, "BASEUNITS", "NOS")
        _sub(si, "ISBATCHWISEON", "No")
        messages.append(m)

    # 4. Ledger Group: Equity Investments (under Investments)
    m = _msg()
    lg = _sub(m, "GROUP")
    lg.set("NAME", INVEST_GROUP)
    lg.set("ACTION", "Create")
    _sub(lg, "NAME", INVEST_GROUP)
    _sub(lg, "PARENT", PARENT_GROUP)
    _sub(lg, "ISADDABLE", "Yes")
    messages.append(m)

    # 5. Investment Ledgers — one per scrip, stock-affecting (F2)
    for symbol in sorted(scrips.keys()):
        m = _msg()
        led = _sub(m, "LEDGER")
        led.set("NAME", _ledger_name(symbol))
        led.set("ACTION", "Create")
        _sub(led, "NAME", _ledger_name(symbol))
        _sub(led, "PARENT", INVEST_GROUP)
        _sub(led, "AFFECTSSTOCK", "Yes")        # F2 — mandatory
        _sub(led, "ISBILLWISEON", "No")
        _sub(led, "ISCOSTCENTRESON", "No")
        _sub(led, "OPENINGBALANCE", "0")
        messages.append(m)

    return messages


# ---------------------------------------------------------------- vouchers
def _inventory_allocation(parent, symbol, qty, rate, amount_dec, is_buy):
    """
    F1 — correct inventory allocation structure under a ledger entry.

    BUY  (Dr ledger): ISDEEMEDPOSITIVE Yes, AMOUNT negative, qty positive
    SELL (Cr ledger): ISDEEMEDPOSITIVE No,  AMOUNT positive, qty negative
    """
    ia = _sub(parent, "INVENTORYALLOCATIONS.LIST")
    _sub(ia, "STOCKITEMNAME", symbol)
    _sub(ia, "ISDEEMEDPOSITIVE", "Yes" if is_buy else "No")
    _sub(ia, "RATE", f"{rate:.4f}/NOS")
    _sub(ia, "AMOUNT", f"-{_amt(amount_dec)}" if is_buy else _amt(amount_dec))
    qty_txt = f"{qty} NOS" if is_buy else f"-{qty} NOS"
    _sub(ia, "ACTUALQTY", qty_txt)
    _sub(ia, "BILLEDQTY", qty_txt)

    ba = _sub(ia, "BATCHALLOCATIONS.LIST")
    _sub(ba, "GODOWNNAME", GODOWN_NAME)
    _sub(ba, "BATCHNAME", BATCH_NAME)
    _sub(ba, "AMOUNT", f"-{_amt(amount_dec)}" if is_buy else _amt(amount_dec))
    _sub(ba, "ACTUALQTY", qty_txt)
    _sub(ba, "BILLEDQTY", qty_txt)
    return ia


def _ledger_entry(vch, ledger, amount_dec, is_debit):
    """
    Plain accounting entry.  Tally sign convention:
      Dr -> ISDEEMEDPOSITIVE Yes, AMOUNT negative
      Cr -> ISDEEMEDPOSITIVE No,  AMOUNT positive
    """
    le = _sub(vch, "ALLLEDGERENTRIES.LIST")
    _sub(le, "LEDGERNAME", ledger)
    _sub(le, "ISDEEMEDPOSITIVE", "Yes" if is_debit else "No")
    _sub(le, "AMOUNT", f"-{_amt(amount_dec)}" if is_debit else _amt(amount_dec))
    return le


def _build_vouchers(results):
    """One Journal voucher per contract note, guaranteed zero-sum (F4)."""
    messages = []

    for res in results:
        if not res["summary"]:
            continue

        trade_date = _tally_date(res.get("trade_date_iso"))
        cn_no      = res.get("contract_note_no", "")
        settlement = res.get("settlement_date", "")
        ch         = res["charges"]
        total_charges = _d(sum(ch.get(k, 0.0) for k in EXPENSE_KEYS))

        narration = (
            f"Contract Note No: {cn_no} | "
            f"Settlement Date: {settlement} | Scrips: "
            + ", ".join(f"{s['symbol']} B:{s['buy_qty']} S:{s['sell_qty']}"
                        for s in res["summary"])
        )

        m = _msg()
        vch = _sub(m, "VOUCHER")
        vch.set("VCHTYPE", "Journal")
        vch.set("ACTION", "Create")

        _sub(vch, "DATE", trade_date)
        _sub(vch, "EFFECTIVEDATE", trade_date)
        _sub(vch, "VOUCHERTYPENAME", "Journal")
        _sub(vch, "VOUCHERNUMBER", cn_no)
        _sub(vch, "NARRATION", narration)
        _sub(vch, "ISOPTIONAL", "No")
        _sub(vch, "ISINVOICE", "No")

        # F4 — running signed total of amounts actually written.
        # Tally convention: Dr negative, Cr positive.  Must end at zero.
        running = Decimal("0.00")

        for s in res["summary"]:
            symbol = s["symbol"]

            if s["buy_qty"] > 0:
                buy_val = _d(s["buy_value"])
                le = _ledger_entry(vch, _ledger_name(symbol),
                                   buy_val, is_debit=True)
                _inventory_allocation(le, symbol, s["buy_qty"],
                                      s["buy_wap"], buy_val, is_buy=True)
                running -= buy_val

            if s["sell_qty"] > 0:
                sell_val = _d(s["sell_value"])
                le = _ledger_entry(vch, _ledger_name(symbol),
                                   sell_val, is_debit=False)
                _inventory_allocation(le, symbol, s["sell_qty"],
                                      s["sell_wap"], sell_val, is_buy=False)
                running += sell_val

        if total_charges > 0:
            _ledger_entry(vch, CHARGES_LEDGER, total_charges, is_debit=True)
            running -= total_charges

        # Broker entry = exact negation of the running total (F4).
        balance = -running
        if balance == 0:
            # Degenerate but theoretically possible; broker entry omitted.
            pass
        elif balance > 0:
            # Cr broker — net payable (typical Dr contract note)
            _ledger_entry(vch, BROKER_LEDGER, balance, is_debit=False)
        else:
            # Dr broker — net receivable (typical Cr contract note)
            _ledger_entry(vch, BROKER_LEDGER, -balance, is_debit=True)

        messages.append(m)

    return messages


# ---------------------------------------------------------------- main
def build_tally_xml(results, out_path):
    """Build the complete TallyPrime import XML; returns out_path."""
    envelope = ET.Element("ENVELOPE")

    header = _sub(envelope, "HEADER")
    _sub(header, "TALLYREQUEST", "Import Data")

    body = _sub(envelope, "BODY")

    # --- Masters block ---
    imp = _sub(body, "IMPORTDATA")
    rdesc = _sub(imp, "REQUESTDESC")
    _sub(rdesc, "REPORTNAME", "All Masters")
    rdata = _sub(imp, "REQUESTDATA")
    for m in _build_masters(results):
        rdata.append(m)

    # --- Vouchers block ---
    imp2 = _sub(body, "IMPORTDATA")
    rdesc2 = _sub(imp2, "REQUESTDESC")
    _sub(rdesc2, "REPORTNAME", "Vouchers")
    rdata2 = _sub(imp2, "REQUESTDATA")
    for m in _build_vouchers(results):
        rdata2.append(m)

    # --- write WITH explicit UTF-8 declaration (F3) ---
    pretty = _pretty(envelope)
    lines = pretty.split("\n")
    if lines and lines[0].startswith("<?xml"):
        lines = lines[1:]
    xml_content = '<?xml version="1.0" encoding="UTF-8"?>\n' + "\n".join(lines)

    out_path = str(out_path)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml_content)

    return out_path
