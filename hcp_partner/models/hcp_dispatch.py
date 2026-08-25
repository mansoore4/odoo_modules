# -*- coding: utf-8 -*-
import logging
from datetime import datetime, timedelta

from odoo import models, fields, api
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

# Minutes within which a booking is considered "immediate"
IMMEDIATE_WINDOW_MINUTES = 30   # travel buffer: job opens 30 min before slot start


class HcpBookingDispatch(models.Model):
    """
    Extends hcp.booking with partner-app dispatch fields and lifecycle.

    Full status flow (partner app):
    pending → assigned (open offer broadcast) →
      ready_to_start (immediate) OR scheduled (future) →
      on_the_way → reached → service_started →
      service_completed → qr_verified → closed
                        → cancelled (at any point before qr_verified)

    Odoo owns all business rules:
    - Atomic claim (DB-level lock prevents two workers accepting same job)
    - One active job per worker
    - No-overlap for scheduled bookings
    - Auto-promote scheduled → ready_to_start
    - Worker availability sync (busy on accept, available on close)
    """
    _inherit = 'hcp.booking'

    # ── Partner-app status (extends base status) ───────────────────────────────
    partner_status = fields.Selection([
        ('pending',           'Pending'),
        ('offer_open',        'Offer Open'),       # broadcast to workers
        ('scheduled',         'Scheduled'),         # future booking, accepted
        ('ready_to_start',    'Ready to Start'),    # immediate, accepted
        ('on_the_way',        'On The Way'),
        ('reached',           'Reached'),
        ('service_started',   'Service Started'),
        ('service_completed', 'Service Completed'),
        ('qr_verified',       'QR Verified'),
        ('closed',            'Closed'),
        ('cancelled',         'Cancelled'),
    ], string='Partner Status', default='pending', index=True, tracking=True)

    # ── Accepted worker ────────────────────────────────────────────────────────
    accepted_worker_id = fields.Many2one(
        'hcp.worker', string='Accepted Worker', ondelete='set null', index=True
    )

    # ── Partner company (the worker's employer) — for settlement/work history ──
    partner_company_id = fields.Many2one(
        'res.partner', string='Partner Company',
        related='accepted_worker_id.company_id', store=True, index=True,
    )

    # ── Settlement traceability ─────────────────────────────────────────────────
    settlement_ids = fields.Many2many(
        'hcp.settlement', 'hcp_settlement_booking_rel', 'booking_id', 'settlement_id',
        string='Settlements', copy=False,
    )
    is_settled = fields.Boolean(
        string='Settled', compute='_compute_is_settled', store=True, index=True,
        help='True once this booking has been included in a settlement '
             '(pending, processing, or paid) — it can no longer be picked '
             'into another settlement.'
    )
    settlement_reference = fields.Char(
        string='Settlement Reference', compute='_compute_is_settled', store=True
    )

    @api.depends('settlement_ids')
    def _compute_is_settled(self):
        for rec in self:
            settlement = rec.settlement_ids[:1]
            rec.is_settled = bool(settlement)
            rec.settlement_reference = settlement.reference or False

    def action_view_settlement(self):
        self.ensure_one()
        settlement = self.settlement_ids[:1]
        if not settlement:
            return False
        return {
            'type': 'ir.actions.act_window',
            'name': settlement.reference,
            'res_model': 'hcp.settlement',
            'view_mode': 'form',
            'res_id': settlement.id,
        }

    @api.constrains('settlement_ids')
    def _check_single_settlement(self):
        for rec in self:
            if len(rec.settlement_ids) > 1:
                raise ValidationError(
                    f'Booking {rec.booking_number} cannot be linked to more than '
                    f'one settlement (already in: '
                    f'{", ".join(rec.settlement_ids.mapped("reference"))}).'
                )

    # ── Scheduling ─────────────────────────────────────────────────────────────
    scheduled_at       = fields.Datetime(string='Scheduled At (Start)')
    estimated_duration = fields.Integer(
        string='Estimated Duration (min)', default=60
    )
    service_end_time   = fields.Datetime(
        string='Service End Time', compute='_compute_end_time', store=True
    )

    # ── ETA ────────────────────────────────────────────────────────────────────
    eta_minutes = fields.Integer(string='ETA (minutes)')
    eta_set_at  = fields.Datetime(string='ETA Set At')

    # ── Offer metadata ─────────────────────────────────────────────────────────
    offer_sent_at    = fields.Datetime(string='Offer Broadcast At')
    offer_timeout    = fields.Integer(
        string='Offer Timeout (seconds)', default=60,
        help='If no worker accepts within this window, Odoo re-broadcasts'
    )
    offer_rejected_worker_ids = fields.Many2many(
        'hcp.worker',
        'hcp_booking_rejected_workers_rel',
        'booking_id', 'worker_id',
        string='Workers Who Rejected'
    )

    @api.depends('scheduled_at', 'estimated_duration')
    def _compute_end_time(self):
        for rec in self:
            if rec.scheduled_at and rec.estimated_duration:
                rec.service_end_time = rec.scheduled_at + timedelta(
                    minutes=rec.estimated_duration
                )
            else:
                rec.service_end_time = False

    # ── Dispatch ───────────────────────────────────────────────────────────────

    def action_broadcast_offer(self):
        """
        Broadcast this booking as an open offer to eligible workers.
        Workers = active + available + service_category matches booking category.
        Called automatically from hcp_v3 action_broadcast().

        A1: Also populates scheduled_at from booking_date + time_slot start if
        not already set. This is the prerequisite for _is_immediate(),
        _check_overlap(), and _auto_promote_scheduled() to work correctly.
        """
        self.ensure_one()

        # A1: Derive scheduled_at from booking_date + time_slot start if missing.
        # time_slot format: "09:00-11:00" — we take the start (09:00).
        if not self.scheduled_at and self.booking_date:
            derived = self._derive_scheduled_at()
            if derived:
                self.with_context(
                    tracking_disable=True, mail_notrack=True
                ).write({'scheduled_at': derived})
                _logger.info(
                    '[Dispatch] Booking %s: scheduled_at set to %s from booking_date+time_slot',
                    self.booking_number, derived
                )

        category = self.service_id.category_id if self.service_id else None

        if not category:
            _logger.warning(
                '[Dispatch] Booking %s: service "%s" has no category_id — '
                'cannot match workers. Set category_id on the service in '
                'Home Care Plus → Catalog → Services.',
                self.booking_number,
                self.service_id.name_en if self.service_id else 'None'
            )
            return

        eligible_workers = self.env['hcp.worker'].search([
            ('is_active', '=', True),
            ('availability', '=', 'available'),
            ('service_category_ids', 'in', category.id),
            ('id', 'not in', self.offer_rejected_worker_ids.ids),
        ])

        if not eligible_workers:
            _logger.warning(
                '[Dispatch] No eligible workers for booking %s '
                '(category: %s / %s). '
                'Check workers have this category assigned and are available.',
                self.booking_number, category.code, category.name_en
            )
            # Still set offer_open so it can be picked up when a worker becomes available
            self.write({
                'partner_status': 'offer_open',
                'offer_sent_at': fields.Datetime.now(),
            })
            return

        self.write({
            'partner_status': 'offer_open',
            'offer_sent_at': fields.Datetime.now(),
        })

        # Push offer notification to each eligible worker's devices
        # item 4.5a: also persist notification record
        # item 4.5b: proper title + body
        # Reverse-geocode as a fallback when the customer app never sent
        # city/region — without this, area is always None and the push
        # falls back to "nearby" on every booking.
        self._ensure_geocoded()
        service_name = self.service_id.name_en or 'Service'
        # Item 2 FIX: Don't fall back to address_full which holds raw GPS coords.
        # Use address_city → address_region → generic "nearby" message.
        area       = self.address_city or self.address_region or None
        push_title = 'New Job Request'
        push_body  = f'New {service_name} request in {area}' if area else f'New {service_name} request nearby'
        notif_data   = {
            'bookingId': self.booking_number,
            'service': service_name,
            'address': self.address_full or '',
            'scheduledAt': self.scheduled_at.isoformat() if self.scheduled_at else None,
            'estimatedDuration': self.estimated_duration,
            'finalAmount': self.final_amount,
        }

        for worker in eligible_workers:
            # Persist notification record
            self.env['hcp.partner.notification'].sudo().create_for_worker(
                worker_id=worker.id,
                notif_type='new_request',
                title=push_title,
                message=push_body,
                data=notif_data,
            )
            # Send device push
            devices = self.env['hcp.partner.device'].search([
                ('worker_id', '=', worker.id),
            ])
            for device in devices:
                device.send_push({
                    'event': 'booking.offered',
                    'title': push_title,
                    'body': push_body,
                    'data': notif_data,
                })

        _logger.info(
            '[Dispatch] Offer broadcast to %d worker(s) for %s (category: %s)',
            len(eligible_workers), self.booking_number, category.name_en
        )

    def action_worker_accept(self, worker_id):
        """
        Atomic accept — first worker wins.
        Uses DB-level FOR UPDATE NOWAIT to prevent race condition.
        Returns dict with success/failure.
        """
        self.ensure_one()

        # Attempt DB lock — raises immediately if another transaction holds it
        try:
            self.env.cr.execute(
                'SELECT id FROM hcp_booking WHERE id = %s FOR UPDATE NOWAIT',
                (self.id,)
            )
        except Exception:
            return {
                'success': False,
                'message': 'This job was already taken.',
                'code': 409,
            }

        # Re-read status inside lock
        self.invalidate_recordset()
        if self.partner_status != 'offer_open':
            return {
                'success': False,
                'message': 'This job was already taken.',
                'code': 409,
            }

        worker = self.env['hcp.worker'].browse(worker_id)
        if not worker.exists() or not worker.is_active:
            return {'success': False, 'message': 'Worker not found or inactive', 'code': 400}

        # Fix Issue 3A: only block off_duty workers, NOT busy workers.
        # A busy worker can still accept a future scheduled booking that does
        # not overlap their current job. The immediate active-job check below
        # and _check_overlap() already prevent real double-booking.
        # The old guard (availability != 'available') permanently locked workers
        # whose availability was never reset after a failed close (Issue 1).
        if worker.availability == 'off_duty':
            return {'success': False, 'message': 'You are off duty', 'code': 400}

        # Overlap check
        is_immediate = self._is_immediate()
        if is_immediate:
            # REQ-1.4: for immediate bookings, reject if worker already has
            # any active non-closed job (covers Bug-1 statuses too)
            active_count = self.env['hcp.booking'].sudo().search_count([
                ('accepted_worker_id', '=', worker.id),
                ('partner_status', 'in', [
                    'ready_to_start', 'on_the_way', 'reached',
                    'service_started', 'service_completed', 'qr_verified',
                ]),
            ])
            if active_count:
                return {
                    'success': False,
                    'code': 409,
                    'message': 'Finish your current job before accepting a new one.',
                }
        else:
            overlap = self._check_overlap(worker)
            if overlap:
                return {
                    'success': False,
                    'message': f'Time overlaps with your booking {overlap.booking_number}',
                    'code': 400,
                }

        # Determine resulting status
        new_partner_status = 'ready_to_start' if is_immediate else 'scheduled'

        # Update booking
        self.write({
            'accepted_worker_id': worker.id,
            'technician_id': worker.technician_id.id if worker.technician_id else False,
            'partner_status': new_partner_status,
            'status': 'assigned',
        })

        # Set worker busy only for immediate bookings
        if is_immediate:
            worker.set_busy()

        _logger.info('[Dispatch] Booking %s accepted by worker %s (%s)',
                     self.booking_number, worker.worker_id_seq, new_partner_status)

        return {'success': True, 'booking': self.to_partner_dict()}

    def action_worker_reject(self, worker_id):
        """Worker dismisses offer — offer stays open for others."""
        self.ensure_one()
        worker = self.env['hcp.worker'].browse(worker_id)
        if worker.exists():
            self.write({
                'offer_rejected_worker_ids': [(4, worker.id)]
            })
        return {'success': True}

    def action_update_partner_status(self, worker_id, new_status):
        """
        Worker updates operational status through lifecycle.
        Validates transitions and enforces business rules.

        IMPORTANT: partner-API requests use auth='none' (JWT), so env.user is an
        empty recordset. Odoo's mail/chatter tracking calls ensure_one() on the
        user recordset and crashes with ValueError: Expected singleton: res.users().
        All writes here use tracking_disable=True to prevent this.
        """
        self.ensure_one()

        TRANSITIONS = {
            'ready_to_start':    ['on_the_way', 'cancelled'],
            'scheduled':         ['cancelled'],
            'on_the_way':        ['reached', 'cancelled'],
            'reached':           ['service_started', 'cancelled'],
            'service_started':   ['service_completed', 'cancelled'],
            'service_completed': ['qr_verified'],
            'qr_verified':       ['closed'],
        }

        allowed = TRANSITIONS.get(self.partner_status, [])
        if new_status not in allowed:
            return {
                'success': False,
                'message': f'Cannot move from {self.partner_status} to {new_status}. Allowed: {allowed}',
            }

        worker = self.env['hcp.worker'].browse(worker_id)
        if not worker.exists():
            return {'success': False, 'message': 'Worker not found'}
        if self.accepted_worker_id.id != worker_id:
            return {'success': False, 'message': 'You are not assigned to this booking'}

        # Context applied to ALL writes in this method — prevents mail tracking
        # from calling ensure_one() on an empty env.user (JWT / auth=none requests).
        no_track = {'tracking_disable': True, 'mail_notrack': True, 'mail_create_nosubscribe': True}

        update_vals = {'partner_status': new_status}

        # Fix Issue 2: write the Odoo base 'status' field for all intermediate
        # stages so the dispatch board stepper advances in real time.
        # Previously only 'closed'/'cancelled' wrote 'status'; middle stages
        # only called _dispatch_booking_update() which posts to Node.js but
        # never updated the Odoo field — stepper stayed stuck on "Assigned".
        base_map = {
            'on_the_way':        'on_the_way',
            'reached':           'on_the_way',
            'service_started':   'in_progress',
            'service_completed': 'completed',
            'closed':            'completed',
        }
        if new_status in base_map:
            update_vals['status'] = base_map[new_status]

        if new_status == 'closed':
            update_vals['completed_at'] = fields.Datetime.now()
            # Worker confirms cash collection before the app allows close, so
            # COD bookings are paid at this point even though no gateway ever
            # fires a webhook to mark them so. Leave online/prepaid bookings
            # untouched — their payment_status is driven by the gateway.
            if (self.payment_method or '').upper() == 'COD' and self.payment_status != 'paid':
                update_vals['payment_status'] = 'paid'
                update_vals['paid_at'] = fields.Datetime.now()
            # set_available() BEFORE write so worker is freed even if write
            # triggers other hooks. _create_invoice() moves AFTER write so a
            # billing failure cannot roll back the status commit.
            worker.with_context(**no_track).set_available()

        elif new_status == 'cancelled':
            update_vals['status'] = 'cancelled'
            if worker.availability == 'busy':
                worker.with_context(**no_track).set_available()

        elif new_status == 'qr_verified':
            update_vals['qr_verified'] = True
            update_vals['qr_token'] = False

        # Commit — tracking disabled to prevent res.users() singleton crash
        self.with_context(**no_track).write(update_vals)

        # Invoice creation AFTER write — billing failure cannot revert the close
        if new_status == 'closed':
            try:
                self.with_context(**no_track)._create_invoice()
            except Exception as e:
                _logger.exception(
                    '[Dispatch] Invoice creation failed for %s — booking still '
                    'closed, worker freed. Error: %s', self.booking_number, e
                )

        # Persist notifications for worker AND company on key events
        self._notify_partners_on_status(new_status, worker)

        # Dispatch Node.js webhook so the customer app also updates
        if new_status in base_map:
            self._dispatch_booking_update(
                booking_number=self.booking_number,
                status=base_map[new_status],
                technician_id=self.technician_id.id if self.technician_id else None,
            )

        return {'success': True, 'booking': self.to_partner_dict()}

    def write(self, vals):
        """
        Fix Issue 3B: Auto-reset worker availability to 'available' whenever
        a booking reaches a terminal state (completed/cancelled) via ANY path —
        not only the normal worker-close flow. This covers:
          - Admin cancels from Odoo backend
          - Booking deleted from Odoo backend
          - Failed close left worker busy with no active job
          - Any other path that bypasses action_update_partner_status()
        Without this, workers whose jobs ended via a non-standard path stayed
        'busy' forever and the accept guard (even the relaxed one) blocked them.
        """
        result = super().write(vals)
        new_status = vals.get('status') or vals.get('partner_status')
        if new_status in ('completed', 'cancelled', 'closed'):
            for rec in self:
                worker = rec.accepted_worker_id
                if not worker:
                    continue
                if worker.availability != 'busy':
                    continue
                # Check if the worker still has any other active (non-terminal) job
                active_elsewhere = self.env['hcp.booking'].sudo().search_count([
                    ('accepted_worker_id', '=', worker.id),
                    ('partner_status', 'in', [
                        'ready_to_start', 'on_the_way', 'reached',
                        'service_started', 'service_completed', 'qr_verified',
                    ]),
                    ('id', '!=', rec.id),
                ])
                if not active_elsewhere:
                    try:
                        with self.env.cr.savepoint():
                            worker.with_context(
                                tracking_disable=True,
                                mail_notrack=True,
                            ).set_available()
                        _logger.info(
                            '[Dispatch] Worker %s auto-reset to available after '
                            'booking %s reached terminal state (%s)',
                            worker.worker_id_seq, rec.booking_number, new_status
                        )
                    except Exception as e:
                        _logger.warning(
                            '[Dispatch] set_available() failed for worker %s '
                            'on booking %s: %s',
                            worker.worker_id_seq, rec.booking_number, e
                        )
        return result

    def _ensure_geocoded(self):
        """
        Fallback for when the customer app only sends GPS coordinates
        (address_latitude/address_longitude) and never populates
        address_city/address_region: reverse-geocode via the Google
        Geocoding API — same hcp.google_maps_key already used by the
        Directions proxy — and persist the result so this only runs once
        per booking.
        """
        self.ensure_one()
        if self.address_city or self.address_region:
            return
        if not self.address_latitude or not self.address_longitude:
            return

        maps_key = self.env['ir.config_parameter'].sudo().get_param('hcp.google_maps_key', '')
        if not maps_key:
            return

        try:
            import requests as req_lib
            resp = req_lib.get(
                'https://maps.googleapis.com/maps/api/geocode/json',
                params={
                    'latlng': f'{self.address_latitude},{self.address_longitude}',
                    'key': maps_key,
                },
                timeout=5,
            )
            data = resp.json()
            if data.get('status') != 'OK' or not data.get('results'):
                return

            city = region = None
            for comp in data['results'][0].get('address_components', []):
                types = comp.get('types', [])
                if not city and ('locality' in types or 'administrative_area_level_2' in types):
                    city = comp.get('long_name')
                if not region and 'administrative_area_level_1' in types:
                    region = comp.get('long_name')

            if city or region:
                self.with_context(tracking_disable=True, mail_notrack=True).write({
                    'address_city': city or False,
                    'address_region': region or False,
                })
        except Exception as e:
            _logger.warning(
                '[Dispatch] Reverse geocode failed for booking %s: %s',
                self.booking_number, e
            )

    def _compute_distance_km(self):
        """
        Item 4.9a: Straight-line Haversine distance from worker company
        base address to customer booking address.
        Returns float km or None if coordinates unavailable.
        """
        self.ensure_one()
        import math

        dest_lat = self.address_latitude
        dest_lng = self.address_longitude
        if not dest_lat or not dest_lng:
            return None

        # Use accepted worker's company address as origin
        worker  = self.accepted_worker_id
        company = worker.company_id if worker else None
        if not company:
            return None

        orig_lat = company.partner_latitude
        orig_lng = company.partner_longitude
        if not orig_lat or not orig_lng:
            return None

        # Haversine formula
        R   = 6371.0
        lat1, lon1, lat2, lon2 = map(math.radians, [orig_lat, orig_lng, dest_lat, dest_lng])
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a    = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
        c    = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        return round(R * c, 2)

    def _notify_partners_on_status(self, new_status, worker):
        """
        Item 4.5a+c: Persist notification records for worker and company
        on lifecycle events. Company receives notifications for key events.
        """
        self.ensure_one()
        Notif = self.env['hcp.partner.notification'].sudo()
        bn    = self.booking_number
        data  = {'bookingId': bn}  # item 2.2: booking_number for deep-link

        notif_map = {
            'on_the_way': {
                'worker': ('service_accepted',  'On The Way',         f'You are on the way for booking {bn}'),
                'company': ('service_accepted', 'Worker On The Way',  f'Worker {worker.name} is on the way for booking {bn}'),
            },
            'reached': {
                'worker':  ('service_accepted',  'Arrived',           f'You have arrived for booking {bn}'),
                'company': ('service_accepted',  'Worker Arrived',    f'Worker {worker.name} has arrived for booking {bn}'),
            },
            'service_started': {
                'worker':  ('service_accepted',  'Service Started',   f'Service started for booking {bn}'),
                'company': ('service_accepted',  'Service Started',   f'Worker {worker.name} started service for booking {bn}'),
            },
            'service_completed': {
                'worker':  ('service_accepted',  'Service Completed', f'Service completed for booking {bn}. Awaiting QR verification.'),
                'company': ('service_accepted',  'Service Completed', f'Worker {worker.name} completed service for booking {bn}'),
            },
            'closed': {
                'worker':  ('service_accepted',  'Job Closed',        f'Booking {bn} is closed. Payment will be processed.'),
                'company': ('payment_credited',  'Job Closed',        f'Booking {bn} completed by {worker.name}. Revenue will be settled.'),
            },
            'cancelled': {
                'worker':  ('service_cancelled', 'Booking Cancelled', f'Booking {bn} has been cancelled.'),
                'company': ('service_cancelled', 'Booking Cancelled', f'Booking {bn} was cancelled.'),
            },
        }

        if new_status not in notif_map:
            return

        events = notif_map[new_status]

        # Worker notification
        if worker and events.get('worker'):
            ntype, title, msg = events['worker']
            Notif.create_for_worker(worker.id, ntype, title, msg, data)
            # Push to worker devices
            for device in self.env['hcp.partner.device'].sudo().search([('worker_id', '=', worker.id)]):
                device.send_push({'event': f'booking.{new_status}', 'title': title, 'body': msg, 'data': data})

        # Company notification
        company = worker.company_id if worker else None
        if company and events.get('company'):
            ntype, title, msg = events['company']
            Notif.create_for_company(company.id, ntype, title, msg, data)
            # Push to company devices
            for device in self.env['hcp.partner.device'].sudo().search([('company_id', '=', company.id)]):
                device.send_push({'event': f'booking.{new_status}', 'title': title, 'body': msg, 'data': data})

    def action_set_eta(self, worker_id, eta_minutes):
        """Worker sets ETA when marking on_the_way."""
        self.ensure_one()
        if self.accepted_worker_id.id != worker_id:
            return {'success': False, 'message': 'Not your booking'}
        self.write({
            'eta_minutes': eta_minutes,
            'eta_set_at': fields.Datetime.now(),
        })
        return {'success': True, 'etaMinutes': eta_minutes}

    def action_verify_qr_partner(self, worker_id, qr_token):
        """
        Partner app QR verification.
        Worker scans customer QR → validates token → moves to qr_verified.
        """
        self.ensure_one()
        if self.accepted_worker_id.id != worker_id:
            return {'success': False, 'message': 'Not your booking'}
        if self.qr_verified:
            return {'success': False, 'message': 'QR already used'}
        if self.qr_token != qr_token:
            return {'success': False, 'message': 'Invalid QR token'}

        return self.action_update_partner_status(worker_id, 'qr_verified')

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _derive_scheduled_at(self):
        """
        Safety-net fallback: derive scheduled_at from booking_date + time_slot
        when scheduled_at was not set at booking creation.

        Handles both 24-hour ("09:00 - 11:00") and 12-hour ("1:00 PM - 2:00 PM") formats.
        time_slot is the Saudi-local (Asia/Riyadh, UTC+3, no DST) wall-clock
        slot; the result is converted to UTC before being returned, since
        scheduled_at is stored as UTC.
        Called only when self.scheduled_at is null (guarded by caller).
        """
        self.ensure_one()
        try:
            slot = (self.time_slot or '').strip()
            base = self.booking_date
            if isinstance(base, str):
                from datetime import datetime as _dt
                base = _dt.fromisoformat(base)

            if not slot or '-' not in slot:
                return base

            start_str = slot.split('-')[0].strip()
            upper = start_str.upper()
            if 'AM' in upper or 'PM' in upper:
                is_pm = 'PM' in upper
                clean = upper.replace('AM', '').replace('PM', '').strip()
                h_str, m_str = clean.split(':')
                h, m = int(h_str), int(m_str)
                if is_pm and h != 12:
                    h += 12
                elif not is_pm and h == 12:
                    h = 0
            else:
                h_str, m_str = start_str.split(':')
                h, m = int(h_str), int(m_str)

            local_dt = base.replace(hour=h, minute=m, second=0, microsecond=0)
            return local_dt - timedelta(hours=3)
        except Exception as e:
            _logger.warning(
                '[Dispatch] _derive_scheduled_at failed for booking %s '
                '(time_slot=%s): %s — using booking_date',
                self.booking_number, self.time_slot, e
            )
            return self.booking_date

    def _is_immediate(self):
        """True if booking is within the immediate window."""
        self.ensure_one()
        if not self.scheduled_at:
            return True
        window = timedelta(minutes=IMMEDIATE_WINDOW_MINUTES)
        return self.scheduled_at <= fields.Datetime.now() + window

    def _check_overlap(self, worker):
        """
        Check if this booking's slot overlaps with any of the worker's
        existing scheduled/active bookings.

        A3: Each booking occupies [scheduled_at − TRAVEL_BUFFER, service_end_time].
        The 30-min buffer accounts for travel time so two consecutive jobs with
        only 20 minutes between them are correctly detected as conflicting.
        Returns the conflicting booking or False.
        """
        if not self.scheduled_at or not self.service_end_time:
            return False

        buffer = timedelta(minutes=IMMEDIATE_WINDOW_MINUTES)  # 30 min
        self_start = self.scheduled_at - buffer

        existing = self.search([
            ('accepted_worker_id', '=', worker.id),
            ('partner_status', 'in', ['scheduled', 'ready_to_start', 'on_the_way',
                                      'reached', 'service_started']),
            ('id', '!=', self.id),
        ])
        for b in existing:
            if not b.scheduled_at or not b.service_end_time:
                continue
            b_start = b.scheduled_at - buffer
            # Overlap: [b_start, b_end) intersects [self_start, self_end)
            if b_start < self.service_end_time and b.service_end_time > self_start:
                return b
        return False

    def _auto_promote_scheduled(self):
        """
        Called by a scheduled action (cron).
        Promotes scheduled → ready_to_start when now >= scheduledAt − window.
        """
        window = timedelta(minutes=IMMEDIATE_WINDOW_MINUTES)
        now = fields.Datetime.now()
        to_promote = self.search([
            ('partner_status', '=', 'scheduled'),
            ('scheduled_at', '<=', fields.Datetime.to_string(now + window)),
        ])
        for booking in to_promote:
            worker = booking.accepted_worker_id
            if not worker:
                continue

            # REQ-3.2: skip promotion if the worker still has a live job running
            active_conflict = self.search_count([
                ('accepted_worker_id', '=', worker.id),
                ('partner_status', 'in', [
                    'ready_to_start', 'on_the_way', 'reached',
                    'service_started', 'service_completed', 'qr_verified',
                ]),
                ('id', '!=', booking.id),
            ])
            if active_conflict:
                _logger.warning(
                    '[Dispatch] Skipping auto-promote for %s — worker %s '
                    'still has an active job running.',
                    booking.booking_number, worker.worker_id_seq
                )
                continue

            booking.write({'partner_status': 'ready_to_start'})
            worker.set_busy()
            # Push notification
            devices = self.env['hcp.partner.device'].search([
                ('worker_id', '=', worker.id)
            ])
            for device in devices:
                device.send_push({
                    'event': 'booking.ready_to_start',
                    'title': 'Service Ready to Begin',
                    'body': f'Your scheduled service {booking.booking_number} is ready to start.',
                    'data': {'bookingId': booking.booking_number},
                })
            _logger.info('[Dispatch] Auto-promoted %s to ready_to_start', booking.booking_number)

    # ── Serialization ──────────────────────────────────────────────────────────

    def to_partner_dict(self):
        """Full booking dict for partner app consumption."""
        self.ensure_one()
        worker = self.accepted_worker_id

        # item 4.1: addOns with name + price — use snapshot JSON if available
        import json as _json
        addons_data = []
        if self.snapshot_addons_json:
            try:
                snapped = _json.loads(self.snapshot_addons_json)
                addons_data = [{
                    'id':    a.get('id'),
                    'name':  {'en': a.get('nameEn', ''), 'ar': a.get('nameAr', '')},
                    'price': a.get('price', 0),
                } for a in snapped]
            except Exception:
                pass
        if not addons_data:
            for a in self.addon_ids:
                addons_data.append({
                    'id': str(a.id),
                    'name': {'en': a.name_en or '', 'ar': a.name_ar or a.name_en or ''},
                    'price': a.price,
                })

        # item 2.3: categoryCode on service; use snapshot name if available
        service_data = None
        if self.service_id or self.snapshot_service_name:
            cat = self.service_id.category_id if self.service_id else None
            service_data = {
                'id': str(self.service_id.id) if self.service_id else None,
                'name': {
                    'en': self.snapshot_service_name or (self.service_id.name_en if self.service_id else ''),
                    'ar': self.snapshot_service_name_ar or (self.service_id.name_ar if self.service_id else ''),
                },
                'categoryCode': cat.code if cat else None,
                'categoryName': {
                    'en': cat.name_en if cat else '',
                    'ar': cat.name_ar if cat else '',
                },
            }

        # REQ-1.1: scheduled_at — use explicit field if set, else fall back to
        # booking_date (the customer's requested date from hcp_v3).
        # This fixes "scheduledAt = null" until hcp_v3 controller is updated
        # to explicitly set scheduled_at from booking_date + time_slot start.
        scheduled_at = self.scheduled_at or self.booking_date

        return {
            'id': str(self.id),
            # item 2.2: use booking_number not numeric id for deep-links
            'bookingId': self.booking_number,
            'bookingNumber': self.booking_number,
            'status': self.partner_status,
            'service': service_data,
            'customer': {
                'id': str(self.customer_id.id),
                # Snapshot contact — immutable, captured at booking creation time
                'name':  self.booking_contact_name  or self.customer_id.name,
                'phone': self.booking_contact_phone or self.customer_id.phone or '',
            } if self.customer_id else None,
            'address': {
                'label':       self.address_label or None,
                'fullAddress': self.address_full or None,
                # REQ-2.1: these fields are set by hcp_v3 controller at creation;
                # non-null here means distanceKm auto-computes in _compute_distance_km
                'latitude':  self.address_latitude  or None,
                'longitude': self.address_longitude or None,
            },
            # item 4.1: add-ons (snapshot-backed)
            'addOns': addons_data,
            # REQ-1.1: scheduled_at falls back to booking_date when not explicitly set
            'scheduledAt':       scheduled_at.isoformat() if scheduled_at else None,
            'timeSlot':          self.time_slot or None,
            'serviceEndTime':    self.service_end_time.isoformat() if self.service_end_time else None,
            'estimatedDuration': self.estimated_duration,
            'etaMinutes':        self.eta_minutes or None,
            'assignedWorker':    worker.to_dict() if worker else None,
            'finalAmount':       self.final_amount,
            # settlement traceability
            'isSettled':          self.is_settled,
            'settlementReference': self.settlement_reference or None,
            # item 4.2: payment fields
            'paymentMethod': self.payment_method,
            'paymentStatus': self.payment_status,
            'qrVerified':    self.qr_verified,
            'completedAt':   self.completed_at.isoformat() if self.completed_at else None,
            # item 4.9a: straight-line distance in km
            'distanceKm': self._compute_distance_km(),
            'createdAt':  self.create_date.isoformat() if self.create_date else None,
        }
