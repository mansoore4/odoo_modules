# -*- coding: utf-8 -*-
from odoo import fields, models


class JuicyMonthlySettlementDirectExpenseLine(models.Model):
    """Pending Direct Expenses for the month - items missed on a Daily
    Entry and settled at month-end instead.
    """
    _name = "juicy.monthly.settlement.direct.expense.line"
    _inherit = ["juicy.monthly.settlement.line.lock.mixin"]
    _description = "Monthly Settlement - Direct Expense Line"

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
    )
    description = fields.Char(string="Description")
    amount = fields.Monetary(string="Amount", required=True)
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="settlement_id.currency_id",
        store=True,
    )
