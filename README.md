# Bill Extraction API (Datathon)

This repository contains a minimal end-to-end scaffold for the bill/invoice line-item extraction task requested in the problem statement.

**What I added**
- `app.py` : Flask app exposing `POST /extract-bill-data` that accepts JSON `{ "document": "<url>" }`.
- `extractor.py` : Download + convert document pages to images, OCR (pytesseract) and simple heuristics to extract line items, subtotals and final total.
- `requirements.txt` : Python dependencies.
- `.gitignore`

**How it works (high level)**
1. The API receives a URL to a document (image or PDF).
2. The service downloads the document and converts PDFs to images.
3. Each page is OCR'd (pytesseract). Extractor uses regex heuristics to find lines with amounts and builds line items.
4. Items are deduplicated (by lowercased name + amount) to avoid double-counting. A `final_total` is the sum of unique item amounts.

**Notes & Caveats**
- The provided parser uses simple heuristics and will need tuning for real data. For production, a layout-aware approach (layout-parser, Google Document AI, or fine-tuned LLM + visual features) is recommended.
- To avoid OCR errors, consider training or using domain-specific models and table extraction tools.

**Setup (Windows)**
1. Install Tesseract OCR (exe) and ensure `tesseract.exe` is on your PATH: https://github.com/tesseract-ocr/tesseract
2. Create a virtual environment and install deps:

```powershell
cd "c:\Users\satvi\Desktop\Datathon"
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

3. (pdf2image) On Windows, you may need `poppler` binaries. Download and add to PATH: http://blog.alivate.com.au/poppler-windows/

**Run**

```powershell
$env:FLASK_APP='app.py'
python -m flask run
```

Then POST to `http://127.0.0.1:5000/extract-bill-data` with JSON body `{"document":"<file_url>"}`.

**GitHub push**
I will initialize a local git repo and commit these files. To push to `https://github.com/Satvik-jain/datathon` I will need your GitHub credentials or a personal access token (PAT) or an SSH key configured on this machine — let me know which you prefer and I will run the push.

**Next recommendations**
- Add sample documents to `data/` and integration tests.
- Improve parsing: use table extraction (Camelot, TabularOCR), layout-aware OCR or LLM-based post-processing.
- Add Dockerfile and CI for builds and automated checks.
