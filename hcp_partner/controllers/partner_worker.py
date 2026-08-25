# -*- coding: utf-8 -*-
"""
partner_worker.py
-----------------
Worker profile, availability, services feed, device registration.
Items 1.3, 1.4, 4.3, 4.7, 4.8, 4.9
"""
from odoo import http, fields
from odoo.http import request
from .partner_base import ok, err, body, json_resp, require_worker, require_partner_auth
import logging

_logger = logging.getLogger(__name__)


def _resolve_category_ids(env, id_list, code_list):
    """
    Item 4.7: Accept both numeric IDs and string codes.
    Returns list of hcp.category record IDs.
    """
    result = set()
    Cat = env['hcp.category'].sudo()

    for cid in (id_list or []):
        try:
            result.add(int(cid))
        except (ValueError, TypeError):
            # Try as code string
            cat = Cat.search([('code', '=', str(cid))], limit=1)
            if cat:
                result.add(cat.id)

    for code in (code_list or []):
        cat = Cat.search([('code', '=ilike', str(code))], limit=1)
        if cat:
            result.add(cat.id)

    return list(result)


class HcpPartnerWorkerController(http.Controller):

    # ── GET /api/partner/workers/me ───────────────────────────────────────────
    @http.route('/api/partner/workers/me', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_worker
    def get_profile(self, **kw):
        worker = request.env['hcp.worker'].sudo().browse(request.partner_id)
        if not worker.exists():
            return json_resp(err('Worker not found', 404), status=404)
        return json_resp(ok({'worker': worker.to_dict()}))

    # ── 1.3: PATCH /api/partner/workers/me — update own profile ──────────────
    @http.route('/api/partner/workers/me', type='json', auth='none',
                methods=['PATCH'], csrf=False, cors='*')
    @require_worker
    def update_profile(self, **kw):
        data   = body()
        worker = request.env['hcp.worker'].sudo().browse(request.partner_id)
        if not worker.exists():
            return err('Worker not found', 404)

        vals = {}
        if 'phone' in data:
            vals['phone'] = data['phone']
        if 'email' in data:
            vals['email'] = data.get('email') or False
        if 'profilePhotoUrl' in data:
            vals['profile_photo_url'] = data.get('profilePhotoUrl') or False

        if vals:
            worker.write(vals)

        return ok({'worker': worker.to_dict()})

    # ── 1.4: POST /api/partner/auth/password/change — authenticated ───────────
    # (defined here, accessible to both roles via partner_auth.py import)

    # ── PATCH /api/partner/workers/me/availability ────────────────────────────
    @http.route('/api/partner/workers/me/availability', type='json', auth='none',
                methods=['PATCH'], csrf=False, cors='*')
    @require_worker
    def update_availability(self, **kw):
        data         = body()
        availability = data.get('availability', '').strip()

        if availability not in ('available', 'off_duty'):
            return err('availability must be available or off_duty')

        worker = request.env['hcp.worker'].sudo().browse(request.partner_id)
        if not worker.exists():
            return err('Worker not found', 404)

        can, reason = worker.can_set_availability(availability)
        if not can:
            return err(reason, 400)

        worker.write({'availability': availability})
        return ok({'availability': worker.availability})

    # ── GET /api/partner/workers/me/services ──────────────────────────────────
    @http.route('/api/partner/workers/me/services', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_worker
    def get_services(self, **kw):
        from datetime import timedelta
        worker = request.env['hcp.worker'].sudo().browse(request.partner_id)
        if not worker.exists():
            return json_resp(err('Worker not found', 404), status=404)

        now   = fields.Datetime.now()
        in_7  = now + timedelta(days=7)

        # FIX Bug-1 / Req-1.2: service_completed and qr_verified were missing.
        # Without them, a worker who progresses past service_started loses their
        # active job from the feed — if the app restarts they cannot close it.
        active_statuses = [
            'ready_to_start', 'on_the_way', 'reached',
            'service_started', 'service_completed', 'qr_verified',
        ]
        active = request.env['hcp.booking'].sudo().search([
            ('accepted_worker_id', '=', worker.id),
            ('partner_status', 'in', active_statuses),
            ('status', '!=', 'cancelled'),
        ], limit=1)

        upcoming = request.env['hcp.booking'].sudo().search([
            ('accepted_worker_id', '=', worker.id),
            ('partner_status', '=', 'scheduled'),
            ('scheduled_at', '>=', now.strftime('%Y-%m-%d %H:%M:%S')),
            ('scheduled_at', '<=', in_7.strftime('%Y-%m-%d %H:%M:%S')),
            ('status', '!=', 'cancelled'),
        ], order='scheduled_at asc')

        category_ids = worker.service_category_ids.ids
        raw_offers = request.env['hcp.booking'].sudo().search([
            ('partner_status', '=', 'offer_open'),
            ('service_id.category_id', 'in', category_ids),
            ('offer_rejected_worker_ids', 'not in', [worker.id]),
        ], order='create_date asc', limit=50)

        # A4: Filter out offers whose window [scheduled_at − 30min, service_end_time]
        # overlaps any booking this worker already holds. The app hides these too,
        # but filtering here keeps the feed clean and avoids the worker seeing
        # jobs they cannot accept.
        offers = []
        for offer in raw_offers:
            if offer._check_overlap(worker):
                continue   # would conflict — skip
            offers.append(offer)

        return json_resp(ok({
            'active': active.to_partner_dict() if active else None,
            'upcoming': [b.to_partner_dict() for b in upcoming],
            'offers': [b.to_partner_dict() for b in offers],
        }))

    # ── REQ-3.1: GET /api/partner/workers/me/history ──────────────────────────
    @http.route('/api/partner/workers/me/history', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_worker
    def get_history(self, **kw):
        """
        REQ-3.1: Completed-work history for the Service History screen.
        Returns closed (and qr_verified) jobs for the signed-in worker,
        newest first. Uses the same to_partner_dict() shape as the services feed.
        """
        params = request.httprequest.args
        page   = int(params.get('page', 1))
        limit  = int(params.get('limit', 20))

        worker = request.env['hcp.worker'].sudo().browse(request.partner_id)
        if not worker.exists():
            return json_resp(err('Worker not found', 404), status=404)

        domain = [
            ('accepted_worker_id', '=', worker.id),
            ('partner_status', 'in', ['closed', 'qr_verified']),
        ]

        total   = request.env['hcp.booking'].sudo().search_count(domain)
        history = request.env['hcp.booking'].sudo().search(
            domain,
            order='completed_at desc, create_date desc',
            limit=limit,
            offset=(page - 1) * limit,
        )

        return json_resp(ok({
            'history':    [b.to_partner_dict() for b in history],
            'pagination': {'page': page, 'limit': limit, 'total': total},
        }))

    # ── 4.7: GET /api/partner/categories ─────────────────────────────────────
    @http.route('/api/partner/categories', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_partner_auth
    def get_categories(self, **kw):
        """Both roles. Returns id + code + name for worker category assignment."""
        cats = request.env['hcp.category'].sudo().search(
            [('is_active', '=', True)], order='sort_order asc'
        )
        return json_resp(ok({
            'categories': [{
                'id': str(c.id),
                'code': c.code or '',
                'name': {'en': c.name_en or '', 'ar': c.name_ar or ''},
            } for c in cats]
        }))

    # ── 4.3: GET /api/partner/directions — Google Maps proxy ──────────────────
    @http.route('/api/partner/directions', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_partner_auth
    def get_directions(self, **kw):
        """
        Proxy to Google Directions API — Maps key stays server-side.
        Params: originLat, originLng, destLat, destLng
        """
        import requests as req_lib
        params = request.httprequest.args
        origin_lat = params.get('originLat')
        origin_lng = params.get('originLng')
        dest_lat   = params.get('destLat')
        dest_lng   = params.get('destLng')

        if not all([origin_lat, origin_lng, dest_lat, dest_lng]):
            return json_resp(err('originLat, originLng, destLat, destLng are required'), status=400)

        maps_key = request.env['ir.config_parameter'].sudo().get_param(
            'hcp.google_maps_key', ''
        )
        if not maps_key:
            return json_resp(err('Google Maps not configured on this server'), status=503)

        try:
            resp = req_lib.get(
                'https://maps.googleapis.com/maps/api/directions/json',
                params={
                    'origin':      f'{origin_lat},{origin_lng}',
                    'destination': f'{dest_lat},{dest_lng}',
                    'mode':        'driving',
                    'key':         maps_key,
                },
                timeout=10,
            )
            data = resp.json()
            route = data.get('routes', [{}])[0]
            leg   = (route.get('legs') or [{}])[0]
            return json_resp(ok({
                'distance': leg.get('distance', {}),
                'duration': leg.get('duration', {}),
                'polyline': route.get('overview_polyline', {}).get('points'),
                'status': data.get('status'),
            }))
        except Exception as e:
            _logger.error('[HCP Directions] %s', e)
            return json_resp(err('Directions service unavailable'), status=503)

    # ── 4.8: POST /api/partner/uploads — file upload ──────────────────────────
    @http.route('/api/partner/uploads', type='http', auth='none',
                methods=['POST'], csrf=False, cors='*')
    @require_partner_auth
    def upload_file(self, **kw):
        """
        Accepts multipart/form-data OR JSON base64.
        Stores as ir.attachment and returns a stable URL.
        """
        import base64 as b64

        role      = request.partner_role
        record_id = request.partner_id
        content_type = request.httprequest.content_type or ''

        try:
            if 'multipart' in content_type:
                # Multipart form upload
                # Item 4 FIX: seek to start before reading to prevent truncation
                uploaded = request.httprequest.files.get('file')
                if not uploaded:
                    return json_resp(err('No file in request'), status=400)
                filename  = uploaded.filename
                uploaded.stream.seek(0)
                raw_bytes    = uploaded.stream.read()
                file_content = b64.b64encode(raw_bytes).decode()
                mime_type    = uploaded.content_type or 'application/octet-stream'
            else:
                # JSON base64 upload
                import json
                data         = json.loads(request.httprequest.data or '{}')
                params       = data.get('params', data)
                filename     = params.get('filename', 'upload.bin')
                file_content = params.get('dataBase64', '')
                mime_type    = params.get('contentType', 'application/octet-stream')

            if not file_content:
                return json_resp(err('No file content provided'), status=400)

            # "Truncated File Read" is a Pillow/PIL OSError raised from
            # ir.attachment's built-in image auto-resize post-processing
            # (base.image_autoresize_max_px, base/models/ir_attachment.py
            # _postprocess_contents). That path runs for ANY image/* mimetype
            # regardless of type='binary' or a missing res_model/res_id — it
            # only catches UserError, so a genuinely truncated/corrupted
            # upload (flaky mobile connection) raises an uncaught OSError
            # that bubbles up as a 500 here. It also silently downscales and
            # recompresses every photo over 1920x1920, which we don't want
            # for service documentation photos. image_no_postprocess is
            # Odoo's own context flag to skip that pipeline entirely.
            attachment = request.env['ir.attachment'].sudo().with_context(
                image_no_postprocess=True
            ).create({
                'name':     filename,
                'datas':    file_content,
                'mimetype': mime_type,
                'type':     'binary',
                'public':   True,
                # No res_model / res_id — standalone attachment
            })

            # Build a stable, publicly accessible URL with access_token
            base_url = request.env['ir.config_parameter'].sudo().get_param(
                'web.base.url', 'https://erp.hcare.plus'
            )
            # Use download=True and unique=timestamp to prevent browser caching issues
            url = f"{base_url}/web/content/{attachment.id}?download=true"

            return json_resp(ok({'url': url, 'attachmentId': str(attachment.id)}))

        except Exception as e:
            _logger.error('[HCP Upload] %s', e, exc_info=True)
            return json_resp(err(f'Upload failed: {str(e)}'), status=500)

    # ── POST /api/partner/devices/register ────────────────────────────────────
    @http.route('/api/partner/devices/register', type='json', auth='none',
                methods=['POST'], csrf=False, cors='*')
    @require_partner_auth
    def register_device(self, **kw):
        data            = body()
        expo_push_token = (data.get('expoPushToken') or '').strip()
        platform        = data.get('platform', '').strip()
        role            = request.partner_role

        if not expo_push_token:
            return err('expoPushToken is required')
        if platform not in ('ios', 'android'):
            return err('platform must be ios or android')

        Device   = request.env['hcp.partner.device'].sudo()
        existing = Device.search([('expo_push_token', '=', expo_push_token)], limit=1)
        vals = {
            'expo_push_token': expo_push_token,
            'platform': platform,
            'role': role,
            'company_id': request.partner_id if role == 'company' else False,
            'worker_id':  request.partner_id if role == 'worker'  else False,
        }
        if existing:
            existing.write(vals)
        else:
            # auth='none' route carries no user, so odoo_company_id's default
            # (self.env.company) resolves to nothing — bind to the admin user
            # so the required field gets a real value (same as create_worker).
            admin = request.env.ref('base.user_admin')
            Device.with_user(admin).create(vals)

        return ok({'message': 'Device registered'})

    # ── POST /api/partner/devices/unregister ───────────────────────────────────
    @http.route('/api/partner/devices/unregister', type='json', auth='none',
                methods=['POST'], csrf=False, cors='*')
    @require_partner_auth
    def unregister_device(self, **kw):
        """
        Item 5: Remove a device push token on logout.
        The app calls this when the worker/company logs out so pushes stop arriving.
        Body: { "expoPushToken": "<token>" }
        """
        data            = body()
        expo_push_token = (data.get('expoPushToken') or '').strip()

        if not expo_push_token:
            return err('expoPushToken is required')

        Device   = request.env['hcp.partner.device'].sudo()
        existing = Device.search([('expo_push_token', '=', expo_push_token)], limit=1)

        if existing:
            existing.unlink()
            _logger.info('[HCP Device] Unregistered token for partner %s', request.partner_id)
            return ok({'message': 'Device unregistered'})
        else:
            # Token not found — treat as success (idempotent)
            return ok({'message': 'Device not found — nothing to unregister'})
