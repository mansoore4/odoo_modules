from odoo import models, fields, api
from odoo.exceptions import ValidationError


class TransferApprovalConfig(models.Model):
    _name = 'transfer.approval.config'
    _description = 'Internal Transfer Approval Configuration'
    _order = 'sequence asc'

    sequence = fields.Integer(
        string='Sequence',
        default=10
    )

    approver_id = fields.Many2one(
        'res.users',
        string='Approver',
        required=True,
        domain="[('id', 'in', _inventory_manager_ids)]"
    )

    _inventory_manager_ids = fields.Many2many(
        'res.users',
        compute='_compute_inventory_manager_ids'
    )

    @api.depends_context('uid')
    def _compute_inventory_manager_ids(self):
        group = self.env.ref('stock.group_stock_manager')
        manager_ids = group.user_ids.ids
        for rec in self:
            rec._inventory_manager_ids = [(6, 0, manager_ids)]

    @api.constrains('approver_id')
    def _check_unique_approver(self):
        for rec in self:
            duplicate = self.search([
                ('approver_id', '=', rec.approver_id.id),
                ('id', '!=', rec.id),
            ])
            if duplicate:
                raise ValidationError(
                    f"'{rec.approver_id.name}' is already added as an approver. Each approver can only appear once."
                )