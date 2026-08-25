# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class JuicyExpenseCategory(models.Model):
    """Expense category master (remark #14). Replaces the hardcoded
    Selection previously on juicy.daily.entry.expense.line so an Admin
    can create/edit categories without developer involvement, per the
    original spec's Section 18 master-data requirement.
    """
    _name = "juicy.expense.category"
    _description = "Expense Category"
    _order = "sequence, name"

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    expense_type = fields.Selection(
        selection=[
            ("roll_vendor", "Roll Vendor Expense"),
            ("platform", "Platform Expense"),
            ("direct", "Direct Expense"),
            ("indirect", "Indirect Expense"),
        ],
        string="Type",
        default="indirect",
        required=True,
        help="Which Daily Entry / Monthly Settlement tab this category "
             "is available on: Direct/Indirect Expense apply to both "
             "Daily Entry and Monthly Settlement; Roll Vendor Expense "
             "and Platform Expense apply only to the Monthly "
             "Settlement's Roll Worker Expenses / Sales Deductions.",
    )
    is_salary_advance = fields.Boolean(
        string="Salary / Advance Category",
        help="Marks this as THE Salary/Advance category (only one "
             "category may be marked). Selecting it on an Indirect "
             "Expense line requires an Employee and auto-creates a "
             "linked Salary Advance record for repayment tracking.",
    )
    is_overtime = fields.Boolean(
        string="Overtime Category",
        help="Marks this as THE Overtime category (only one category "
             "may be marked). Selecting it on an Indirect Expense line "
             "requires an Employee.",
    )
    is_monthly_salary = fields.Boolean(
        string="Monthly Salary Category",
        help="Marks this as THE Monthly Salary category (only one "
             "category may be marked). Selecting it on a Monthly "
             "Settlement's Indirect Expense line requires an Employee.",
    )
    active = fields.Boolean(default=True)

    @api.constrains("is_salary_advance")
    def _check_is_salary_advance_unique(self):
        for rec in self:
            if rec.is_salary_advance and self.search_count([
                ("is_salary_advance", "=", True),
                ("id", "!=", rec.id),
            ]):
                raise ValidationError(_(
                    "Only one Expense Category can be marked as the "
                    "Salary/Advance category."
                ))

    @api.constrains("is_overtime")
    def _check_is_overtime_unique(self):
        for rec in self:
            if rec.is_overtime and self.search_count([
                ("is_overtime", "=", True),
                ("id", "!=", rec.id),
            ]):
                raise ValidationError(_(
                    "Only one Expense Category can be marked as the "
                    "Overtime category."
                ))

    @api.constrains("is_monthly_salary")
    def _check_is_monthly_salary_unique(self):
        for rec in self:
            if rec.is_monthly_salary and self.search_count([
                ("is_monthly_salary", "=", True),
                ("id", "!=", rec.id),
            ]):
                raise ValidationError(_(
                    "Only one Expense Category can be marked as the "
                    "Monthly Salary category."
                ))
