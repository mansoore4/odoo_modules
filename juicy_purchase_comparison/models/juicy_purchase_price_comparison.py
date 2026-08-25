# -*- coding: utf-8 -*-
from odoo import fields, models, tools


class JuicyPurchasePriceComparison(models.Model):
    """Cross-branch, cross-vendor purchase price comparison per item
    (computed view). One row per Purchase Entry Line, tagged with its
    Outlet and Vendor and enriched with the highest and lowest Unit
    Price paid for that same Item/UoM across every outlet's Purchase
    Entries, so the highest/lowest can be highlighted directly in the
    list view (decoration-danger/decoration-success) and grouped by
    either Outlet or Vendor to compare cost either way.

    Compared per (Item, UoM) rather than Item alone, since Unit Price
    only means the same thing when it's priced per the same Unit of
    Measure - which is normally guaranteed since the UoM defaults from
    the Item itself.

    An Item/UoM with only one Purchase Entry Line on record has nothing
    to compare against, so it is left unflagged (highest == lowest).
    """
    _name = "juicy.purchase.price.comparison"
    _description = "Purchase Price Comparison (Computed View)"
    _auto = False
    _order = "product_id, unit_price desc"

    line_id = fields.Many2one(comodel_name="juicy.purchase.entry.line", string="Purchase Entry Line")
    company_id = fields.Many2one(comodel_name="res.company", string="Outlet")
    vendor_id = fields.Many2one(comodel_name="res.partner", string="Vendor")
    purchase_date = fields.Date(string="Day")
    product_id = fields.Many2one(comodel_name="product.product", string="Item")
    product_uom_id = fields.Many2one(comodel_name="uom.uom", string="UoM")
    quantity = fields.Float(string="Quantity")
    unit_price = fields.Monetary(string="Unit Price")
    total_amount = fields.Monetary(string="Total Amount")
    highest_price_for_item = fields.Monetary(
        string="Highest Price for this Item (any outlet)",
        help="Highest Unit Price paid for this Item/UoM, across every "
             "outlet's Purchase Entries.",
    )
    lowest_price_for_item = fields.Monetary(
        string="Lowest Price for this Item (any outlet)",
        help="Lowest Unit Price paid for this Item/UoM, across every "
             "outlet's Purchase Entries.",
    )
    is_highest_price = fields.Boolean(string="Highest Price")
    is_lowest_price = fields.Boolean(string="Lowest Price")
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        default=lambda self: self.env.company.currency_id,
    )

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                WITH ranged AS (
                    SELECT
                        pel.id AS id,
                        pe.company_id AS company_id,
                        pe.vendor_id AS vendor_id,
                        pe.purchase_date AS purchase_date,
                        pel.product_id AS product_id,
                        pel.product_uom_id AS product_uom_id,
                        pel.quantity AS quantity,
                        pel.unit_price AS unit_price,
                        pel.total_amount AS total_amount,
                        pel.currency_id AS currency_id,
                        MAX(pel.unit_price) OVER (PARTITION BY pel.product_id, pel.product_uom_id) AS max_price,
                        MIN(pel.unit_price) OVER (PARTITION BY pel.product_id, pel.product_uom_id) AS min_price
                    FROM juicy_purchase_entry_line pel
                    JOIN juicy_purchase_entry pe ON pe.id = pel.entry_id
                )
                SELECT
                    r.id AS id,
                    r.id AS line_id,
                    r.company_id AS company_id,
                    r.vendor_id AS vendor_id,
                    r.purchase_date AS purchase_date,
                    r.product_id AS product_id,
                    r.product_uom_id AS product_uom_id,
                    r.quantity AS quantity,
                    r.unit_price AS unit_price,
                    r.total_amount AS total_amount,
                    r.max_price AS highest_price_for_item,
                    r.min_price AS lowest_price_for_item,
                    (r.unit_price = r.max_price AND r.max_price != r.min_price) AS is_highest_price,
                    (r.unit_price = r.min_price AND r.max_price != r.min_price) AS is_lowest_price,
                    r.currency_id AS currency_id
                FROM ranged r
            )
        """ % self._table)
