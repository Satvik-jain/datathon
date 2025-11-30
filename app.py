from flask import Flask, request, jsonify
from extractor import extract_bill_data
import os

app = Flask(__name__)


@app.route('/extract-bill-data', methods=['POST'])
def extract_bill_data_route():
    """
    POST /extract-bill-data
    
    Request body:
    {
        "document": "<url to document>"
    }
    
    Response: See README.md for full schema
    """
    payload = request.get_json(force=True)
    if not payload or 'document' not in payload:
        return jsonify({
            'is_success': False, 
            'error': 'Missing `document` field',
            'token_usage': {'total_tokens': 0, 'input_tokens': 0, 'output_tokens': 0},
            'data': {'pagewise_line_items': [], 'total_item_count': 0}
        }), 400

    document_url = payload['document']
    try:
        result = extract_bill_data(document_url)
        status_code = 200 if result.get('is_success') else 500
        return jsonify(result), status_code
    except Exception as e:
        return jsonify({
            'is_success': False, 
            'error': str(e),
            'token_usage': {'total_tokens': 0, 'input_tokens': 0, 'output_tokens': 0},
            'data': {'pagewise_line_items': [], 'total_item_count': 0}
        }), 500


@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint."""
    return jsonify({'status': 'ok'}), 200


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=os.environ.get('DEBUG', 'false').lower() == 'true')
