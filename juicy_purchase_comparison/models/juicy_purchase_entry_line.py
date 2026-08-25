# -*- coding: utf-8 -*-
from odoo import api, fields, models


class JuicyPurchaseEntryLine(models.Model):
    """One purchased item on a Purchase Entry. Unit of Measure defaults
    from the Item (Product)'s own Unit of Measure - Quantity and Total
    Amount are entered manually, and Unit Price is derived from them
    (Total Amount / Quantity), so juicy.purchase.price.comparison
    compares like for like across outlets (same Item, same Unit of
    Measure).
    """
    _name = "juicy.purchase.entry.line"
    _description = "Purchase Entry Line"

    entry_id = fields.Many2one(
        comodel_name="juicy.purchase.entry",
        string="Purchase Entry",
        required=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        related="entry_id.company_id", store=True, string="Outlet",
    )
    purchase_date = fields.Date(
        related="entry_id.purchase_date", store=True, string="Day",
    )
    vendor_id = fields.Many2one(
        related="entry_id.vendor_id", store=True, string="Vendor",
    )
    product_id = fields.Many2one(
        comodel_name="product.product",
        string="Item",
        required=True,
    )
    product_uom_id = fields.Many2one(
        comodel_name="uom.uom",
        string="UoM",
        required=True,
        help="Defaults to the Item's own Unit of Measure when the Item "
             "is set; any Unit of Measure can be selected.",
    )
    quantity = fields.Float(string="Total Quantity", required=True, default=1.0)
    total_amount = fields.Monetary(
        string="Total Price",
        required=True,
        help="Total price paid for the Total Quantity above.",
    )
    unit_price = fields.Monetary(
        string="Unit Price",
        compute="_compute_unit_price",
        store=True,
        help="Total Price / Total Quantity - computed automatically. "
             "This is what gets compared across every outlet's Purchase "
             "Entries for the same Item/UoM.",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="entry_id.currency_id",
        store=True,
    )

    @api.onchange("product_id")
    def _onchange_product_id(self):
        for line in self:
            if line.product_id:
                line.product_uom_id = line.product_id.uom_id

    @api.depends("quantity", "total_amount")
    def _compute_unit_price(self):
        for line in self:
            line.unit_price = (
                line.total_amount / line.quantity if line.quantity else 0.0
            )
