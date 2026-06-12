"""
Contract Note Extractor v1.8
=============================
Web-based tool for extracting equity buy/sell transactions
from broker Contract Note cum Tax Invoice PDFs (IIFL format).

Features:
  - PDF password decryption (pikepdf) with save-to-folder
  - Multi-file batch processing
  - FY 2024-25 and FY 2025-26 IIFL formats (auto-detected)
  - Excel workbook output (5 sheets)
  - Tally Prime Gold XML import file

Run:   python app.py
Opens: http://127.0.0.1:5050
"""

import os
import sys
import uuid
import threading
import webbrowser
from pathlib import Path

from flask import Flask, request, render_template, jsonify, send_file

from extractor import parse_multiple
from report_writer import build_workbook
from tally_xml import build_tally_xml

# ---------------------------------------------------------------- path resolution
if getattr(sys, 'frozen', False):
    BUNDLE_DIR = Path(sys._MEIPASS)
    APP_DIR    = Path(sys.executable).parent
else:
    BUNDLE_DIR = Path(__file__).parent
    APP_DIR    = Path(__file__).parent

UPLOAD_DIR    = APP_DIR / "uploads"
OUTPUT_DIR    = APP_DIR / "output"
DECRYPTED_DIR = APP_DIR / "decrypted"
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
DECRYPTED_DIR.mkdir(exist_ok=True)

app = Flask(__name__, template_folder=str(BUNDLE_DIR / "templates"))
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024   # 200 MB


# ---------------------------------------------------------------- UI
@app.route("/")
def index():
    return render_template("index.html")


# ---------------------------------------------------------------- decrypt
@app.post("/api/decrypt")
def decrypt():
    """
    Decrypt password-protected PDFs.
    Saves decrypted files to:
      - save_dir if provided and absolute path exists/can be created
      - otherwise APP_DIR/decrypted/
    Files are prefixed with 'decrypted_' automatically.
    """
    try:
        import pikepdf
    except ImportError:
        return jsonify({"error": "pikepdf not installed. Run: pip install pikepdf"}), 500

    files    = request.files.getlist("pdfs")
    password = request.form.get("password", "").strip()
    save_dir = request.form.get("save_dir", "").strip()

    files = [f for f in files if f and f.filename.lower().endswith(".pdf")]
    if not files:
        return jsonify({"error": "No PDF files received."}), 400
    if not password:
        return jsonify({"error": "Password is required."}), 400

    # Determine output folder
    if save_dir:
        out_dir = Path(save_dir)
    else:
        out_dir = DECRYPTED_DIR
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        out_dir = DECRYPTED_DIR
        out_dir.mkdir(exist_ok=True)

    results = []
    for f in files:
        safe_name = os.path.basename(f.filename)
        out_name  = ("decrypted_" + safe_name) if not safe_name.lower().startswith("decrypted_") else safe_name
        out_path  = out_dir / out_name

        # Save upload to temp
        tmp_path = UPLOAD_DIR / f"__tmp_{uuid.uuid4().hex}_{safe_name}"
        f.save(tmp_path)

        status = None
        try:
            with pikepdf.open(str(tmp_path), password=password) as pdf:
                pdf.save(str(out_path))
                status = "decrypted" if pdf.is_encrypted else "already_unlocked"
        except pikepdf.PasswordError:
            status   = "wrong_password"
            out_path = None
        except Exception as e:
            status   = f"error: {e}"
            out_path = None
        finally:
            tmp_path.unlink(missing_ok=True)

        results.append({
            "file":     safe_name,
            "status":   status,
            "saved_as": str(out_path) if out_path else None,
        })

    success = sum(1 for r in results if r["status"] in ("decrypted", "already_unlocked"))
    return jsonify({
        "total":    len(results),
        "success":  success,
        "failed":   len(results) - success,
        "save_dir": str(out_dir),
        "results":  results,
    })


# ---------------------------------------------------------------- process
@app.post("/api/process")
def process():
    files = request.files.getlist("pdfs")
    files = [f for f in files if f and f.filename.lower().endswith(".pdf")]
    if not files:
        return jsonify({"error": "No PDF files received. Please select one or more contract note PDFs."}), 400

    batch_id  = uuid.uuid4().hex[:10]
    batch_dir = UPLOAD_DIR / batch_id
    batch_dir.mkdir(parents=True, exist_ok=True)

    saved = []
    for f in files:
        safe = os.path.basename(f.filename)
        p    = batch_dir / safe
        f.save(p)
        saved.append(p)

    results = parse_multiple(saved)
    for res, p in zip(sorted(results, key=lambda r: r["source_file"]),
                      sorted(saved, key=str)):
        res["source_file"] = Path(res["source_file"]).name

    xlsx_name = f"ContractNotes_Extract_{batch_id}.xlsx"
    xml_name  = f"ContractNotes_TallyImport_{batch_id}.xml"
    build_workbook(results, OUTPUT_DIR / xlsx_name)
    build_tally_xml(results, OUTPUT_DIR / xml_name)

    payload = {
        "batch_id":       batch_id,
        "download":       f"/api/download/{xlsx_name}",
        "tally_download": f"/api/download/{xml_name}",
        "notes":  [],
        "totals": {"buy_value": 0.0, "sell_value": 0.0, "trades": 0, "scrips": set()},
    }
    for res in results:
        for s in res["summary"]:
            payload["totals"]["buy_value"]  += s["buy_value"]
            payload["totals"]["sell_value"] += s["sell_value"]
            payload["totals"]["scrips"].add(s["symbol"])
        payload["totals"]["trades"] += len(res["trades"])
        payload["notes"].append({
            "file":             res["source_file"],
            "trade_date":       res.get("trade_date_iso") or res.get("trade_date"),
            "contract_note_no": res.get("contract_note_no"),
            "settlement_no":    res.get("settlement_no"),
            "scrips":           len(res["summary"]),
            "trades":           len(res["trades"]),
            "net_amount":       res["charges"].get("net_amount"),
            "dr_cr":            res["charges"].get("net_dr_cr", ""),
            "summary":          res["summary"],
            "warnings":         res.get("warnings", []),
            "error":            res.get("error"),
        })
    payload["totals"]["scrips"] = len(payload["totals"]["scrips"])
    return jsonify(payload)


# ---------------------------------------------------------------- download
@app.get("/api/download/<name>")
def download(name):
    p = OUTPUT_DIR / os.path.basename(name)
    if not p.exists():
        return jsonify({"error": "File not found"}), 404
    return send_file(p, as_attachment=True)


# ---------------------------------------------------------------- main
def open_browser():
    webbrowser.open("http://127.0.0.1:5050")


if __name__ == "__main__":
    print("=" * 55)
    print("  Contract Note Extractor  v1.8")
    print("  Equity Buy/Sell Transaction Extraction Tool")
    print("  http://127.0.0.1:5050")
    print("=" * 55)
    threading.Timer(1.5, open_browser).start()
    app.run(host="127.0.0.1", port=5050, debug=False, use_reloader=False)
