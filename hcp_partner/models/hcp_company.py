# -*- coding: utf-8 -*-
import hashlib
import secrets
import logging

from odoo import models, fields, api
from odoo.exceptions import ValidationError, UserError

_logger = logging.getLogger(__name__)


class HcpCompany(models.Model):
    """
    Service contractor company for the Partner App.
    Extends res.partner (is_company=True) with partner-app-specific fields.
    """
    _inherit = 'res.partner'

    # ── Partner App identity ───────────────────────────────────────────────────
    hcp_is_partner_company = fields.Boolean(
        string='HCare Partner Company', default=False, index=True
    )
    company_id_seq = fields.Char(
        string='Company ID', readonly=True, copy=False,
        help='Auto-generated e.g. CO-1001'
    )

    # ── Registration fields ────────────────────────────────────────────────────
    commercial_registration = fields.Char(string='Commercial Registration No.')
    cr_number               = fields.Char(string='CR Number')
    vat_number              = fields.Char(string='VAT Number')
    national_address        = fields.Char(string='National Address')
    company_email           = fields.Char(string='Company Email')
    company_phone           = fields.Char(string='Company Phone')

    # ── Owner details ──────────────────────────────────────────────────────────
    owner_name        = fields.Char(string='Owner Name')
    owner_national_id = fields.Char(string='Owner National ID / Iqama')
    owner_mobile      = fields.Char(string='Owner Mobile')
    owner_email       = fields.Char(string='Owner Email')

    # ── Documents ──────────────────────────────────────────────────────────────
    doc_cr_url             = fields.Char(string='CR Document URL')
    doc_vat_url            = fields.Char(string='VAT Document URL')
    doc_national_addr_url  = fields.Char(string='National Address Document URL')
    doc_owner_id_url       = fields.Char(string='Owner ID Document URL')
    doc_logo_url           = fields.Char(string='Company Logo URL')

    # ── Status ─────────────────────────────────────────────────────────────────
    partner_status = fields.Selection([
        ('pending',   'Pending'),
        ('approved',  'Approved'),
        ('rejected',  'Rejected'),
        ('suspended', 'Suspended'),
    ], string='Partner Status', default='pending', index=True, tracking=True)

    # ── Credentials (hashed password) ─────────────────────────────────────────
    partner_password_hash = fields.Char(string='Password Hash', copy=False)

    # ── Partner Agreement ──────────────────────────────────────────────────────
    agreement_accepted    = fields.Boolean(string='Partner Agreement Accepted', default=False)
    agreement_accepted_at = fields.Datetime(string='Agreement Accepted At')
    agreement_version     = fields.Char(string='Agreement Version')
    agreement_accepted_ip = fields.Char(string='Agreement Accepted IP')

    # ── Relations ──────────────────────────────────────────────────────────────
    hcp_worker_ids = fields.One2many(
        'hcp.worker', 'company_id', string='Workers'
    )
    hcp_worker_count = fields.Integer(
        string='Workers', compute='_compute_worker_count', store=True
    )
    hcp_settlement_ids = fields.One2many(
        'hcp.settlement', 'company_id', string='Settlements'
    )
    hcp_booking_ids = fields.One2many(
        'hcp.booking', 'partner_company_id', string='Works'
    )

    # ── Work history / settlement balance stats ────────────────────────────────
    hcp_total_works     = fields.Integer(string='Total Works', compute='_compute_hcp_work_stats', store=True)
    hcp_completed_works = fields.Integer(string='Completed Works', compute='_compute_hcp_work_stats', store=True)
    hcp_pending_works   = fields.Integer(string='Pending Works', compute='_compute_hcp_work_stats', store=True)
    hcp_cancelled_works = fields.Integer(string='Cancelled Works', compute='_compute_hcp_work_stats', store=True)
    hcp_balance_to_pay  = fields.Float(
        string='Balance to Pay (SAR)', compute='_compute_hcp_work_stats', digits=(10, 2), store=True,
        help='Payout owed for completed works, minus settlements already paid.'
    )

    # ── Email sync ────────────────────────────────────────────────────────────
    # base res.partner.email is what mail templates, notifications, and portal
    # login all read — company_email/owner_email are just the registration
    # form's own fields. Only the /register API sets both at once; a manual
    # edit in the backend or a later PATCH that only touches company_email
    # can leave email blank, silently breaking approval/rejection notices.
    @api.model_create_multi
    def create(self, vals_list):
        # hcp_is_partner_company is set via the "Companies" menu action's
        # default_* context, not as a field in the form view — it isn't in
        # vals yet at this point, only after Odoo resolves context defaults
        # inside super().create(). So check the persisted record, not vals.
        records = super().create(vals_list)
        for rec in records:
            if rec.hcp_is_partner_company and not rec.email:
                rec.email = rec.company_email or rec.owner_email or False
        return records

    def write(self, vals):
        res = super().write(vals)
        if 'company_email' in vals or 'owner_email' in vals:
            for rec in self:
                if rec.hcp_is_partner_company and not rec.email:
                    rec.email = rec.company_email or rec.owner_email or False
        return res

    # ── Computeds ─────────────────────────────────────────────────────────────
    @api.depends('hcp_worker_ids')
    def _compute_worker_count(self):
        for rec in self:
            rec.hcp_worker_count = len(rec.hcp_worker_ids)

    @api.depends('hcp_booking_ids.partner_status', 'hcp_booking_ids.final_amount',
                  'hcp_booking_ids.is_settled')
    def _compute_hcp_work_stats(self):
        commission_rate = float(self.env['ir.config_parameter'].sudo().get_param(
            'hcp.commission_rate', '0.15'
        ))
        for rec in self:
            bookings = rec.hcp_booking_ids
            completed = bookings.filtered(lambda b: b.partner_status == 'closed')
            cancelled = bookings.filtered(lambda b: b.partner_status == 'cancelled')

            rec.hcp_total_works = len(bookings)
            rec.hcp_completed_works = len(completed)
            rec.hcp_cancelled_works = len(cancelled)
            rec.hcp_pending_works = len(bookings) - len(completed) - len(cancelled)

            # Balance owed = completed work not yet claimed by any settlement —
            # booking-level link (settlement_ids/is_settled), not a blind
            # all-time-revenue-minus-all-paid-settlements subtraction.
            unsettled_completed = completed.filtered(lambda b: not b.is_settled)
            rec.hcp_balance_to_pay = sum(unsettled_completed.mapped('final_amount')) * (1 - commission_rate)

    # ── Password helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _hash_password(password):
        salt = secrets.token_hex(16)
        h = hashlib.sha256(f'{salt}{password}'.encode()).hexdigest()
        return f'{salt}:{h}'

    def verify_password(self, password):
        self.ensure_one()
        if not self.partner_password_hash:
            return False
        try:
            salt, h = self.partner_password_hash.split(':', 1)
            return h == hashlib.sha256(f'{salt}{password}'.encode()).hexdigest()
        except Exception:
            return False

    def set_password(self, password):
        self.ensure_one()
        if len(password) < 8:
            raise ValidationError('Password must be at least 8 characters.')
        self.write({'partner_password_hash': self._hash_password(password)})

    # ── Status actions ─────────────────────────────────────────────────────────

    def action_approve(self):
        self.write({'partner_status': 'approved'})
        self._send_status_email('hcp_partner.mail_template_company_approved')

    def action_reject(self):
        self.write({'partner_status': 'rejected'})
        self._send_status_email('hcp_partner.mail_template_company_rejected')

    def _send_status_email(self, template_xmlid):
        """Best-effort notification — a mail failure must never block the
        approve/reject action itself, so any error is logged and swallowed."""
        template = self.env.ref(template_xmlid, raise_if_not_found=False)
        if not template:
            _logger.warning('[HCP] Mail template %s not found — skipping notification email', template_xmlid)
            return
        for record in self:
            if not (record.company_email or record.owner_email or record.email):
                _logger.warning('[HCP] No email on file for %s — skipping notification email', record.name)
                continue
            try:
                template.send_mail(record.id, force_send=True)
            except Exception as e:
                _logger.error('[HCP] Failed to send %s email to %s: %s', template_xmlid, record.name, e)

    def action_suspend(self):
        self.write({'partner_status': 'suspended'})

    def action_reset_pending(self):
        self.write({'partner_status': 'pending'})

    # ── Work history / settlement smart buttons ────────────────────────────────

    def _action_view_hcp_works(self, name, extra_domain):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': name,
            'res_model': 'hcp.booking',
            'view_mode': 'list,form',
            'domain': [('partner_company_id', '=', self.id)] + extra_domain,
            'context': {'search_default_partner_company_id': self.id},
        }

    def action_view_hcp_total_works(self):
        return self._action_view_hcp_works('Total Works', [])

    def action_view_hcp_completed_works(self):
        return self._action_view_hcp_works('Completed Works', [('partner_status', '=', 'closed')])

    def action_view_hcp_pending_works(self):
        return self._action_view_hcp_works(
            'Pending Works', [('partner_status', 'not in', ['closed', 'cancelled'])]
        )

    def action_view_hcp_cancelled_works(self):
        return self._action_view_hcp_works('Cancelled Works', [('partner_status', '=', 'cancelled')])

    def action_view_hcp_balance(self):
        """Opens settlements still owed — the records backing the Balance to Pay figure."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Unpaid Settlements',
            'res_model': 'hcp.settlement',
            'view_mode': 'list,form',
            'domain': [('company_id', '=', self.id), ('status', '!=', 'paid')],
        }

    # ── Serialization ──────────────────────────────────────────────────────────

    def to_partner_dict(self):
        self.ensure_one()
        active_workers = len(self.hcp_worker_ids.filtered(
            lambda w: w.is_active and w.availability != 'off_duty'
        ))
        return {
            'id': str(self.id),
            'companyId': self.company_id_seq or str(self.id),
            'companyName': self.name or '',
            'commercialRegistration': self.commercial_registration or None,
            'crNumber': self.cr_number or None,
            'vatNumber': self.vat_number or None,
            'nationalAddress': self.national_address or None,
            'companyEmail': self.company_email or self.email or None,
            'companyPhone': self.company_phone or self.phone or None,
            'ownerName': self.owner_name or None,
            'ownerMobile': self.owner_mobile or None,
            'status': self.partner_status,
            'logoUrl': self.doc_logo_url or None,
            'workerCount': len(self.hcp_worker_ids),
            'activeWorkerCount': active_workers,
            'agreementAccepted': self.agreement_accepted,
            'agreementAcceptedAt': self.agreement_accepted_at.isoformat() if self.agreement_accepted_at else None,
            'agreementVersion': self.agreement_version or None,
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
