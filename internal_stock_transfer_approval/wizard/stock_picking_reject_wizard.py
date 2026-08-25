from odoo import models, fields
from odoo.exceptions import UserError


class StockPickingRejectWizard(models.TransientModel):
    _name = 'stock.picking.reject.wizard'
    _description = 'Transfer Rejection Wizard'

    picking_id = fields.Many2one(
        'stock.picking',
        string='Transfer',
        required=True
    )

    rejection_reason = fields.Text(
        string='Rejection Reason',
        required=True
    )

    def action_confirm_reject(self):
        self.ensure_one()
        picking = self.picking_id

        if not picking.is_current_approver:
            raise UserError("You are not the current approver for this transfer.")

        picking.rejection_reason = self.rejection_reason
        picking.transfer_state = 'rejected'