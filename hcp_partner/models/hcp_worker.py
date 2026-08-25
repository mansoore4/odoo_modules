# -*- coding: utf-8 -*-
import hashlib
import secrets
import string
import random
import logging

from odoo import models, fields, api
from odoo.exceptions import ValidationError, UserError

_logger = logging.getLogger(__name__)


class HcpWorker(models.Model):
    """
    Field worker for the Partner App.
    Separate model from hcp.technician — richer profile for partner app.
    Links to hcp.technician for booking dispatch compatibility.
    """
    _name = 'hcp.worker'
    _description = 'HCP Partner Worker'
    _order = 'name asc'
    _rec_name = 'name'

    # ── Identity ───────────────────────────────────────────────────────────────
    worker_id_seq = fields.Char(
        string='Worker ID', readonly=True, copy=False, index=True,
        help='Auto-generated e.g. HCW-1001'
    )
    name          = fields.Char(string='Full Name', required=True)
    profile_photo_url = fields.Char(string='Profile Photo URL')

    # ── Company link ───────────────────────────────────────────────────────────
    company_id = fields.Many2one(
        'res.partner', string='Company', required=True,
        domain="[('hcp_is_partner_company','=',True)]",
        ondelete='restrict', index=True
    )

    # ── Multi-company (Odoo company, distinct from the partner company above) ──
    odoo_company_id = fields.Many2one(
        'res.company', string='Operating Company', required=True, index=True,
        default=lambda self: self.env.company,
    )

    # ── Contact ────────────────────────────────────────────────────────────────
    phone  = fields.Char(string='Phone', required=True)
    email  = fields.Char(string='Email')

    # ── Service categories ─────────────────────────────────────────────────────
    service_category_ids = fields.Many2many(
        'hcp.category',
        'hcp_worker_category_rel',
        'worker_id', 'category_id',
        string='Service Categories'
    )

    # ── Documents ──────────────────────────────────────────────────────────────
    iqama_number      = fields.Char(string='Iqama No.')
    iqama_expiry      = fields.Date(string='Iqama Expiry')
    iqama_copy_url    = fields.Char(string='Iqama Copy URL')
    passport_number   = fields.Char(string='Passport No.')
    passport_expiry   = fields.Date(string='Passport Expiry')
    passport_copy_url = fields.Char(string='Passport Copy URL')

    # ── B1: Personal & employment fields ───────────────────────────────────────
    date_of_birth    = fields.Date(string='Date of Birth')
    nationality      = fields.Char(string='Nationality')
    address          = fields.Char(string='Address')
    services_offered = fields.Text(string='Services Offered')
    experience_years = fields.Integer(string='Experience (years)', default=0)
    joining_date     = fields.Date(string='Joining Date')

    # ── Availability ───────────────────────────────────────────────────────────
    availability = fields.Selection([
        ('available', 'Available'),
        ('busy',      'Busy'),       # set by Odoo on accept; cleared on close
        ('off_duty',  'Off Duty'),   # set by worker
    ], string='Availability', default='available', index=True, tracking=True)

    is_active = fields.Boolean(string='Active', default=True, index=True)

    # ── Credentials ────────────────────────────────────────────────────────────
    worker_password_hash = fields.Char(string='Password Hash', copy=False)

    # ── Link to hcp.technician for dispatch ────────────────────────────────────
    technician_id = fields.Many2one(
        'hcp.technician', string='Linked Technician',
        help='Auto-created; used by booking dispatch in hcp_v3',
        ondelete='set null'
    )

    # ── Active bookings ────────────────────────────────────────────────────────
    active_booking_id = fields.Many2one(
        'hcp.booking', string='Current Active Booking',
        compute='_compute_active_booking', store=False
    )

    _sql_constraints = [
        ('worker_id_unique', 'UNIQUE(worker_id_seq)', 'Worker ID must be unique.'),
    ]

    def _compute_active_booking(self):
        for rec in self:
            booking = self.env['hcp.booking'].search([
                ('technician_id.name', '=', rec.name),
                ('status', 'in', ['assigned', 'on_the_way', 'in_progress',
                                  'reached', 'service_started']),
            ], limit=1)
            rec.active_booking_id = booking.id if booking else False

    # ── Password helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _hash_password(password):
        salt = secrets.token_hex(16)
        h = hashlib.sha256(f'{salt}{password}'.encode()).hexdigest()
        return f'{salt}:{h}'

    @staticmethod
    def _generate_password(length=8):
        chars = string.ascii_uppercase + string.digits
        return ''.join(random.choices(chars, k=length))

    def verify_password(self, password):
        self.ensure_one()
        if not self.worker_password_hash:
            return False
        try:
            salt, h = self.worker_password_hash.split(':', 1)
            return h == hashlib.sha256(f'{salt}{password}'.encode()).hexdigest()
        except Exception:
            return False

    def set_password(self, password):
        self.ensure_one()
        if len(password) < 6:
            raise ValidationError('Password must be at least 6 characters.')
        self.write({'worker_password_hash': self._hash_password(password)})

    # ── Create — auto-generate Worker ID + password + linked technician ────────

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('worker_id_seq'):
                vals['worker_id_seq'] = self.env['ir.sequence'].next_by_code(
                    'hcp.worker.sequence'
                )
        records = super().create(vals_list)
        for rec in records:
            # Auto-create linked hcp.technician for dispatch compatibility
            if not rec.technician_id:
                tech = self.env['hcp.technician'].create({
                    'name': rec.name,
                    'phone': rec.phone,
                    'specialization': ', '.join(
                        rec.service_category_ids.mapped('name_en')
                    ) or False,
                    'is_available': rec.availability == 'available',
                })
                rec.write({'technician_id': tech.id})
        return records

    def write(self, vals):
        res = super().write(vals)
        # Sync availability to linked hcp.technician
        if 'availability' in vals:
            for rec in self:
                if rec.technician_id:
                    rec.technician_id.write({
                        'is_available': vals['availability'] == 'available'
                    })
        # Sync active status
        if 'is_active' in vals:
            for rec in self:
                if rec.technician_id:
                    rec.technician_id.write({
                        'is_available': vals['is_active'] and rec.availability == 'available'
                    })
        return res

    # ── Business rules ─────────────────────────────────────────────────────────

    def set_busy(self):
        """Called by Odoo when worker accepts a job."""
        self.ensure_one()
        if self.availability == 'off_duty':
            raise UserError('Worker is off duty.')
        self.write({'availability': 'busy'})

    def set_available(self):
        """Called by Odoo when a job is closed/completed."""
        self.ensure_one()
        self.write({'availability': 'available'})

    def can_set_availability(self, new_availability):
        """
        Workers can only change between available ↔ off_duty while free.
        'busy' is set automatically by Odoo.
        """
        self.ensure_one()
        if new_availability == 'busy':
            return False, 'Busy status is set automatically by the system.'
        if self.availability == 'busy':
            return False, 'Cannot change availability while you have an active job.'
        return True, None

    # ── Serialization ──────────────────────────────────────────────────────────

    def to_dict(self):
        self.ensure_one()
        # Worker performance metrics (item 4.9b)
        completed = self.env['hcp.booking'].search_count([
            ('accepted_worker_id', '=', self.id),
            ('partner_status', '=', 'closed'),
        ])
        ongoing = self.env['hcp.booking'].search_count([
            ('accepted_worker_id', '=', self.id),
            ('partner_status', 'in', ['ready_to_start', 'on_the_way', 'reached',
                                       'service_started']),
        ])
        return {
            'id': str(self.id),
            'workerId': self.worker_id_seq or str(self.id),
            'name': self.name,
            'phone': self.phone,
            'email': self.email or None,
            'companyId': str(self.company_id.id) if self.company_id else None,
            'companyName': self.company_id.name if self.company_id else None,
            # item 4.7: include categoryCode for stable round-trip
            'serviceCategories': [
                {
                    'id': str(c.id),
                    'code': c.code or '',
                    'name': {'en': c.name_en, 'ar': c.name_ar},
                }
                for c in self.service_category_ids
            ],
            'availability': self.availability,
            'isActive': self.is_active,
            'profilePhoto': self.profile_photo_url or None,
            'identity': {
                'iqamaNumber': self.iqama_number or None,
                'iqamaExpiry': self.iqama_expiry.isoformat() if self.iqama_expiry else None,
                'iqamaCopyUrl': self.iqama_copy_url or None,
                'passportNumber': self.passport_number or None,
                'passportExpiry': self.passport_expiry.isoformat() if self.passport_expiry else None,
                'passportCopyUrl': self.passport_copy_url or None,
            },
            # item 4.9b: performance metrics
            'completedServices': completed,
            'ongoingServices': ongoing,
            'onTimeRate': None,  # placeholder — needs timeslot tracking data
            'rating': self.technician_id.rating if self.technician_id else 0.0,
            # B3: Personal & employment fields
            'dateOfBirth':     str(self.date_of_birth) if self.date_of_birth else None,
            'nationality':     self.nationality or None,
            'address':         self.address or None,
            'servicesOffered': self.services_offered or None,
            'experienceYears': self.experience_years or 0,
            'joiningDate':     str(self.joining_date) if self.joining_date else None,
        }

    # ── Document View / Download ───────────────────────────────────────────────
    # doc fields hold a /web/content/<attachment_id>/<filename> URL built on
    # upload by the partner controllers. The same URL serves the file inline,
    # or as a download when download=true is appended — that flag is the only
    # difference between the two buttons. The field name arrives via the
    # button's context, so one pair of methods covers every document field.

    def _hcp_document_url(self, download=False):
        self.ensure_one()
        field_name = self.env.context.get('doc_field')
        if not field_name or field_name not in self._fields:
            raise UserError('No document field was specified on this button.')
        url = self[field_name]
        if not url:
            raise UserError('No document has been uploaded yet.')
        if download:
            url += ('&' if '?' in url else '?') + 'download=true'
        return url

    def action_view_document(self):
        """Open the document in a new browser tab."""
        return {
            'type': 'ir.actions.act_url',
            'url': self._hcp_document_url(),
            'target': 'new',
        }

    def action_download_document(self):
        """Force a file download, staying on the current form."""
        return {
            'type': 'ir.actions.act_url',
            'url': self._hcp_document_url(download=True),
            'target': 'self',
        }
