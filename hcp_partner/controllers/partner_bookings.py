# -*- coding: utf-8 -*-
"""
partner_bookings.py
-------------------
GET  /api/partner/bookings/<id>        — booking detail
POST /api/partner/bookings/<id>/accept — worker accepts offer (atomic)
POST /api/partner/bookings/<id>/reject — worker rejects offer
PATCH /api/partner/bookings/<id>/status — lifecycle update
POST /api/partner/bookings/<id>/eta    — set ETA
POST /api/partner/bookings/<id>/verify-qr — QR scan
"""
from odoo import http
from odoo.http import request
from .partner_base import ok, err, body, json_resp, require_worker, require_partner_auth
import logging

_logger = logging.getLogger(__name__)


class HcpPartnerBookingController(http.Controller):

    # ── GET /api/partner/bookings/<id> ────────────────────────────────────────
    @http.route('/api/partner/bookings/<string:booking_ref>', type='http',
                auth='none', methods=['GET'], csrf=False, cors='*')
    @require_partner_auth
    def get_booking(self, booking_ref, **kw):
        booking = request.env['hcp.booking'].sudo().search([
            ('booking_number', '=', booking_ref)
        ], limit=1)
        if not booking:
            return json_resp(err('Booking not found', 404), status=404)

        # Workers can only see their own bookings
        if request.partner_role == 'worker':
            if booking.accepted_worker_id.id != request.partner_id and \
               booking.partner_status != 'offer_open':
                return json_resp(err('Forbidden', 403), status=403)

        # Companies can only see bookings for their workers
        if request.partner_role == 'company':
            workers = request.env['hcp.worker'].sudo().search([
                ('company_id', '=', request.partner_id)
            ])
            if booking.accepted_worker_id not in workers and \
               booking.partner_status != 'offer_open':
                return json_resp(err('Forbidden', 403), status=403)

        return json_resp(ok({'booking': booking.to_partner_dict()}))

    # ── POST /api/partner/bookings/<id>/accept ────────────────────────────────
    @http.route('/api/partner/bookings/<int:booking_id>/accept', type='json',
                auth='none', methods=['POST'], csrf=False, cors='*')
    @require_worker
    def accept_booking(self, booking_id, **kw):
        data = body()
        booking = request.env['hcp.booking'].sudo().browse(booking_id)
        if not booking.exists():
            return err('Booking not found', 404)

        # Pass estimated duration if provided
        if data.get('estimatedDuration'):
            booking.write({'estimated_duration': int(data['estimatedDuration'])})

        result = booking.action_worker_accept(request.partner_id)

        if not result['success']:
            # Return 409 for race condition
            code = result.get('code', 400)
            return err(result['message'], code)

        return ok({'booking': result['booking']})

    # ── POST /api/partner/bookings/<id>/reject ────────────────────────────────
    @http.route('/api/partner/bookings/<int:booking_id>/reject', type='json',
                auth='none', methods=['POST'], csrf=False, cors='*')
    @require_worker
    def reject_booking(self, booking_id, **kw):
        booking = request.env['hcp.booking'].sudo().browse(booking_id)
        if not booking.exists():
            return err('Booking not found', 404)

        result = booking.action_worker_reject(request.partner_id)
        return ok({'message': 'Offer rejected'})

    # ── PATCH /api/partner/bookings/<id>/status ───────────────────────────────
    @http.route('/api/partner/bookings/<int:booking_id>/status', type='json',
                auth='none', methods=['PATCH'], csrf=False, cors='*')
    @require_worker
    def update_status(self, booking_id, **kw):
        data       = body()
        new_status = (data.get('status') or '').strip()
        if not new_status:
            return err('status is required')

        booking = request.env['hcp.booking'].sudo().browse(booking_id)
        if not booking.exists():
            return err('Booking not found', 404)

        result = booking.action_update_partner_status(request.partner_id, new_status)
        if not result['success']:
            return err(result['message'])
        return ok({'booking': result['booking']})

    # ── POST /api/partner/bookings/<id>/eta ───────────────────────────────────
    @http.route('/api/partner/bookings/<int:booking_id>/eta', type='json',
                auth='none', methods=['POST'], csrf=False, cors='*')
    @require_worker
    def set_eta(self, booking_id, **kw):
        data        = body()
        eta_minutes = data.get('etaMinutes')
        if eta_minutes is None:
            return err('etaMinutes is required')

        booking = request.env['hcp.booking'].sudo().browse(booking_id)
        if not booking.exists():
            return err('Booking not found', 404)

        result = booking.action_set_eta(request.partner_id, int(eta_minutes))
        if not result['success']:
            return err(result['message'])
        return ok({'etaMinutes': result['etaMinutes']})

    # ── POST /api/partner/bookings/<id>/verify-qr ─────────────────────────────
    @http.route('/api/partner/bookings/<int:booking_id>/verify-qr', type='json',
                auth='none', methods=['POST'], csrf=False, cors='*')
    @require_worker
    def verify_qr(self, booking_id, **kw):
        data      = body()
        qr_token  = (data.get('token') or '').strip()
        if not qr_token:
            return err('token is required')

        booking = request.env['hcp.booking'].sudo().browse(booking_id)
        if not booking.exists():
            return err('Booking not found', 404)

        result = booking.action_verify_qr_partner(request.partner_id, qr_token)
        if not result['success']:
            return err(result['message'])

        return ok({
            'bookingId': booking.booking_number,
            'status': 'qr_verified',
        })
