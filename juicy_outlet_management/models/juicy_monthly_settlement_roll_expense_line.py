# -*- coding: utf-8 -*-
from odoo import fields, models


class JuicyMonthlySettlementRollExpenseLine(models.Model):
    """Expenses paid on behalf of the Kolkatha Roll worker (food bill,
    room rent, etc.) - added to the Roll royalty as revenue to the
    branch (see juicy.monthly.settlement.total_revenue_from_roll).
    """
    _name = "juicy.monthly.settlement.roll.expense.line"
    _inherit = ["juicy.monthly.settlement.line.lock.mixin"]
    _description = "Monthly Settlement - Roll Worker Expense Line"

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
        domain=[("expense_type", "=", "roll_vendor")],
    )
    description = fields.Char(string="Description")
    amount = fields.Monetary(string="Amount", required=True)
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="settlement_id.currency_id",
        store=True,
    )
