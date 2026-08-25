# -*- coding: utf-8 -*-
import logging

from odoo import models, fields, api
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class HcpSettlement(models.Model):
    """
    Company settlement records.
    Odoo computes and owns all financial figures.
    Workers never see this data.
    """
    _name = 'hcp.settlement'
    _description = 'HCP Company Settlement'
    _order = 'period_end desc'
    _rec_name = 'reference'

    reference  = fields.Char(string='Reference', readonly=True, copy=False,
                              default=lambda self: self.env['ir.sequence'].next_by_code(
                                  'hcp.settlement.sequence'))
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

    period_type  = fields.Selection([
        ('weekly', 'Weekly'),
        ('biweekly', '2 Weeks'),
        ('monthly', 'Monthly'),
    ], string='Period Type', required=True, default='weekly')
    period_start = fields.Date(string='Period Start', required=True)
    period_end   = fields.Date(string='Period End', required=True)

    # ── Financials (computed by Odoo, displayed by app) ────────────────────────
    total_revenue     = fields.Float(string='Total Revenue (SAR)', digits=(10, 2))
    commission_type   = fields.Selection([
        ('fixed', 'Fixed Amount'),
        ('percentage', 'Percentage'),
    ], string='Commission Type', default='fixed', required=True)
    commission_percent = fields.Float(
        string='Commission (%)', digits=(5, 2), default=0.0,
        help='Commission rate applied to Total Revenue when Commission Type is Percentage.'
    )
    hcare_payout      = fields.Float(string='HCare Payout (SAR)', digits=(10, 2),
                                     help='Amount due to the company from HCare')
    hcare_commission  = fields.Float(string='HCare Commission (SAR)', digits=(10, 2))
    currency          = fields.Char(string='Currency', default='SAR')

    @api.onchange('commission_type', 'commission_percent', 'total_revenue')
    def _onchange_commission_percent(self):
        if self.commission_type == 'percentage':
            self.hcare_commission = self.total_revenue * (self.commission_percent / 100.0)
            self.hcare_payout = self.total_revenue - self.hcare_commission

    status = fields.Selection([
        ('pending',    'Pending'),
        ('processing', 'Processing'),
        ('paid',       'Paid'),
    ], string='Status', default='pending', required=True)
    paid_on = fields.Date(string='Paid On')

    # ── Bookings covered by this settlement ─────────────────────────────────────
    booking_ids = fields.Many2many(
        'hcp.booking', 'hcp_settlement_booking_rel', 'settlement_id', 'booking_id',
        string='Bookings',
        domain="[('partner_company_id', '=', company_id), ('partner_status', '=', 'closed')]",
    )
    booking_count = fields.Integer(string='Booking Count', compute='_compute_booking_count')

    @api.depends('booking_ids')
    def _compute_booking_count(self):
        for rec in self:
            rec.booking_count = len(rec.booking_ids)

    def action_autofill_bookings(self):
        """
        Pulls in every closed, not-yet-settled booking for this company that
        falls within the period, replacing the current Bookings list, and
        refreshes total_revenue (and hcare_payout/commission, when commission
        is percentage-based) from that set — the admin can still hand-adjust
        the list and figures afterward before saving.
        """
        self.ensure_one()
        if not self.company_id or not self.period_start or not self.period_end:
            raise UserError('Set Company, Period Start, and Period End first.')

        bookings = self.env['hcp.booking'].search([
            ('partner_company_id', '=', self.company_id.id),
            ('partner_status', '=', 'closed'),
            ('is_settled', '=', False),
            ('booking_date', '>=', self.period_start),
            ('booking_date', '<=', self.period_end),
        ])
        self.booking_ids = [(6, 0, bookings.ids)]
        self.total_revenue = sum(bookings.mapped('final_amount'))
        if self.commission_type == 'percentage':
            self._onchange_commission_percent()
        else:
            commission_rate = float(self.env['ir.config_parameter'].sudo().get_param(
                'hcp.commission_rate', '0.15'
            ))
            self.hcare_commission = self.total_revenue * commission_rate
            self.hcare_payout = self.total_revenue - self.hcare_commission

    @api.constrains('booking_ids')
    def _check_bookings_not_already_settled(self):
        for rec in self:
            for booking in rec.booking_ids:
                other = booking.settlement_ids - rec
                if other:
                    raise UserError(
                        f'Booking {booking.booking_number} is already linked to '
                        f'settlement {other[0].reference} — a booking can only '
                        f'belong to one settlement.'
                    )

    # ── Bills — a settlement can be paid out across several bills (partial
    # settlements), so bills are tracked as a one2many via the back-reference
    # on account.move, not a single Many2one. ─────────────────────────────────
    bill_id = fields.Many2one(
        'account.move', string='Latest Bill', readonly=True, copy=False,
        help='Most recently created bill for this settlement — kept for quick reference; '
             'see the Related Bills tab for the full list when settled partially.'
    )
    bill_ids = fields.One2many(
        'account.move', 'hcp_settlement_id', string='Related Bills', readonly=True
    )
    bill_count = fields.Integer(string='Bill Count', compute='_compute_bill_payment_state')
    bill_payment_state = fields.Char(string='Bill State', compute='_compute_bill_payment_state')

    # ── Partial settlement tracking ─────────────────────────────────────────
    next_bill_amount = fields.Float(
        string='Amount to Bill Now (SAR)', digits=(10, 2),
        help='Leave at 0 to bill the full remaining amount. Enter a smaller '
             'amount to settle this payout partially — you can create another '
             'bill later for the rest.'
    )
    settled_amount = fields.Float(
        string='Settled Amount (SAR)', compute='_compute_settlement_progress',
        store=True, digits=(10, 2),
    )
    remaining_amount = fields.Float(
        string='Remaining Amount (SAR)', compute='_compute_settlement_progress',
        store=True, digits=(10, 2),
    )

    @api.depends('bill_ids.amount_total', 'bill_ids.state', 'hcare_payout')
    def _compute_settlement_progress(self):
        for rec in self:
            live_bills = rec.bill_ids.filtered(lambda b: b.state != 'cancel')
            settled = sum(live_bills.mapped('amount_total'))
            rec.settled_amount = settled
            rec.remaining_amount = max(rec.hcare_payout - settled, 0.0)

    @api.depends('bill_ids.payment_state', 'bill_ids.state')
    def _compute_bill_payment_state(self):
        for rec in self:
            bills = rec.bill_ids.filtered(lambda b: b.state != 'cancel')
            rec.bill_count = len(bills)
            if not bills:
                rec.bill_payment_state = ''
                continue
            paid = len(bills.filtered(lambda b: b.payment_state in ('paid', 'in_payment')))
            rec.bill_payment_state = f'{paid}/{len(bills)} Paid'

    def action_view_bookings(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'Bookings — {self.reference}',
            'res_model': 'hcp.booking',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.booking_ids.ids)],
        }

    def action_view_bill(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'Bills — {self.reference}',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.bill_ids.ids)],
        }

    def action_create_vendor_bill(self):
        """
        Manual counterpart to the automatic processing-transition trigger —
        lets an accountant create a bill on demand instead of waiting for
        the statusbar to be moved. Bills the amount in next_bill_amount, or
        the full remaining balance when left at 0 — so the same button
        supports both a single full settlement and a series of partial ones.
        Creating a bill implies the settlement is now being worked on, so it
        also advances status out of 'pending'.
        """
        self.ensure_one()
        if self.remaining_amount <= 0:
            raise UserError('This settlement is already fully billed.')

        amount = self.next_bill_amount or self.remaining_amount
        if amount <= 0:
            raise UserError('Amount to bill must be greater than 0.')
        if amount > self.remaining_amount + 0.01:
            raise UserError(
                f'Amount cannot exceed the remaining balance of {self.remaining_amount:.2f} SAR.'
            )

        bill = self._create_vendor_bill(amount)
        if not bill:
            raise UserError(
                'Bill could not be created — check that a purchase '
                'journal and expense account are configured, then check the '
                'server log for details.'
            )
        self.next_bill_amount = 0.0
        if self.status == 'pending':
            # hcp_skip_auto_bill: the bill for this amount was just created above
            # (possibly partial) — without this flag, the automatic
            # processing-transition hook below would immediately re-fire and
            # bill out the rest of the balance too, defeating a partial bill.
            self.with_context(hcp_skip_auto_bill=True).write({'status': 'processing'})
        return True

    def write(self, vals):
        res = super().write(vals)
        if vals.get('status') == 'processing' and not self.env.context.get('hcp_skip_auto_bill'):
            for rec in self:
                try:
                    rec._create_vendor_bill()
                except Exception as e:
                    _logger.error('[HCP] Vendor bill creation failed for settlement %s: %s',
                                  rec.reference, str(e))
        return res

    def _create_vendor_bill(self, amount=None):
        """
        Auto-create a draft vendor bill (account.move, in_invoice) against the
        partner company once a settlement moves to 'processing' — mirrors
        hcp.booking._create_invoice(), which auto-creates a customer invoice
        when a booking is closed.

        `amount` lets a caller bill only part of the remaining balance
        (partial settlement); it defaults to the full remaining amount so the
        automatic processing-transition trigger keeps its original all-at-once
        behaviour. Returns the created account.move, or False on failure/no-op.
        """
        self.ensure_one()
        if amount is None:
            amount = self.remaining_amount
        if amount <= 0:
            return False

        try:
            company = self.odoo_company_id
            if not company:
                _logger.error('[HCP] No company set — cannot create vendor bill for %s', self.reference)
                return False

            journal = self.env['account.journal'].sudo().search([
                ('type', '=', 'purchase'),
                ('company_id', '=', company.id),
            ], limit=1)
            if not journal:
                _logger.error('[HCP] No purchase journal found for %s', self.reference)
                return False

            # Get expense account
            account = journal.default_account_id
            if not account:
                account = self.env['account.account'].sudo().search([
                    ('account_type', 'in', ['expense', 'expense_direct_cost']),
                    ('deprecated', '=', False),
                    ('company_id', '=', company.id),
                ], limit=1)

            if not account:
                _logger.error('[HCP] No expense account found for %s', self.reference)
                return False

            is_partial = amount < self.remaining_amount - 0.01
            label = f'[{self.reference}] Settlement payout {self.period_start} - {self.period_end}'
            if is_partial:
                label += ' (partial)'

            bill = self.env['account.move'].sudo().with_company(company).create({
                'move_type': 'in_invoice',
                'partner_id': self.company_id.id,
                'invoice_date': fields.Date.today(),
                'ref': self.reference,
                'journal_id': journal.id,
                'company_id': company.id,
                'hcp_settlement_id': self.id,
                'invoice_line_ids': [(0, 0, {
                    'name': label,
                    'quantity': 1,
                    'price_unit': amount,
                    'account_id': account.id,
                })],
            })
            self.sudo().write({'bill_id': bill.id})
            _logger.info('[HCP] Vendor bill %s created for settlement %s — SAR %s',
                         bill.id, self.reference, amount)
            return bill

        except Exception as e:
            _logger.error('[HCP] Vendor bill creation failed for %s: %s', self.reference, str(e))
            import traceback
            _logger.error(traceback.format_exc())
            return False

    def to_dict(self):
        self.ensure_one()
        return {
            'id': str(self.id),
            'reference': self.reference,
            'period': self.period_type,
            'periodStart': self.period_start.isoformat() if self.period_start else None,
            'periodEnd': self.period_end.isoformat() if self.period_end else None,
            'amount': self.hcare_payout,
            'settledAmount': self.settled_amount,
            'remainingAmount': self.remaining_amount,
            'currency': self.currency,
            'status': self.status,
            'paidOn': self.paid_on.isoformat() if self.paid_on else None,
            'bookingCount': self.booking_count,
            'bookingNumbers': self.booking_ids.mapped('booking_number'),
        }


class HcpCompanyFinancials(models.Model):
    """
    Computes aggregated financial summary for the company dashboard.
    """
    _inherit = 'res.partner'

    def get_financials(self):
        """Returns the financial summary dict for the partner app dashboard."""
        self.ensure_one()

        # Completed bookings for this company's workers
        workers = self.env['hcp.worker'].search([('company_id', '=', self.id)])
        worker_names = workers.mapped('name')

        completed_bookings = self.env['hcp.booking'].search([
            ('technician_id.name', 'in', worker_names),
            ('partner_status', '=', 'closed'),
        ])

        total_revenue = sum(completed_bookings.mapped('final_amount'))
        # HCare takes 15% commission (configurable)
        commission_rate = float(self.env['ir.config_parameter'].sudo().get_param(
            'hcp.commission_rate', '0.15'
        ))
        hcare_commission = total_revenue * commission_rate
        hcare_payout = total_revenue - hcare_commission

        # Pending settlement
        pending_settlements = self.env['hcp.settlement'].search([
            ('company_id', '=', self.id),
            ('status', 'in', ['pending', 'processing']),
        ])
        pending_amount = sum(pending_settlements.mapped('hcare_payout'))

        settlements = self.env['hcp.settlement'].search([
            ('company_id', '=', self.id)
        ], order='period_end desc', limit=12)

        return {
            'totalRevenue': total_revenue,
            'hcarePayout': hcare_payout,
            'pendingSettlement': pending_amount,
            'currency': 'SAR',
            'paymentStatus': self._get_payment_status(pending_settlements),
            'settlements': [s.to_dict() for s in settlements],
        }

    @staticmethod
    def _get_payment_status(pending_settlements):
        if not pending_settlements:
            return 'paid'
        statuses = set(pending_settlements.mapped('status'))
        if 'processing' in statuses:
            return 'processing'
        return 'pending'


class AccountMoveSettlementSync(models.Model):
    """
    Reverse link: once the vendor bill(s) created for a settlement are
    actually paid (via Odoo's normal Register Payment / reconciliation flow),
    mirror that back onto the settlement's own status. payment_state is a
    stored compute field recomputed through the ORM's dependency-tracking
    machinery (bypassing write()), so the sync has to live in the compute
    override itself rather than in a write() hook.
    """
    _inherit = 'account.move'

    hcp_settlement_id = fields.Many2one(
        'hcp.settlement', string='HCP Settlement', copy=False, index=True,
        help='Set when this bill was generated from a settlement payout — '
             'a settlement may have several of these when settled partially.'
    )

    def _compute_payment_state(self):
        super()._compute_payment_state()
        paid_bills = self.filtered(
            lambda m: m.move_type == 'in_invoice' and m.hcp_settlement_id
            and m.payment_state in ('paid', 'in_payment')
        )
        if not paid_bills:
            return
        settlements = paid_bills.mapped('hcp_settlement_id').filtered(
            lambda s: s.status != 'paid'
        )
        for settlement in settlements:
            # Only fully paid once nothing remains to be billed AND every
            # live bill issued so far (there may be several, for a partial
            # settlement) has actually been paid.
            if settlement.remaining_amount > 0:
                continue
            live_bills = settlement.bill_ids.filtered(lambda b: b.state != 'cancel')
            if live_bills and all(b.payment_state in ('paid', 'in_payment') for b in live_bills):
                settlement.write({'status': 'paid', 'paid_on': fields.Date.today()})
