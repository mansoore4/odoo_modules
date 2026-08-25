# -*- coding: utf-8 -*-
"""
partner_auth.py
---------------
POST /api/partner/auth/company/login
POST /api/partner/auth/company/register
POST /api/partner/auth/worker/login
POST /api/partner/auth/password/phone-hint
POST /api/partner/auth/password/reset   (requires a verified Firebase ID token)
"""
from odoo import http
from odoo.http import request
from .partner_base import (
    ok, err, body, issue_token,
    client_ip, check_rate_limit, normalize_phone, relink_attachment,
)
from .firebase_auth import verify_firebase_token
import logging

_logger = logging.getLogger(__name__)


class HcpPartnerAuthController(http.Controller):

    # ── POST /api/partner/auth/company/login ──────────────────────────────────
    @http.route('/api/partner/auth/company/login', type='json', auth='none',
                methods=['POST'], csrf=False, cors='*')
    def company_login(self, **kw):
        data       = body()
        identifier = (data.get('identifier') or '').strip()
        password   = (data.get('password') or '').strip()

        if not identifier or not password:
            return err('identifier and password are required')

        company = request.env['res.partner'].sudo().search([
            '|',
            ('company_email', '=', identifier),
            ('email', '=', identifier),
            ('hcp_is_partner_company', '=', True),
        ], limit=1)

        if not company:
            return err('Invalid credentials', 401)

        if not company.verify_password(password):
            return err('Invalid credentials', 401)

        if company.partner_status != 'approved':
            return err(
                f'Account not approved. Current status: {company.partner_status}',
                403
            )

        token = issue_token('company', company.id)
        return ok({
            'token': token,
            'role': 'company',
            'company': company.to_partner_dict(),
        })

    # ── POST /api/partner/auth/worker/login ───────────────────────────────────
    @http.route('/api/partner/auth/worker/login', type='json', auth='none',
                methods=['POST'], csrf=False, cors='*')
    def worker_login(self, **kw):
        data      = body()
        worker_id = (data.get('workerId') or '').strip()
        password  = (data.get('password') or '').strip()

        if not worker_id or not password:
            return err('workerId and password are required')

        worker = request.env['hcp.worker'].sudo().search([
            ('worker_id_seq', '=', worker_id)
        ], limit=1)

        if not worker:
            return err('Invalid credentials', 401)

        if not worker.verify_password(password):
            return err('Invalid credentials', 401)

        if not worker.is_active:
            return err('Your account has been deactivated. Contact your company.', 403)

        token = issue_token('worker', worker.id)
        return ok({
            'token': token,
            'role': 'worker',
            'worker': worker.to_dict(),
        })

    # ── POST /api/partner/auth/company/register ───────────────────────────────
    @http.route('/api/partner/auth/company/register', type='json', auth='none',
                methods=['POST'], csrf=False, cors='*')
    def company_register(self, **kw):
        data = body()

        required = ('companyName', 'companyEmail', 'companyPhone', 'password',
                    'ownerName', 'ownerNationalId', 'ownerMobile')
        missing = [f for f in required if not data.get(f)]
        if missing:
            return err(f'Missing required fields: {", ".join(missing)}')

        if len(data['password']) < 8:
            return err('Password must be at least 8 characters')

        if not data.get('agreementAccepted'):
            return err('You must accept the Partner Agreement to register')

        agreement_at = self._parse_agreement_datetime(data.get('agreementAcceptedAt'))

        # Check duplicate email
        existing = request.env['res.partner'].sudo().search([
            '|',
            ('company_email', '=', data['companyEmail']),
            ('email', '=', data['companyEmail']),
            ('hcp_is_partner_company', '=', True),
        ], limit=1)
        if existing:
            return err('A company with this email already exists')

        # Generate company sequence ID
        company_seq = request.env['ir.sequence'].sudo().next_by_code('hcp.company.sequence')

        company = request.env['res.partner'].sudo().create({
            'name': data['companyName'],
            'is_company': True,
            'hcp_is_partner_company': True,
            'company_id_seq': company_seq,
            'company_email': data['companyEmail'],
            'email': data['companyEmail'],
            'company_phone': data['companyPhone'],
            'phone': data['companyPhone'],
            'commercial_registration': data.get('commercialRegistration') or False,
            'cr_number': data.get('crNumber') or False,
            'vat_number': data.get('vatNumber') or False,
            'national_address': data.get('nationalAddress') or False,
            'owner_name': data['ownerName'],
            'owner_national_id': data['ownerNationalId'],
            'owner_mobile': data['ownerMobile'],
            'owner_email': data.get('ownerEmail') or False,
            'supplier_rank': 1,
            'partner_status': 'pending',
            # Partner Agreement acceptance — audit trail
            'agreement_accepted': True,
            'agreement_accepted_at': agreement_at,
            'agreement_version': data.get('agreementVersion') or False,
            'agreement_accepted_ip': client_ip(),
            # Documents (URLs provided after upload)
            'doc_cr_url': data.get('documents', {}).get('crUrl') or False,
            'doc_vat_url': data.get('documents', {}).get('vatUrl') or False,
            'doc_national_addr_url': data.get('documents', {}).get('nationalAddressUrl') or False,
            'doc_owner_id_url': data.get('documents', {}).get('ownerIdUrl') or False,
            'doc_logo_url': data.get('documents', {}).get('logoUrl') or False,
        })

        company.set_password(data['password'])

        # The pre-registration upload (/api/partner/auth/register/upload) stores
        # each document as a standalone ir.attachment (res_id=0) since the company
        # doesn't exist yet — now that it does, re-link them so they show up under
        # this record's Attachments and can be viewed/downloaded from there.
        for doc_url in (
            company.doc_cr_url, company.doc_vat_url, company.doc_national_addr_url,
            company.doc_owner_id_url, company.doc_logo_url,
        ):
            relink_attachment(request.env, doc_url, 'res.partner', company.id)

        return ok({
            'message': 'Registration submitted. Pending admin approval.',
            'companyId': company_seq,
            'status': 'pending',
            'agreementAccepted': True,
            'agreementAcceptedAt': agreement_at.isoformat() if agreement_at else None,
            'agreementVersion': data.get('agreementVersion') or None,
        })

    @staticmethod
    def _parse_agreement_datetime(raw):
        """Parse the app's ISO-8601 agreementAcceptedAt into naive UTC for storage."""
        from datetime import datetime, timezone
        if not raw:
            return datetime.now(timezone.utc).replace(tzinfo=None)
        try:
            dt = datetime.fromisoformat(str(raw).replace('Z', '+00:00'))
            if dt.tzinfo:
                dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
            return dt
        except Exception:
            return datetime.now(timezone.utc).replace(tzinfo=None)

    # ── POST /api/partner/auth/password/phone-hint ─────────────────────────────
    @http.route('/api/partner/auth/password/phone-hint', type='json', auth='none',
                methods=['POST'], csrf=False, cors='*')
    def phone_hint(self, **kw):
        """
        Item 3a: the app collects a Worker ID / company email but Firebase
        Phone Auth needs a phone number — this returns a masked hint (last
        4 digits only) so the user knows which number to enter.

        Unauthenticated + rate-limited. Always returns the same shape
        whether or not the account exists (a deterministic pseudo-hint
        derived from the identifier when it doesn't), so the response
        can't be used to enumerate accounts.
        """
        import hashlib

        data       = body()
        role       = (data.get('role') or '').strip()
        identifier = (data.get('identifier') or '').strip()

        if role not in ('worker', 'company') or not identifier:
            return err('role and identifier are required')

        if not check_rate_limit(f'phone_hint.{client_ip()}', limit=10, window_minutes=10):
            return err('Too many requests. Please try again later.')

        record = None
        if role == 'company':
            record = request.env['res.partner'].sudo().search([
                '|', ('company_email', '=', identifier), ('email', '=', identifier),
                ('hcp_is_partner_company', '=', True),
            ], limit=1)
        else:
            record = request.env['hcp.worker'].sudo().search([
                ('worker_id_seq', '=', identifier)
            ], limit=1)

        phone = None
        if record:
            phone = (record.company_phone or record.phone) if role == 'company' else record.phone

        digits = ''.join(ch for ch in (phone or '') if ch.isdigit())
        if digits:
            last4 = digits[-4:]
        else:
            # No account/phone on file — derive a deterministic pseudo hint
            # from the identifier so a miss looks identical to a hit.
            hex4  = hashlib.sha256(identifier.encode()).hexdigest()[:4]
            last4 = ''.join(str(int(c, 16) % 10) for c in hex4)

        return ok({'phoneHint': f'•••• {last4}'})

    # ── POST /api/partner/auth/password/reset ─────────────────────────────────
    @http.route('/api/partner/auth/password/reset', type='json', auth='none',
                methods=['POST'], csrf=False, cors='*')
    def password_reset(self, **kw):
        """
        Item 3b: password reset requires a verified Firebase Phone-Auth ID
        token — the app performs the SMS OTP flow client-side via Firebase,
        then sends the resulting ID token here. We verify it with the
        Firebase Admin SDK and confirm the verified phone number matches
        the account being reset, so a verified phone can only reset its
        own account — not any account.
        """
        data              = body()
        role              = data.get('role', '')
        identifier        = (data.get('identifier') or '').strip()
        new_password      = (data.get('newPassword') or '').strip()
        firebase_id_token = (data.get('firebaseIdToken') or '').strip()

        if not role or not identifier or not new_password or not firebase_id_token:
            return err('role, identifier, newPassword, and firebaseIdToken are required')

        if len(new_password) < 6:
            return err('New password must be at least 6 characters')

        if role == 'company':
            record = request.env['res.partner'].sudo().search([
                '|',
                ('company_email', '=', identifier),
                ('email', '=', identifier),
                ('hcp_is_partner_company', '=', True),
            ], limit=1)
            account_phone = (record.company_phone or record.phone) if record else None

        elif role == 'worker':
            record = request.env['hcp.worker'].sudo().search([
                ('worker_id_seq', '=', identifier)
            ], limit=1)
            account_phone = record.phone if record else None

        else:
            return err('role must be company or worker')

        if not record:
            return err('Account not found', 404)

        try:
            decoded = verify_firebase_token(firebase_id_token)
        except Exception as e:
            _logger.warning('[HCP Partner] Firebase token verification failed: %s', e)
            return err('Invalid or expired verification token')

        verified_phone = decoded.get('phone_number') or ''
        if not verified_phone or normalize_phone(verified_phone) != normalize_phone(account_phone):
            return err('Verified phone number does not match this account')

        record.set_password(new_password)
        return ok({'message': 'Password updated successfully'})

    # ── 1.4: POST /api/partner/auth/password/change — authenticated ───────────
    @http.route('/api/partner/auth/password/change', type='json', auth='none',
                methods=['POST'], csrf=False, cors='*')
    def password_change(self, **kw):
        """Authenticated password change — requires current password verification."""
        from .partner_base import require_partner_auth, decode_token
        auth = request.httprequest.headers.get('Authorization', '')
        if not auth.startswith('Bearer '):
            return {'success': False, 'message': 'Authorization token missing'}
        try:
            payload = decode_token(auth[7:].strip())
            role    = payload['role']
            pid     = int(payload['id'])
        except Exception as e:
            return {'success': False, 'message': f'Invalid token: {e}'}

        data             = body()
        current_password = (data.get('currentPassword') or '').strip()
        new_password     = (data.get('newPassword') or '').strip()

        if not current_password or not new_password:
            return err('currentPassword and newPassword are required')

        if role == 'company':
            record    = request.env['res.partner'].sudo().browse(pid)
            min_len   = 8
        elif role == 'worker':
            record    = request.env['hcp.worker'].sudo().browse(pid)
            min_len   = 6
        else:
            return err('Invalid role')

        if not record.exists():
            return err('Account not found', 404)

        if not record.verify_password(current_password):
            return err('Current password is incorrect', 400)

        if len(new_password) < min_len:
            return err(f'New password must be at least {min_len} characters', 400)

        record.set_password(new_password)
        return ok({'message': 'Password updated'})

    # ── Pre-registration upload — no token required ───────────────────────────
    @http.route('/api/partner/auth/register/upload', type='http', auth='none',
                methods=['POST'], csrf=False, cors='*')
    def registration_upload(self, **kw):
        """
        Unauthenticated upload for company registration documents.
        Used BEFORE login — during company registration flow.

        Accepted document types (enforced):
          cr, vat, national_address, owner_id, logo

        Returns a temporary URL the app passes in the
        POST /api/partner/auth/company/register body.

        Security:
        - Restricted to image/pdf MIME types only
        - Max 10MB per file
        - Stored as ir.attachment with public=True
        - No company record linked yet (res_id=0)
        """
        import base64 as b64
        import logging
        log = logging.getLogger(__name__)

        ALLOWED_TYPES  = ('image/jpeg', 'image/png', 'image/webp',
                          'application/pdf', 'image/jpg')
        ALLOWED_DOCS   = ('cr', 'vat', 'national_address', 'owner_id', 'logo')
        MAX_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

        content_type = request.httprequest.content_type or ''

        try:
            if 'multipart' in content_type:
                uploaded = request.httprequest.files.get('file')
                if not uploaded:
                    return request.make_json_response(
                        {'success': False, 'message': 'No file in request'}, status=400)

                doc_type  = (request.httprequest.form.get('docType') or '').strip().lower()
                filename  = uploaded.filename or 'document'
                mime_type = uploaded.content_type or 'application/octet-stream'
                # seek to start before reading to prevent truncation
                uploaded.stream.seek(0)
                raw_bytes = uploaded.stream.read()
            else:
                import json as jsonlib
                data      = jsonlib.loads(request.httprequest.data or '{}')
                params    = data.get('params', data)
                doc_type  = (params.get('docType') or '').strip().lower()
                filename  = params.get('filename', 'document.bin')
                mime_type = params.get('contentType', 'application/octet-stream')
                b64_data  = params.get('dataBase64', '')
                if not b64_data:
                    return request.make_json_response(
                        {'success': False, 'message': 'No file content provided'}, status=400)
                raw_bytes = b64.b64decode(b64_data)

            # Validate docType
            if doc_type and doc_type not in ALLOWED_DOCS:
                return request.make_json_response(
                    {'success': False,
                     'message': f'docType must be one of: {", ".join(ALLOWED_DOCS)}'},
                    status=400)

            # Validate MIME type
            if mime_type not in ALLOWED_TYPES:
                return request.make_json_response(
                    {'success': False,
                     'message': 'Only JPEG, PNG, WebP, and PDF files are allowed'},
                    status=400)

            # Validate file size
            if len(raw_bytes) > MAX_SIZE_BYTES:
                return request.make_json_response(
                    {'success': False, 'message': 'File exceeds 10 MB limit'},
                    status=400)

            file_b64 = b64.b64encode(raw_bytes).decode()

            # image_no_postprocess skips ir.attachment's image auto-resize
            # pipeline, which raises an uncaught Pillow OSError ("Truncated
            # File Read") for some valid image uploads — see /api/partner/uploads.
            attachment = request.env['ir.attachment'].sudo().with_context(
                image_no_postprocess=True
            ).create({
                'name': filename,
                'datas': file_b64,
                'mimetype': mime_type,
                'res_model': 'res.partner',
                'res_id': 0,  # not linked to a record yet
                'public': True,
                'description': f'pre-registration:{doc_type}',
            })

            base_url = request.env['ir.config_parameter'].sudo().get_param(
                'web.base.url', 'https://erp.hcare.plus'
            )
            url = f"{base_url}/web/content/{attachment.id}/{filename}"

            log.info('[HCP Upload] Pre-registration %s uploaded: %s', doc_type, filename)

            return request.make_json_response(ok({
                'url': url,
                'attachmentId': str(attachment.id),
                'docType': doc_type or None,
            }))

        except Exception as e:
            log.error('[HCP Pre-reg Upload] %s', e)
            return request.make_json_response(
                {'success': False, 'message': f'Upload failed: {str(e)}'}, status=500)
