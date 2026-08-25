# -*- coding: utf-8 -*-
"""
partner_base.py
---------------
Auth and response helpers for the Partner App direct Odoo connection.

Auth flow:
  Login → Odoo issues JWT (signed with hcp.partner_jwt_secret)
  Every protected request: Authorization: Bearer <TOKEN>

Token payload: { "role": "company"|"worker", "id": <int>, "exp": <ts> }
"""
import functools
import json
import logging
import re

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

_ATTACHMENT_URL_RE = re.compile(r'/web/content/(\d+)')


# ── Response helpers ──────────────────────────────────────────────────────────

def ok(data: dict, status: int = 200):
    return {'success': True, **data}


def err(message: str, status: int = 400):
    return {'success': False, 'message': message}


def json_resp(data, status=200):
    """For type='http' GET routes."""
    return request.make_json_response(data, status=status)


def client_ip():
    """Best-effort caller IP, honoring a reverse proxy's X-Forwarded-For."""
    xff = request.httprequest.headers.get('X-Forwarded-For', '')
    if xff:
        return xff.split(',')[0].strip()
    return request.httprequest.remote_addr or 'unknown'


def check_rate_limit(key, limit, window_minutes):
    """
    Simple fixed-window rate limiter backed by ir.config_parameter — mirrors
    the OTP hash/expiry storage pattern already used in partner_auth.py.
    Returns True if this call is allowed (and records it), False once `key`
    has been called `limit` times within the current window.
    """
    import json as _json
    from datetime import datetime, timedelta, timezone

    ICP = request.env['ir.config_parameter'].sudo()
    param_key = f'hcp.ratelimit.{key}'
    now = datetime.now(timezone.utc)

    count = 0
    window_start = now
    stored = ICP.get_param(param_key, '')
    if stored:
        try:
            data = _json.loads(stored)
            window_start = datetime.fromisoformat(data['window_start'])
            if now - window_start < timedelta(minutes=window_minutes):
                count = data['count']
            else:
                window_start = now
        except Exception:
            window_start = now

    if count >= limit:
        return False

    ICP.set_param(param_key, _json.dumps({
        'count': count + 1,
        'window_start': window_start.isoformat(),
    }))
    return True


def relink_attachment(env, url, res_model, res_id):
    """
    Uploads via /api/partner/auth/register/upload and /api/partner/uploads
    create a standalone ir.attachment (res_id=0 or unset) and hand back a
    /web/content/<id>/... URL — the attachment is never linked to the record
    that URL gets stored on. This re-points that attachment at the real
    record so it shows up (and is downloadable) from the record's own
    Attachments, instead of staying an orphaned, unrelated file forever.
    Returns the attachment recordset touched (possibly empty).
    """
    if not url:
        return env['ir.attachment']
    match = _ATTACHMENT_URL_RE.search(url)
    if not match:
        return env['ir.attachment']
    attachment = env['ir.attachment'].sudo().browse(int(match.group(1)))
    if not attachment.exists():
        return env['ir.attachment']
    attachment.write({'res_model': res_model, 'res_id': res_id})
    return attachment


def normalize_phone(raw):
    """
    Digits-only, last-9 comparison key for Saudi mobile numbers so
    +9665XXXXXXXX / 9665XXXXXXXX / 05XXXXXXXX / 5XXXXXXXX all match.
    """
    digits = ''.join(ch for ch in (raw or '') if ch.isdigit())
    return digits[-9:] if digits else ''


def body():
    """Parse request body — handles plain JSON and JSON-RPC wrapped."""
    try:
        data = request.get_json_data() or {}
        if 'params' not in data:
            return data
        params = data['params']
        if isinstance(params, list):
            return params[0] if params else {}
        return params if isinstance(params, dict) else {}
    except Exception:
        return {}


# ── JWT ───────────────────────────────────────────────────────────────────────

def _get_secret():
    secret = request.env['ir.config_parameter'].sudo().get_param(
        'hcp.partner_jwt_secret', ''
    )
    if not secret or secret == 'PARTNER_SECRET_CHANGE_ME':
        import logging
        logging.getLogger(__name__).error(
            '[HCP Partner] CRITICAL: hcp.partner_jwt_secret is not set or using default! '
            'Go to Settings → System Parameters and set a strong random secret.'
        )
        # Still return the value so existing sessions keep working during migration
        return secret or 'PARTNER_SECRET_CHANGE_ME'
    return secret


def issue_token(role, record_id):
    """Issue a 30-day JWT for a company or worker."""
    try:
        import jwt as pyjwt
        from datetime import datetime, timedelta, timezone
        payload = {
            'role': role,
            'id': record_id,
            'exp': datetime.now(timezone.utc) + timedelta(days=30),
            'iat': datetime.now(timezone.utc),
        }
        return pyjwt.encode(payload, _get_secret(), algorithm='HS256')
    except Exception as e:
        _logger.error('[Partner JWT] Issue failed: %s', e)
        return None


def decode_token(token):
    """Decode and validate JWT. Returns payload or raises."""
    import jwt as pyjwt
    return pyjwt.decode(token, _get_secret(), algorithms=['HS256'])


# ── Auth decorator ────────────────────────────────────────────────────────────

def require_partner_auth(fn):
    """
    Validates Bearer JWT.
    Sets request.partner_role and request.partner_id on success.
    """
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        auth = request.httprequest.headers.get('Authorization', '')
        if not auth.startswith('Bearer '):
            if request.httprequest.method == 'GET':
                return request.make_json_response(
                    {'success': False, 'message': 'Authorization token missing'}, status=401
                )
            return {'success': False, 'message': 'Authorization token missing'}

        token = auth[7:].strip()
        try:
            payload = decode_token(token)
            request.partner_role = payload['role']
            request.partner_id   = int(payload['id'])
        except Exception as e:
            if request.httprequest.method == 'GET':
                return request.make_json_response(
                    {'success': False, 'message': f'Invalid token: {e}'}, status=401
                )
            return {'success': False, 'message': f'Invalid token: {e}'}

        return fn(*args, **kwargs)
    return wrapper


def require_company(fn):
    """Requires role=company."""
    @functools.wraps(fn)
    @require_partner_auth
    def wrapper(*args, **kwargs):
        if request.partner_role != 'company':
            if request.httprequest.method == 'GET':
                return request.make_json_response(
                    {'success': False, 'message': 'Company access required'}, status=403
                )
            return {'success': False, 'message': 'Company access required'}
        return fn(*args, **kwargs)
    return wrapper


def require_worker(fn):
    """Requires role=worker."""
    @functools.wraps(fn)
    @require_partner_auth
    def wrapper(*args, **kwargs):
        if request.partner_role != 'worker':
            if request.httprequest.method == 'GET':
                return request.make_json_response(
                    {'success': False, 'message': 'Worker access required'}, status=403
                )
            return {'success': False, 'message': 'Worker access required'}
        return fn(*args, **kwargs)
    return wrapper
