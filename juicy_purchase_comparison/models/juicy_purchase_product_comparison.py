# -*- coding: utf-8 -*-
from odoo import api, fields, models


class JuicyPurchaseProductComparison(models.TransientModel):
    """Pick an Item and see, side by side, the average cost paid for it
    at every outlet and by every vendor - the highest and lowest cost
    in each table is flagged so it can be highlighted in the view
    (decoration-danger/decoration-success), same convention as
    juicy.purchase.price.comparison.

    Cost is the weighted average Unit Price (Total Amount / Quantity)
    across all of that Item's Purchase Entry Lines for the outlet/
    vendor, grouped by UoM so prices in different Units of Measure are
    never compared against each other.
    """
    _name = "juicy.purchase.product.comparison"
    _description = "Product Purchase Comparison"

    product_id = fields.Many2one(
        comodel_name="product.product",
        string="Item",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        default=lambda self: self.env.company.currency_id,
    )
    outlet_line_ids = fields.One2many(
        comodel_name="juicy.purchase.product.comparison.outlet.line",
        inverse_name="wizard_id",
        string="Cost by Outlet",
    )
    vendor_line_ids = fields.One2many(
        comodel_name="juicy.purchase.product.comparison.vendor.line",
        inverse_name="wizard_id",
        string="Cost by Vendor",
    )

    @api.onchange("product_id")
    def _onchange_product_id(self):
        self.outlet_line_ids = self._build_line_commands("company_id")
        self.vendor_line_ids = self._build_line_commands("vendor_id")

    def _build_line_commands(self, groupby_field):
        """One2many commands grouping this Item's Purchase Entry Lines
        by ``groupby_field`` (Outlet or Vendor) and Unit of Measure,
        with the highest/lowest weighted-average cost per Unit of
        Measure flagged.
        """
        if not self.product_id:
            return [(5, 0, 0)]

        domain = [("product_id", "=", self.product_id.id)]
        if groupby_field == "vendor_id":
            domain.append(("vendor_id", "!=", False))
        groups = self.env["juicy.purchase.entry.line"]._read_group(
            domain,
            groupby=[groupby_field, "product_uom_id"],
            aggregates=["quantity:sum", "total_amount:sum"],
        )

        rows = []
        for group_value, uom, quantity, total_amount in groups:
            rows.append({
                groupby_field: group_value.id if group_value else False,
                "product_uom_id": uom.id if uom else False,
                "quantity": quantity,
                "total_amount": total_amount,
                "unit_price": (total_amount / quantity) if quantity else 0.0,
            })

        rows_by_uom = {}
        for row in rows:
            rows_by_uom.setdefault(row["product_uom_id"], []).append(row)
        for uom_rows in rows_by_uom.values():
            prices = [row["unit_price"] for row in uom_rows]
            max_price, min_price = max(prices), min(prices)
            for row in uom_rows:
                row["is_highest"] = row["unit_price"] == max_price and max_price != min_price
                row["is_lowest"] = row["unit_price"] == min_price and max_price != min_price

        return [(5, 0, 0)] + [(0, 0, row) for row in rows]


class JuicyPurchaseProductComparisonOutletLine(models.TransientModel):
    _name = "juicy.purchase.product.comparison.outlet.line"
    _description = "Product Purchase Comparison - Cost by Outlet"
    _order = "unit_price desc"

    wizard_id = fields.Many2one(comodel_name="juicy.purchase.product.comparison", ondelete="cascade")
    company_id = fields.Many2one(comodel_name="res.company", string="Outlet")
    product_uom_id = fields.Many2one(comodel_name="uom.uom", string="UoM")
    quantity = fields.Float(string="Quantity Purchased")
    unit_price = fields.Monetary(string="Avg. Cost per Unit")
    total_amount = fields.Monetary(string="Total Amount")
    is_highest = fields.Boolean(string="Highest Cost")
    is_lowest = fields.Boolean(string="Lowest Cost")
    currency_id = fields.Many2one(related="wizard_id.currency_id", string="Currency")


class JuicyPurchaseProductComparisonVendorLine(models.TransientModel):
    _name = "juicy.purchase.product.comparison.vendor.line"
    _description = "Product Purchase Comparison - Cost by Vendor"
    _order = "unit_price desc"

    wizard_id = fields.Many2one(comodel_name="juicy.purchase.product.comparison", ondelete="cascade")
    vendor_id = fields.Many2one(comodel_name="res.partner", string="Vendor")
    product_uom_id = fields.Many2one(comodel_name="uom.uom", string="UoM")
    quantity = fields.Float(string="Quantity Purchased")
    unit_price = fields.Monetary(string="Avg. Cost per Unit")
    total_amount = fields.Monetary(string="Total Amount")
    is_highest = fields.Boolean(string="Highest Cost")
    is_lowest = fields.Boolean(string="Lowest Cost")
    currency_id = fields.Many2one(related="wizard_id.currency_id", string="Currency")
