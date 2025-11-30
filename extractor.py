"""
Bill Extraction Module - Hybrid LLM + OCR Approach

This module uses a multi-method ensemble approach:
1. Primary: LLM Vision (GPT-4o or Gemini) for structured extraction
2. Fallback: OCR (pytesseract/easyocr) + regex parsing
3. Reconciliation: Cross-validate and deduplicate results

Token usage is tracked across all LLM calls.
"""

import os
import re
import json
import base64
import tempfile
import requests
from io import BytesIO
from typing import List, Dict, Any, Tuple, Optional
from dataclasses import dataclass, field
from PIL import Image

import config

# Lazy imports for optional dependencies
pytesseract = None
convert_from_path = None
easyocr_reader = None


def _init_ocr():
    """Lazy init OCR dependencies."""
    global pytesseract, convert_from_path
    if pytesseract is None:
        try:
            import pytesseract as pt
            pytesseract = pt
        except ImportError:
            pass
    if convert_from_path is None:
        try:
            from pdf2image import convert_from_path as cfp
            convert_from_path = cfp
        except ImportError:
            pass


def _init_easyocr():
    """Lazy init EasyOCR."""
    global easyocr_reader
    if easyocr_reader is None:
        try:
            import easyocr
            easyocr_reader = easyocr.Reader(['en'], gpu=False)
        except ImportError:
            pass


@dataclass
class TokenUsage:
    """Track cumulative token usage across LLM calls."""
    input_tokens: int = 0
    output_tokens: int = 0
    
    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens
    
    def add(self, input_t: int, output_t: int):
        self.input_tokens += input_t
        self.output_tokens += output_t
    
    def to_dict(self) -> dict:
        return {
            "total_tokens": self.total_tokens,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens
        }


@dataclass
class BillItem:
    """Represents a single line item from a bill."""
    item_name: str
    item_amount: float
    item_rate: Optional[float] = None
    item_quantity: Optional[float] = None
    
    def to_dict(self) -> dict:
        return {
            "item_name": self.item_name,
            "item_amount": self.item_amount,
            "item_rate": self.item_rate,
            "item_quantity": self.item_quantity
        }
    
    def key(self) -> Tuple[str, float]:
        """Unique key for deduplication."""
        return (self.item_name.strip().lower(), round(self.item_amount, 2))


@dataclass
class PageData:
    """Data extracted from a single page."""
    page_no: str
    page_type: str  # "Bill Detail" | "Final Bill" | "Pharmacy"
    bill_items: List[BillItem] = field(default_factory=list)
    subtotal: Optional[float] = None
    page_total: Optional[float] = None
    
    def to_dict(self) -> dict:
        return {
            "page_no": self.page_no,
            "page_type": self.page_type,
            "bill_items": [item.to_dict() for item in self.bill_items]
        }


# =============================================================================
# Document Download & Conversion
# =============================================================================

def download_document(url: str) -> Tuple[bytes, str]:
    """Download document from URL and detect type."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    response = requests.get(url, headers=headers, timeout=60)
    response.raise_for_status()
    
    content_type = response.headers.get('content-type', '').lower()
    
    if 'pdf' in content_type or url.lower().split('?')[0].endswith('.pdf'):
        doc_type = 'pdf'
    elif 'png' in content_type or url.lower().split('?')[0].endswith('.png'):
        doc_type = 'png'
    elif 'jpeg' in content_type or 'jpg' in content_type or url.lower().split('?')[0].endswith(('.jpg', '.jpeg')):
        doc_type = 'jpeg'
    else:
        # Try to detect from content
        if response.content[:4] == b'%PDF':
            doc_type = 'pdf'
        else:
            doc_type = 'png'  # Default to image
    
    return response.content, doc_type


def document_to_images(content: bytes, doc_type: str) -> List[Image.Image]:
    """Convert document content to list of PIL Images."""
    if doc_type == 'pdf':
        _init_ocr()
        if convert_from_path is None:
            raise ImportError("pdf2image not available. Install with: pip install pdf2image")
        
        # Save to temp file for pdf2image
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
            f.write(content)
            temp_path = f.name
        
        try:
            images = convert_from_path(temp_path, dpi=200)
        finally:
            os.unlink(temp_path)
        
        return images
    else:
        # Single image
        img = Image.open(BytesIO(content)).convert('RGB')
        return [img]


def image_to_base64(image: Image.Image, format: str = "PNG") -> str:
    """Convert PIL Image to base64 string."""
    buffer = BytesIO()
    image.save(buffer, format=format)
    return base64.b64encode(buffer.getvalue()).decode('utf-8')


# =============================================================================
# LLM Extraction (Primary Method)
# =============================================================================

EXTRACTION_PROMPT = """You are an expert bill/invoice data extractor. Analyze this bill image and extract ALL line items with their details.

IMPORTANT RULES:
1. Extract EVERY line item - do not miss any entries
2. Do NOT double count items that appear in summaries/totals
3. For each item extract: item_name (exact text), item_amount (net amount after discounts), item_rate (unit price), item_quantity
4. Identify the page type: "Bill Detail" (itemized charges), "Final Bill" (summary page), or "Pharmacy" (medicine/drug items)
5. If you see subtotals or totals, note them but don't include them as line items

Return a valid JSON object with this exact structure:
{
    "page_type": "Bill Detail" | "Final Bill" | "Pharmacy",
    "line_items": [
        {
            "item_name": "exact name as shown",
            "item_amount": 123.45,
            "item_rate": 100.00,
            "item_quantity": 1
        }
    ],
    "subtotal": null or number,
    "total": null or number,
    "notes": "any relevant observations"
}

If item_rate or item_quantity are not visible, use null.
Amounts should be numbers, not strings.
Extract items in the order they appear on the bill."""


def extract_with_openai(image: Image.Image, token_usage: TokenUsage) -> Optional[Dict]:
    """Extract bill data using OpenAI GPT-4o Vision."""
    if not config.OPENAI_API_KEY:
        return None
    
    try:
        from openai import OpenAI
        client = OpenAI(api_key=config.OPENAI_API_KEY)
        
        base64_image = image_to_base64(image)
        
        response = client.chat.completions.create(
            model=config.OPENAI_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": EXTRACTION_PROMPT},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{base64_image}",
                                "detail": "high"
                            }
                        }
                    ]
                }
            ],
            max_tokens=4096,
            temperature=0.1
        )
        
        # Track token usage
        if response.usage:
            token_usage.add(
                response.usage.prompt_tokens,
                response.usage.completion_tokens
            )
        
        # Parse JSON from response
        content = response.choices[0].message.content
        
        # Extract JSON from markdown code blocks if present
        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)\s*```', content)
        if json_match:
            content = json_match.group(1)
        
        return json.loads(content)
    
    except Exception as e:
        if config.DEBUG:
            print(f"OpenAI extraction error: {e}")
        return None


def extract_with_gemini(image: Image.Image, token_usage: TokenUsage) -> Optional[Dict]:
    """Extract bill data using Google Gemini Vision."""
    if not config.GOOGLE_API_KEY:
        return None
    
    try:
        import google.generativeai as genai
        genai.configure(api_key=config.GOOGLE_API_KEY)
        
        model = genai.GenerativeModel(config.GEMINI_MODEL)
        
        response = model.generate_content(
            [EXTRACTION_PROMPT, image],
            generation_config=genai.GenerationConfig(
                temperature=0.1,
                max_output_tokens=4096
            )
        )
        
        # Track token usage (approximate for Gemini)
        if hasattr(response, 'usage_metadata'):
            token_usage.add(
                getattr(response.usage_metadata, 'prompt_token_count', 0),
                getattr(response.usage_metadata, 'candidates_token_count', 0)
            )
        
        content = response.text
        
        # Extract JSON from markdown code blocks if present
        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)\s*```', content)
        if json_match:
            content = json_match.group(1)
        
        return json.loads(content)
    
    except Exception as e:
        if config.DEBUG:
            print(f"Gemini extraction error: {e}")
        return None


def extract_with_llm(image: Image.Image, token_usage: TokenUsage) -> Optional[Dict]:
    """Extract using configured LLM provider."""
    if config.LLM_PROVIDER == "gemini":
        result = extract_with_gemini(image, token_usage)
        if result:
            return result
        # Fallback to OpenAI
        return extract_with_openai(image, token_usage)
    else:
        result = extract_with_openai(image, token_usage)
        if result:
            return result
        # Fallback to Gemini
        return extract_with_gemini(image, token_usage)


# =============================================================================
# OCR Extraction (Fallback Method)
# =============================================================================

def ocr_with_pytesseract(image: Image.Image) -> str:
    """Extract text using pytesseract."""
    _init_ocr()
    if pytesseract is None:
        return ""
    
    try:
        return pytesseract.image_to_string(image)
    except Exception:
        return ""


def ocr_with_easyocr(image: Image.Image) -> str:
    """Extract text using EasyOCR."""
    _init_easyocr()
    if easyocr_reader is None:
        return ""
    
    try:
        import numpy as np
        img_array = np.array(image)
        results = easyocr_reader.readtext(img_array)
        return "\n".join([text for _, text, _ in results])
    except Exception:
        return ""


def parse_ocr_text(text: str) -> Tuple[List[BillItem], Optional[float], Optional[float]]:
    """Parse OCR text to extract line items using regex heuristics."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    items = []
    subtotal = None
    total = None
    
    # Regex for amounts: matches numbers like 123.45, 1,234.56, etc.
    amount_pattern = re.compile(r'[\d,]+\.?\d*')
    
    for line in lines:
        line_lower = line.lower()
        
        # Skip header/footer lines
        if any(skip in line_lower for skip in ['date', 'time', 'invoice', 'bill no', 'patient', 'doctor', 'address', 'phone', 'email', 'gst', 'tax id']):
            continue
        
        # Check for subtotal
        if any(st in line_lower for st in ['sub total', 'subtotal', 'sub-total']):
            amounts = amount_pattern.findall(line.replace(',', ''))
            if amounts:
                try:
                    subtotal = float(amounts[-1])
                except ValueError:
                    pass
            continue
        
        # Check for total
        if re.search(r'\b(grand\s*total|final\s*total|total\s*amount|net\s*amount)\b', line_lower):
            amounts = amount_pattern.findall(line.replace(',', ''))
            if amounts:
                try:
                    total = float(amounts[-1])
                except ValueError:
                    pass
            continue
        
        # Extract line items: lines with amounts that aren't totals
        amounts = amount_pattern.findall(line.replace(',', ''))
        amounts = [a for a in amounts if a and float(a) > 0]
        
        if amounts and len(amounts) >= 1:
            try:
                # Last amount is typically the line total
                item_amount = float(amounts[-1])
                
                # Try to extract quantity and rate
                item_qty = None
                item_rate = None
                
                if len(amounts) >= 3:
                    item_qty = float(amounts[0]) if float(amounts[0]) < 1000 else None
                    item_rate = float(amounts[-2]) if float(amounts[-2]) < item_amount * 10 else None
                elif len(amounts) >= 2:
                    # Could be qty and amount, or rate and amount
                    first = float(amounts[0])
                    if first < 100:  # Likely quantity
                        item_qty = first
                    else:
                        item_rate = first
                
                # Extract item name (text before first number)
                first_num_idx = re.search(r'\d', line)
                if first_num_idx:
                    item_name = line[:first_num_idx.start()].strip(' -:.')
                else:
                    item_name = line
                
                if item_name and item_amount > 0:
                    items.append(BillItem(
                        item_name=item_name,
                        item_amount=item_amount,
                        item_rate=item_rate,
                        item_quantity=item_qty
                    ))
            except ValueError:
                continue
    
    return items, subtotal, total


def extract_with_ocr(image: Image.Image) -> Tuple[List[BillItem], Optional[float], Optional[float], str]:
    """Extract using OCR fallback."""
    # Try pytesseract first
    text = ocr_with_pytesseract(image)
    
    # If pytesseract fails, try EasyOCR
    if not text.strip():
        text = ocr_with_easyocr(image)
    
    items, subtotal, total = parse_ocr_text(text)
    
    # Determine page type from text
    text_lower = text.lower()
    if any(kw in text_lower for kw in ['pharmacy', 'medicine', 'drug', 'tablet', 'capsule', 'syrup']):
        page_type = "Pharmacy"
    elif any(kw in text_lower for kw in ['final bill', 'grand total', 'total amount due', 'net payable']):
        page_type = "Final Bill"
    else:
        page_type = "Bill Detail"
    
    return items, subtotal, total, page_type


# =============================================================================
# Ensemble & Reconciliation
# =============================================================================

def llm_result_to_items(llm_result: Dict) -> Tuple[List[BillItem], Optional[float], Optional[float], str]:
    """Convert LLM JSON result to BillItem list."""
    items = []
    
    for item in llm_result.get('line_items', []):
        try:
            items.append(BillItem(
                item_name=str(item.get('item_name', '')),
                item_amount=float(item.get('item_amount', 0)),
                item_rate=float(item['item_rate']) if item.get('item_rate') is not None else None,
                item_quantity=float(item['item_quantity']) if item.get('item_quantity') is not None else None
            ))
        except (ValueError, TypeError):
            continue
    
    subtotal = llm_result.get('subtotal')
    total = llm_result.get('total')
    page_type = llm_result.get('page_type', 'Bill Detail')
    
    # Validate page_type
    if page_type not in ['Bill Detail', 'Final Bill', 'Pharmacy']:
        page_type = 'Bill Detail'
    
    return items, subtotal, total, page_type


def reconcile_results(
    llm_items: List[BillItem],
    ocr_items: List[BillItem],
    llm_subtotal: Optional[float],
    ocr_subtotal: Optional[float],
    llm_total: Optional[float],
    ocr_total: Optional[float]
) -> Tuple[List[BillItem], Optional[float], Optional[float]]:
    """
    Reconcile LLM and OCR results.
    Strategy: Trust LLM primarily, use OCR to catch missed items.
    """
    # Start with LLM items
    final_items = list(llm_items)
    seen_keys = {item.key() for item in final_items}
    
    # Add OCR items that weren't found by LLM
    for ocr_item in ocr_items:
        key = ocr_item.key()
        if key not in seen_keys:
            # Check if similar item exists (fuzzy match on name)
            name_lower = ocr_item.item_name.lower()
            similar = any(
                name_lower in existing.item_name.lower() or 
                existing.item_name.lower() in name_lower
                for existing in final_items
                if abs(existing.item_amount - ocr_item.item_amount) < 0.01
            )
            if not similar:
                final_items.append(ocr_item)
                seen_keys.add(key)
    
    # Use LLM subtotal/total if available, else OCR
    subtotal = llm_subtotal if llm_subtotal is not None else ocr_subtotal
    total = llm_total if llm_total is not None else ocr_total
    
    return final_items, subtotal, total


# =============================================================================
# Main Extraction Function
# =============================================================================

def extract_bill_data(document_url: str) -> Dict[str, Any]:
    """
    Main extraction function.
    
    Args:
        document_url: URL to the bill document (PDF or image)
    
    Returns:
        Response dict matching the required API schema
    """
    token_usage = TokenUsage()
    
    try:
        # Download and convert document
        content, doc_type = download_document(document_url)
        images = document_to_images(content, doc_type)
        
        all_page_data: List[PageData] = []
        seen_item_keys = set()
        
        for page_num, image in enumerate(images, start=1):
            page_items: List[BillItem] = []
            page_subtotal = None
            page_total = None
            page_type = "Bill Detail"
            
            # Primary: LLM extraction
            llm_result = extract_with_llm(image, token_usage)
            
            if llm_result:
                llm_items, llm_subtotal, llm_total, llm_page_type = llm_result_to_items(llm_result)
                page_type = llm_page_type
                page_subtotal = llm_subtotal
                page_total = llm_total
                
                # If OCR fallback enabled, also run OCR for reconciliation
                if config.USE_OCR_FALLBACK:
                    ocr_items, ocr_subtotal, ocr_total, _ = extract_with_ocr(image)
                    page_items, page_subtotal, page_total = reconcile_results(
                        llm_items, ocr_items,
                        llm_subtotal, ocr_subtotal,
                        llm_total, ocr_total
                    )
                else:
                    page_items = llm_items
            else:
                # Fallback to OCR only
                page_items, page_subtotal, page_total, page_type = extract_with_ocr(image)
            
            # Deduplicate across pages
            unique_items = []
            for item in page_items:
                key = item.key()
                if key not in seen_item_keys:
                    seen_item_keys.add(key)
                    unique_items.append(item)
            
            page_data = PageData(
                page_no=str(page_num),
                page_type=page_type,
                bill_items=unique_items,
                subtotal=page_subtotal,
                page_total=page_total
            )
            all_page_data.append(page_data)
        
        # Calculate totals
        total_item_count = sum(len(page.bill_items) for page in all_page_data)
        
        # Build response
        response = {
            "is_success": True,
            "token_usage": token_usage.to_dict(),
            "data": {
                "pagewise_line_items": [page.to_dict() for page in all_page_data],
                "total_item_count": total_item_count
            }
        }
        
        return response
    
    except Exception as e:
        if config.DEBUG:
            import traceback
            traceback.print_exc()
        
        return {
            "is_success": False,
            "token_usage": token_usage.to_dict(),
            "error": str(e),
            "data": {
                "pagewise_line_items": [],
                "total_item_count": 0
            }
        }
