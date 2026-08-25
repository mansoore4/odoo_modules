# -*- coding: utf-8 -*-
from odoo import api, fields, models


class JuicyKolkathaRollMonthlyStatement(models.TransientModel):
    """Pick an Outlet and Month and see the client's 'Monthly Roll
    Statement' sheet exactly: the day-by-day Sale/Paid/Balance ledger
    on one side, and the Roll Vendor settlement (Royalty + Worker
    Expenses = Total Revenue, netted against what was already Paid to
    arrive at the Balance still owed to the Roll vendor) on the other -
    same wizard convention as juicy.purchase.product.comparison.

    Balance to Pay Roll Vendor is derived, not entered: the branch owes
    the vendor the full month's Sale, but keeps Total Revenue from Roll
    (Royalty + Worker Expenses) as its own cut, and has already remitted
    Total Paid - so what's still owed is
    Total Revenue from Roll + Total Paid - Total Sale (confirmed against
    the client's own sheet arithmetic).
    """
    _name = "juicy.kolkatha.roll.monthly.statement"
    _description = "Monthly Roll Statement"

    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Outlet",
    )
    month_year = fields.Date(
        string="Month",
        default=lambda self: fields.Date.context_today(self).replace(day=1),
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        default=lambda self: self.env.company.currency_id,
    )
    daily_line_ids = fields.One2many(
        comodel_name="juicy.kolkatha.roll.monthly.statement.daily.line",
        inverse_name="wizard_id",
        string="Daily Ledger",
    )
    expense_line_ids = fields.One2many(
        comodel_name="juicy.kolkatha.roll.monthly.statement.expense.line",
        inverse_name="wizard_id",
        string="Roll Worker Expenses",
    )
    total_roll_sale = fields.Monetary(string="Total Sale")
    total_roll_paid = fields.Monetary(string="Total Paid")
    roll_balance = fields.Monetary(string="Total Balance")
    royalty_percent = fields.Float(string="Roll Sales Royalty %")
    royalty_due = fields.Monetary(string="Royalty Due")
    total_roll_worker_expenses = fields.Monetary(string="Roll Worker Expenses")
    total_revenue_from_roll = fields.Monetary(string="Total Revenue from Roll Sale")
    balance_to_pay_vendor = fields.Monetary(
        string="Balance to Pay Roll Vendor",
        help="Total Revenue from Roll Sale + Total Paid - Total Sale.",
    )

    @api.onchange("month_year")
    def _onchange_month_year(self):
        for wizard in self:
            if wizard.month_year and wizard.month_year.day != 1:
                wizard.month_year = wizard.month_year.replace(day=1)

    @api.onchange("company_id", "month_year")
    def _onchange_company_month(self):
        for wizard in self:
            wizard._compute_statement()

    def _compute_statement(self):
        self.ensure_one()
        if not (self.company_id and self.month_year):
            self.daily_line_ids = [(5, 0, 0)]
            self.expense_line_ids = [(5, 0, 0)]
            self.total_roll_sale = 0.0
            self.total_roll_paid = 0.0
            self.roll_balance = 0.0
            self.royalty_percent = 0.0
            self.royalty_due = 0.0
            self.total_roll_worker_expenses = 0.0
            self.total_revenue_from_roll = 0.0
            self.balance_to_pay_vendor = 0.0
            return

        month_start = self.month_year.replace(day=1)
        if month_start.month == 12:
            month_end = month_start.replace(year=month_start.year + 1, month=1)
        else:
            month_end = month_start.replace(month=month_start.month + 1)

        daily_reports = self.env["juicy.kolkatha.roll.daily.report"].search([
            ("company_id", "=", self.company_id.id),
            ("entry_date", ">=", month_start),
            ("entry_date", "<", month_end),
        ], order="entry_date")
        self.daily_line_ids = [(5, 0, 0)] + [(0, 0, {
            "entry_date": report.entry_date,
            "sale_amount": report.roll_sale_amount,
            "paid_amount": report.roll_paid_amount,
            "balance_amount": report.roll_balance,
        }) for report in daily_reports]
        self.total_roll_sale = sum(daily_reports.mapped("roll_sale_amount"))
        self.total_roll_paid = sum(daily_reports.mapped("roll_paid_amount"))
        self.roll_balance = self.total_roll_sale - self.total_roll_paid

        settlement = self.env["juicy.monthly.settlement"].search([
            ("company_id", "=", self.company_id.id),
            ("month_year", "=", month_start),
        ], limit=1)
        self.royalty_percent = settlement.roll_royalty_percent
        self.expense_line_ids = [(5, 0, 0)] + [(0, 0, {
            "description": line.category_id.name or line.description,
            "amount": line.amount,
        }) for line in settlement.roll_expense_line_ids]
        self.royalty_due = self.total_roll_sale * self.royalty_percent / 100.0
        self.total_roll_worker_expenses = sum(settlement.roll_expense_line_ids.mapped("amount"))
        self.total_revenue_from_roll = self.royalty_due + self.total_roll_worker_expenses
        self.balance_to_pay_vendor = (
            self.total_revenue_from_roll + self.total_roll_paid - self.total_roll_sale
        )


class JuicyKolkathaRollMonthlyStatementDailyLine(models.TransientModel):
    _name = "juicy.kolkatha.roll.monthly.statement.daily.line"
    _description = "Monthly Roll Statement - Daily Line"
    _order = "entry_date"

    wizard_id = fields.Many2one(comodel_name="juicy.kolkatha.roll.monthly.statement", ondelete="cascade")
    entry_date = fields.Date(string="Date")
    sale_amount = fields.Monetary(string="Sale")
    paid_amount = fields.Monetary(string="Paid")
    balance_amount = fields.Monetary(string="Balance")
    currency_id = fields.Many2one(related="wizard_id.currency_id", string="Currency")


class JuicyKolkathaRollMonthlyStatementExpenseLine(models.TransientModel):
    _name = "juicy.kolkatha.roll.monthly.statement.expense.line"
    _description = "Monthly Roll Statement - Roll Worker Expense Line"

    wizard_id = fields.Many2one(comodel_name="juicy.kolkatha.roll.monthly.statement", ondelete="cascade")
    description = fields.Char(string="Description")
    amount = fields.Monetary(string="Amount")
    currency_id = fields.Many2one(related="wizard_id.currency_id", string="Currency")
