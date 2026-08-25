# -*- coding: utf-8 -*-
from odoo import fields, models


class JuicyMonthlySettlementSalesDeductionLine(models.Model):
    """Corrections to what Swiggy/Zomato/other platforms actually paid
    vs. what was recorded in Daily Entries - positive when the platform
    paid extra, negative when it paid less (a deduction).
    """
    _name = "juicy.monthly.settlement.sales.deduction.line"
    _inherit = ["juicy.monthly.settlement.line.lock.mixin"]
    _description = "Monthly Settlement - Sales Deduction Line"

    settlement_id = fields.Many2one(
        comodel_name="juicy.monthly.settlement",
        string="Monthly Settlement",
        required=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        related="settlement_id.company_id", store=True, string="Outlet",
    )
    category_id = fields.Many2one(
        comodel_name="juicy.expense.category",
        string="Category",
        domain=[("expense_type", "=", "platform")],
    )
    description = fields.Char(string="Description")
    amount = fields.Monetary(
        string="Amount",
        required=True,
        help="Positive = extra received from the platform; negative = "
             "shortfall/deduction.",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="settlement_id.currency_id",
        store=True,
    )
