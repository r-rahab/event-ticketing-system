import base64
from datetime import datetime
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from django.conf import settings


class MpesaError(Exception):
    pass


_TOKEN_CACHE = {
    'token': None,
    'expires_at': 0.0,
}


def normalize_kenyan_phone(raw_phone):
    """Convert 07XXXXXXXX, 01XXXXXXXX, +2547XXXXXXXX, or 2547XXXXXXXX to 2547XXXXXXXX."""
    digits = re.sub(r'\D', '', (raw_phone or '').strip())
    if len(digits) == 10 and digits.startswith(('07', '01')):
        return '254' + digits[1:]
    if len(digits) == 9 and digits.startswith(('7', '1')):
        return '254' + digits
    if len(digits) == 12 and digits.startswith(('2547', '2541')):
        return digits
    return None


def _base_url():
    env = getattr(settings, 'MPESA_ENV', 'sandbox').lower()
    if env == 'production':
        return 'https://api.safaricom.co.ke'
    return 'https://sandbox.safaricom.co.ke'


def _stk_password(shortcode, passkey, timestamp):
    raw = f"{shortcode}{passkey}{timestamp}".encode('utf-8')
    return base64.b64encode(raw).decode('utf-8')


def _clean_error_body(body, fallback):
    text = (body or '').strip()
    if not text or '<html' in text.lower() or 'incapsula' in text.lower():
        return fallback
    try:
        parsed = json.loads(text)
        return parsed.get('errorMessage') or parsed.get('ResponseDescription') or fallback
    except ValueError:
        return text[:180]


def get_charge_amount(amount):
    """In sandbox mode, cap test charge to MPESA_SANDBOX_AMOUNT (default KES 1) to protect real cash."""
    env = getattr(settings, 'MPESA_ENV', 'sandbox').lower()
    if env == 'sandbox':
        sandbox_amt = getattr(settings, 'MPESA_SANDBOX_AMOUNT', '1')
        if str(sandbox_amt).strip().isdigit() and int(sandbox_amt) >= 1:
            return int(sandbox_amt)
    return max(1, int(round(float(amount))))


def get_access_token(force_refresh=False):
    now = time.time()
    if not force_refresh and _TOKEN_CACHE['token'] and now < _TOKEN_CACHE['expires_at']:
        return _TOKEN_CACHE['token']

    consumer_key = getattr(settings, 'MPESA_CONSUMER_KEY', '').strip()
    consumer_secret = getattr(settings, 'MPESA_CONSUMER_SECRET', '').strip()
    if not consumer_key or not consumer_secret:
        raise MpesaError(
            "Daraja API credentials are not configured yet. Add MPESA_CONSUMER_KEY and "
            "MPESA_CONSUMER_SECRET in your .env file."
        )

    creds = base64.b64encode(f"{consumer_key}:{consumer_secret}".encode('utf-8')).decode('utf-8')
    url = f"{_base_url()}/oauth/v1/generate?grant_type=client_credentials"
    req = Request(
        url,
        headers={
            'Authorization': f'Basic {creds}',
            'Accept': 'application/json',
            'User-Agent': 'GatePass/1.0',
        },
    )

    try:
        with urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode('utf-8'))
    except HTTPError as exc:
        body = exc.read().decode('utf-8', errors='ignore')
        msg = _clean_error_body(body, f"Safaricom returned HTTP {exc.code}. Please wait a moment and try again.")
        raise MpesaError(f"Daraja authentication failed: {msg}")
    except URLError as exc:
        raise MpesaError(f"Could not reach Safaricom Daraja: {exc.reason}")

    token = data.get('access_token')
    if not token:
        raise MpesaError("Daraja did not return an access token.")

    try:
        ttl = int(data.get('expires_in', 3599))
    except (TypeError, ValueError):
        ttl = 3599
    _TOKEN_CACHE['token'] = token
    _TOKEN_CACHE['expires_at'] = now + max(60, ttl - 120)
    return token


def initiate_stk_push(phone_number, amount, account_reference, transaction_desc='GatePass Tkt'):
    """Send Lipa Na M-Pesa Online STK Push prompt to the user's phone."""
    token = get_access_token()
    shortcode = str(getattr(settings, 'MPESA_SHORTCODE', '174379')).strip()
    passkey = getattr(settings, 'MPESA_PASSKEY', '').strip()
    callback_url = getattr(settings, 'MPESA_CALLBACK_URL', '').strip()
    transaction_type = getattr(settings, 'MPESA_TRANSACTION_TYPE', 'CustomerPayBillOnline').strip()

    if not passkey:
        raise MpesaError("MPESA_PASSKEY is missing in your .env configuration.")
    if not callback_url.startswith('https://'):
        raise MpesaError("MPESA_CALLBACK_URL must be a valid https:// URL.")

    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    password = _stk_password(shortcode, passkey, timestamp)
    int_amount = get_charge_amount(amount)

    payload = {
        'BusinessShortCode': shortcode,
        'Password': password,
        'Timestamp': timestamp,
        'TransactionType': transaction_type,
        'Amount': int_amount,
        'PartyA': phone_number,
        'PartyB': shortcode,
        'PhoneNumber': phone_number,
        'CallBackURL': callback_url,
        'AccountReference': str(account_reference)[:12],
        'TransactionDesc': str(transaction_desc)[:13],
    }

    url = f"{_base_url()}/mpesa/stkpush/v1/processrequest"
    req = Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'User-Agent': 'GatePass/1.0',
        },
        method='POST',
    )

    try:
        with urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode('utf-8'))
    except HTTPError as exc:
        body = exc.read().decode('utf-8', errors='ignore')
        msg = _clean_error_body(body, f"Safaricom returned HTTP {exc.code}. Please try again.")
        raise MpesaError(f"M-Pesa request failed: {msg}")
    except URLError as exc:
        raise MpesaError(f"Could not connect to Safaricom Daraja: {exc.reason}")

    if str(data.get('ResponseCode')) != '0':
        raise MpesaError(data.get('ResponseDescription') or 'STK Push was rejected by Safaricom.')

    data['charged_amount'] = int_amount
    return data


def query_stk_push(checkout_request_id):
    """
    Query Safaricom Daraja for the current status of an STK Push request.
    Returns a dict: {'state': 'pending'|'success'|'cancelled'|'failed', 'result_code': int|None, 'result_desc': str}
    """
    token = get_access_token()
    shortcode = str(getattr(settings, 'MPESA_SHORTCODE', '174379')).strip()
    passkey = getattr(settings, 'MPESA_PASSKEY', '').strip()
    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    password = _stk_password(shortcode, passkey, timestamp)

    payload = {
        'BusinessShortCode': shortcode,
        'Password': password,
        'Timestamp': timestamp,
        'CheckoutRequestID': checkout_request_id,
    }

    url = f"{_base_url()}/mpesa/stkpushquery/v1/query"
    req = Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'User-Agent': 'GatePass/1.0',
        },
        method='POST',
    )

    try:
        with urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode('utf-8'))
    except HTTPError as exc:
        body = exc.read().decode('utf-8', errors='ignore')
        try:
            err_json = json.loads(body)
        except ValueError:
            err_json = {}
        err_code = str(err_json.get('errorCode', ''))
        err_msg = str(err_json.get('errorMessage', ''))
        if err_code == '500.001.1001' or 'being processed' in err_msg.lower():
            return {'state': 'pending', 'result_code': None, 'result_desc': 'Waiting for M-Pesa PIN on your phone...'}
        msg = _clean_error_body(body, f"Waiting on Safaricom confirmation (HTTP {exc.code})...")
        raise MpesaError(msg)
    except URLError as exc:
        raise MpesaError(f"Could not reach Safaricom Daraja: {exc.reason}")

    raw_code = data.get('ResultCode')
    result_desc = data.get('ResultDesc') or data.get('ResponseDescription') or ''

    if raw_code is None or str(raw_code) == '4999':
        return {'state': 'pending', 'result_code': None, 'result_desc': 'Waiting for M-Pesa PIN on your phone...'}

    try:
        code = int(raw_code)
    except (TypeError, ValueError):
        return {'state': 'pending', 'result_code': None, 'result_desc': result_desc}

    if code == 0:
        return {'state': 'success', 'result_code': 0, 'result_desc': result_desc or 'Payment confirmed.'}
    if code == 1032:
        return {'state': 'cancelled', 'result_code': 1032, 'result_desc': 'Payment was cancelled on your phone.'}
    if code == 1037:
        return {'state': 'failed', 'result_code': 1037, 'result_desc': 'M-Pesa prompt timed out before PIN was entered.'}
    if code == 1:
        return {'state': 'failed', 'result_code': 1, 'result_desc': 'Insufficient M-Pesa balance.'}
    if code == 2001:
        return {'state': 'failed', 'result_code': 2001, 'result_desc': 'Wrong M-Pesa PIN entered.'}

    return {'state': 'failed', 'result_code': code, 'result_desc': result_desc or 'Payment did not complete.'}
