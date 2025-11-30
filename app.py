from flask import Flask, request, jsonify
from extractor import extract_bill_data
import os

app = Flask(__name__)


@app.route('/extract-bill-data', methods=['POST'])
def extract_bill_data_route():
    payload = request.get_json(force=True)
    if not payload or 'document' not in payload:
        return jsonify({'is_success': False, 'error': 'Missing `document` field'}), 400

    document_url = payload['document']
    try:
        result = extract_bill_data(document_url)
        return jsonify(result), 200
    except Exception as e:
        return jsonify({'is_success': False, 'error': str(e)}), 500


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
