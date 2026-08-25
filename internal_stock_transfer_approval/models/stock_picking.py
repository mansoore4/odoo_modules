from odoo import models, fields, api
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    # =====================================================
    # TRANSFER WORKFLOW STATUS
    # =====================================================

    transfer_state = fields.Selection([
        ('draft', 'Draft'),
        ('requested', 'Requested'),
        ('approved', 'Approved'),
        ('in_transit', 'In Transit'),
        ('done', 'Done'),
        ('rejected', 'Rejected'),
    ], string="Transfer Status", default='draft', tracking=True)

    # =====================================================
    # APPROVAL TRACKING
    # =====================================================

    approved_users_ids = fields.Many2many(
        'res.users',
        'stock_picking_approved_users_rel',
        'picking_id',
        'user_id',
        string='Approvers Who Approved',
        copy=False
    )

    is_current_approver = fields.Boolean(
        string='Is Current Approver',
        compute='_compute_is_current_approver'
    )

    @api.depends('transfer_state', 'approved_users_ids')
    def _compute_is_current_approver(self):
        for rec in self:
            rec.is_current_approver = False

            if rec.transfer_state != 'requested':
                continue

            # Get all configured approvers in sequence order
            approvers = self.env['transfer.approval.config'].search([])

            if not approvers:
                # No approvers configured — allow anyone
                rec.is_current_approver = True
                continue

            # Find the next approver who hasn't approved yet
            for config in approvers:
                if config.approver_id not in rec.approved_users_ids:
                    # This is the next pending approver
                    rec.is_current_approver = (config.approver_id == self.env.user)
                    break

    def _get_next_approver(self):
        """Return the next approver config record who hasn't approved yet."""
        approvers = self.env['transfer.approval.config'].search([])
        for config in approvers:
            if config.approver_id not in self.approved_users_ids:
                return config
        return None

    def _all_approvers_done(self):
        """Return True if all configured approvers have approved."""
        approvers = self.env['transfer.approval.config'].search([])
        if not approvers:
            return True
        approved_ids = self.approved_users_ids.ids
        return all(c.approver_id.id in approved_ids for c in approvers)

    # =====================================================
    # USER TRACKING
    # =====================================================

    requested_by = fields.Many2one(
        'res.users',
        string='Requested By',
        default=lambda self: self.env.user,
        tracking=True
    )

    # approved_by = fields.Many2one(
    #     'res.users',
    #     string='Approved By',
    #     tracking=True
    # )

    dispatched_by = fields.Many2one(
        'res.users',
        string='Dispatched By',
        tracking=True
    )

    received_by = fields.Many2one(
        'res.users',
        string='Received By',
        tracking=True
    )

    # =====================================================
    # DATE TRACKING
    # =====================================================

    request_date = fields.Datetime(string='Request Date', tracking=True)
    approved_date = fields.Datetime(string='Approved Date', tracking=True)
    dispatch_date = fields.Datetime(string='Dispatch Date', tracking=True)
    received_date = fields.Datetime(string='Received Date', tracking=True)

    # =====================================================
    # OTHER DETAILS
    # =====================================================

    remarks = fields.Text(string='Remarks')
    rejection_reason = fields.Text(string='Rejection Reason')

    # =====================================================
    # BUTTON ACTIONS
    # =====================================================

    def action_submit_request(self):
        for rec in self:
            if not rec.move_ids:
                raise UserError("Please add at least one product.")

            # Out of stock check — block submit if any product has insufficient stock
            for move in rec.move_ids:
                if not move.product_id or not move.location_id:
                    continue

                quants = self.env['stock.quant'].search([
                    ('location_id', '=', move.location_id.id),
                    ('product_id', '=', move.product_id.id),
                ])
                available = sum(q.quantity - q.reserved_quantity for q in quants)

                if available < move.product_uom_qty:
                    raise UserError(
                        f"Not enough stock for '{move.product_id.name}'.\n"
                        f"Demanded: {move.product_uom_qty}, Available: {available} at {move.location_id.display_name}"
                    )

            rec.transfer_state = 'requested'
            rec.request_date = fields.Datetime.now()
            rec.approved_users_ids = [(5, 0, 0)]

    def action_approve_transfer(self):
        for rec in self:
            if not rec.is_current_approver:
                raise UserError("You are not the current approver for this transfer.")

            rec.approved_users_ids = [(4, self.env.user.id)]

            if rec._all_approvers_done():
                rec.transfer_state = 'approved'
                rec.approved_date = fields.Datetime.now()

    def action_reject_transfer(self):
        self.ensure_one()
        if not self.is_current_approver:
            raise UserError("You are not the current approver for this transfer.")

        return {
            'name': 'Reject Transfer',
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking.reject.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_picking_id': self.id,
            }
        }

    def action_dispatch_transfer(self):
        for rec in self:
            rec.action_assign()
            rec.transfer_state = 'in_transit'
            rec.dispatched_by = self.env.user
            rec.dispatch_date = fields.Datetime.now()

    def action_receive_transfer(self):
        for rec in self:
            rec.received_by = self.env.user
            rec.received_date = fields.Datetime.now()
        return self.button_validate()

    # =====================================================
    # VALIDATE TRANSFER
    # =====================================================

    def button_validate(self):
        res = super().button_validate()
        for rec in self:
            rec.transfer_state = 'done'
        return res