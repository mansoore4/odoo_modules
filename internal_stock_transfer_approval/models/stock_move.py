from odoo import models, fields, api

class StockMove(models.Model):
    _inherit = 'stock.move'

    qty_available_source = fields.Float(
        string='Available in Source',
        compute='_compute_qty_available_source',
        store=False,
        readonly=True,
    )

    @api.depends('location_id', 'product_id')
    def _compute_qty_available_source(self):
        for move in self:
            if not move.location_id or not move.product_id:
                move.qty_available_source = 0.0
                continue

            quants = self.env['stock.quant'].search([
                ('location_id', '=', move.location_id.id),
                ('product_id', '=', move.product_id.id),
            ])
            move.qty_available_source = sum(
                q.quantity - q.reserved_quantity for q in quants
            )