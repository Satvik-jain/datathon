# Bill Extraction API

An AI-powered bill/invoice data extraction API that uses a hybrid approach combining **LLM Vision** (GPT-4o / Gemini) with traditional **OCR** for robust line-item extraction.

## 🎯 Problem Statement

Extract line items from multi-page bills/invoices with:
- Individual item names, amounts, rates, and quantities
- Page-wise breakdown with page types (Bill Detail / Final Bill / Pharmacy)
- Token usage tracking for LLM calls
- No double-counting of items across pages

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    POST /extract-bill-data                  │
│                         { "document": url }                 │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                   Document Download & Convert               │
│              (PDF → Images, or direct image load)           │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
              ┌───────────────┴───────────────┐
              │                               │
              ▼                               ▼
┌─────────────────────────┐     ┌─────────────────────────┐
│   LLM Vision Extraction │     │    OCR Fallback         │
│   (GPT-4o / Gemini)     │     │   (Tesseract/EasyOCR)   │
│                         │     │                         │
│   - Structured JSON     │     │   - Text extraction     │
│   - Page type detect    │     │   - Regex parsing       │
│   - Token tracking      │     │   - Heuristics          │
└─────────────────────────┘     └─────────────────────────┘
              │                               │
              └───────────────┬───────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                    Ensemble Reconciliation                  │
│       - Trust LLM results primarily                         │
│       - Add OCR items missed by LLM                         │
│       - Deduplicate across pages                            │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                      Response Builder                       │
│     { is_success, token_usage, data: { pagewise_... } }     │
└─────────────────────────────────────────────────────────────┘
```

## 📁 Project Structure

```
├── app.py              # Flask API server
├── extractor.py        # Hybrid extraction logic (LLM + OCR)
├── config.py           # Configuration management
├── requirements.txt    # Python dependencies
├── Dockerfile          # Container for deployment
├── .env.example        # Environment variables template
└── README.md           # This file
```

## 🚀 Quick Start

### 1. Clone & Setup

```bash
git clone https://github.com/Satvik-jain/datathon.git
cd datathon

# Create virtual environment
python -m venv .venv

# Activate (Windows PowerShell)
.\.venv\Scripts\Activate.ps1

# Or (Linux/Mac)
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Configure API Keys

```bash
# Copy example env file
cp .env.example .env

# Edit .env and add your API key(s)
# At minimum, set OPENAI_API_KEY or GOOGLE_API_KEY
```

**.env file:**
```env
OPENAI_API_KEY=sk-your-key-here
# OR
GOOGLE_API_KEY=your-gemini-key-here

LLM_PROVIDER=openai  # or "gemini"
USE_OCR_FALLBACK=true
DEBUG=false
```

### 3. (Optional) Install OCR Dependencies

For OCR fallback support:

**Windows:**
- Download Tesseract: https://github.com/tesseract-ocr/tesseract
- Add to PATH
- Download Poppler: http://blog.alivate.com.au/poppler-windows/
- Add `bin/` to PATH

**Linux:**
```bash
sudo apt-get install tesseract-ocr poppler-utils
```

### 4. Run the Server

```bash
# Development
python app.py

# Production
gunicorn --bind 0.0.0.0:5000 --workers 2 --timeout 120 app:app
```

## 🐳 Docker Deployment

```bash
# Build
docker build -t bill-extractor .

# Run
docker run -d -p 5000:5000 \
  -e OPENAI_API_KEY=sk-your-key \
  -e LLM_PROVIDER=openai \
  bill-extractor
```

## 📡 API Usage

### Request

```http
POST /extract-bill-data
Content-Type: application/json

{
    "document": "https://example.com/path/to/invoice.pdf"
}
```

### Response

```json
{
    "is_success": true,
    "token_usage": {
        "total_tokens": 2500,
        "input_tokens": 2000,
        "output_tokens": 500
    },
    "data": {
        "pagewise_line_items": [
            {
                "page_no": "1",
                "page_type": "Bill Detail",
                "bill_items": [
                    {
                        "item_name": "Room Charges",
                        "item_amount": 5000.00,
                        "item_rate": 1000.00,
                        "item_quantity": 5
                    },
                    {
                        "item_name": "Doctor Consultation",
                        "item_amount": 1500.00,
                        "item_rate": 1500.00,
                        "item_quantity": 1
                    }
                ]
            }
        ],
        "total_item_count": 2
    }
}
```

### Test with cURL

```bash
curl -X POST http://localhost:5000/extract-bill-data \
  -H "Content-Type: application/json" \
  -d '{"document": "https://your-document-url.com/bill.png"}'
```

### Health Check

```bash
curl http://localhost:5000/health
# {"status": "ok"}
```

## 🔧 Configuration Options

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENAI_API_KEY` | - | OpenAI API key for GPT-4o Vision |
| `GOOGLE_API_KEY` | - | Google API key for Gemini |
| `LLM_PROVIDER` | `openai` | Primary LLM: `openai` or `gemini` |
| `OPENAI_MODEL` | `gpt-4o` | OpenAI model name |
| `GEMINI_MODEL` | `gemini-1.5-flash` | Gemini model name |
| `USE_OCR_FALLBACK` | `true` | Enable OCR for reconciliation |
| `DEBUG` | `false` | Enable debug logging |
| `PORT` | `5000` | Server port |

## 📊 How It Works

1. **Document Download**: Fetches the document from the provided URL (supports PDF and images)

2. **Page Conversion**: Converts multi-page PDFs to individual images (200 DPI)

3. **LLM Extraction** (Primary):
   - Sends each page image to GPT-4o/Gemini Vision
   - Structured prompt for JSON extraction
   - Tracks token usage across all calls

4. **OCR Extraction** (Fallback/Reconciliation):
   - Runs Tesseract/EasyOCR on each page
   - Regex-based parsing for amounts and items
   - Page type detection from keywords

5. **Ensemble Reconciliation**:
   - Trusts LLM results primarily
   - Adds OCR-detected items missed by LLM
   - Fuzzy deduplication by name + amount

6. **Cross-Page Deduplication**:
   - Items are tracked globally to prevent double-counting
   - Uses (lowercased_name, rounded_amount) as unique key

## 🎯 Accuracy Tips

- **Use GPT-4o** for best accuracy on complex layouts
- **Enable OCR fallback** to catch items LLM might miss
- For **scanned documents**, increase image DPI in `document_to_images()`
- For **handwritten bills**, consider using specialized OCR models

## 📝 Submission Notes

- **GitHub Repository**: https://github.com/Satvik-jain/datathon
- **API Endpoint**: Deploy to any cloud provider (Azure, AWS, GCP, Heroku, Railway, Render)
- **Webhook URL Format**: `https://your-deployed-url.com/extract-bill-data`

## 🚀 Cloud Deployment Options

### Railway (Recommended - Easy)
```bash
# Install Railway CLI, then:
railway login
railway init
railway up
```

### Render
1. Connect GitHub repo
2. Set environment variables
3. Deploy

### Azure App Service
```bash
az webapp up --name bill-extractor --resource-group myRG --runtime "PYTHON:3.11"
```

## 📄 License

MIT License
