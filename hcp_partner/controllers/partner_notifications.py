# -*- coding: utf-8 -*-
"""
partner_notifications.py
-------------------------
GET   /api/partner/notifications
GET   /api/partner/notifications/unread-count
PATCH /api/partner/notifications/<id>/read
PATCH /api/partner/notifications/read-all
"""
from odoo import http
from odoo.http import request
from .partner_base import ok, err, body, json_resp, require_partner_auth
import logging

_logger = logging.getLogger(__name__)


class HcpPartnerNotificationController(http.Controller):

    def _get_domain(self):
        """Build domain for current user's notifications."""
        if request.partner_role == 'worker':
            return [('worker_id', '=', request.partner_id), ('role', '=', 'worker')]
        return [('company_id', '=', request.partner_id), ('role', '=', 'company')]

    # ── GET /api/partner/notifications ────────────────────────────────────────
    @http.route('/api/partner/notifications', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_partner_auth
    def list_notifications(self, **kw):
        params  = request.httprequest.args
        page    = int(params.get('page', 1))
        limit   = int(params.get('limit', 20))
        domain  = self._get_domain()
        Notif   = request.env['hcp.partner.notification'].sudo()
        total   = Notif.search_count(domain)
        records = Notif.search(domain, order='create_date desc',
                               limit=limit, offset=(page - 1) * limit)
        unread  = Notif.search_count(domain + [('is_read', '=', False)])
        return json_resp(ok({
            'notifications': [n.to_dict() for n in records],
            'pagination': {'page': page, 'limit': limit, 'total': total},
            'unreadCount': unread,
        }))

    # ── GET /api/partner/notifications/unread-count ───────────────────────────
    @http.route('/api/partner/notifications/unread-count', type='http',
                auth='none', methods=['GET'], csrf=False, cors='*')
    @require_partner_auth
    def unread_count(self, **kw):
        domain = self._get_domain() + [('is_read', '=', False)]
        count  = request.env['hcp.partner.notification'].sudo().search_count(domain)
        return json_resp(ok({'count': count}))

    # ── PATCH /api/partner/notifications/<id>/read ────────────────────────────
    @http.route('/api/partner/notifications/<int:notif_id>/read', type='json',
                auth='none', methods=['PATCH'], csrf=False, cors='*')
    @require_partner_auth
    def mark_read(self, notif_id, **kw):
        notif = request.env['hcp.partner.notification'].sudo().browse(notif_id)
        if not notif.exists():
            return err('Notification not found', 404)
        notif.write({'is_read': True})
        return ok({'message': 'Marked as read'})

    # ── PATCH /api/partner/notifications/read-all ─────────────────────────────
    @http.route('/api/partner/notifications/read-all', type='json',
                auth='none', methods=['PATCH'], csrf=False, cors='*')
    @require_partner_auth
    def read_all(self, **kw):
        domain = self._get_domain() + [('is_read', '=', False)]
        unread = request.env['hcp.partner.notification'].sudo().search(domain)
        if unread:
            unread.write({'is_read': True})
        return ok({'message': 'All notifications marked as read'})
