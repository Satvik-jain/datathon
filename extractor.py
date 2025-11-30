import os
import re
import tempfile
import requests
from PIL import Image
import pytesseract
from pdf2image import convert_from_path


def download_file(url: str) -> str:
    r = requests.get(url, stream=True, timeout=30)
    r.raise_for_status()
    suffix = '.pdf' if 'pdf' in r.headers.get('content-type', '').lower() or url.lower().endswith('.pdf') else os.path.splitext(url)[1] or '.png'
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    with open(path, 'wb') as f:
        for chunk in r.iter_content(1024 * 32):
            f.write(chunk)
    return path


def image_pages_from_document(path: str):
    ext = os.path.splitext(path)[1].lower()
    if ext == '.pdf':
        images = convert_from_path(path)
    else:
        images = [Image.open(path).convert('RGB')]
    return images


def ocr_image(image: Image.Image) -> str:
    text = pytesseract.image_to_string(image)
    return text


def parse_lines_for_items(text: str):
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    items = []
    amount_re = re.compile(r"(?<!\d)(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{2}))(?!\d)")
    subtotal = None
    total = None

    for ln in lines:
        low = ln.lower()
        if 'sub total' in low or 'subtotal' in low or 'sub-total' in low:
            m = amount_re.findall(ln)
            if m:
                subtotal = float(m[-1].replace(',', '').replace(' ', ''))
            continue
        if 'grand total' in low or 'final total' in low or '\btotal\b' in low:
            m = amount_re.findall(ln)
            if m:
                total = float(m[-1].replace(',', '').replace(' ', ''))
            continue

        # Heuristic: lines containing at least one amount are potential items
        m = amount_re.findall(ln)
        if m:
            # last amount is considered item_amount; earlier amounts could be qty/rate
            last_amt = float(m[-1].replace(',', '').replace(' ', ''))
            qty = None
            rate = None
            if len(m) >= 2:
                try:
                    qty = float(m[-3].replace(',', '')) if len(m) >= 3 else None
                except:
                    qty = None
                try:
                    rate = float(m[-2].replace(',', ''))
                except:
                    rate = None

            # item name: text before first amount
            split_idx = ln.find(m[0])
            item_name = ln[:split_idx].strip(' -:.') if split_idx != -1 else ln

            items.append({
                'item_name': item_name or ln,
                'item_amount': float(last_amt),
                'item_rate': rate if rate is not None else None,
                'item_quantity': qty if qty is not None else None
            })

    return items, subtotal, total


def extract_bill_data(document_url: str) -> dict:
    local_path = download_file(document_url)
    pages = image_pages_from_document(local_path)
    pagewise = []
    seen_items = set()
    total_item_count = 0

    for i, img in enumerate(pages, start=1):
        text = ocr_image(img)
        items, subtotal, total = parse_lines_for_items(text)

        # Deduplicate using tuple (name, amount)
        unique_items = []
        for it in items:
            key = (it['item_name'].strip().lower(), float(it['item_amount']))
            if key in seen_items:
                continue
            seen_items.add(key)
            unique_items.append(it)

        total_item_count += len(unique_items)

        page_obj = {
            'page_no': str(i),
            'page_type': 'Bill Detail',
            'bill_items': unique_items
        }
        if subtotal is not None:
            page_obj['subtotal'] = subtotal
        if total is not None:
            page_obj['page_total'] = total

        pagewise.append(page_obj)

    # Final total: sum of unique item amounts
    final_total = sum([amt for (_, amt) in seen_items])

    response = {
        'is_success': True,
        'token_usage': {
            'total_tokens': 0,
            'input_tokens': 0,
            'output_tokens': 0
        },
        'data': {
            'pagewise_line_items': pagewise,
            'total_item_count': total_item_count,
            'final_total': float(final_total)
        }
    }

    try:
        os.remove(local_path)
    except Exception:
        pass

    return response
