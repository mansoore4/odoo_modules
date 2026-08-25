# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class JuicyDailyEntryExpenseLine(models.Model):
    """Direct and indirect expense lines (type flag distinguishes) -
    used for both the "Direct Expenses" and "Indirect Expenses" tabs on
    the Daily Entry.
    """
    _name = "juicy.daily.entry.expense.line"
    _description = "Daily Direct/Indirect Expense Line"

    daily_entry_id = fields.Many2one(
        comodel_name="juicy.daily.entry",
        string="Daily Entry",
        required=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        related="daily_entry_id.company_id", store=True, string="Outlet",
    )
    expense_type = fields.Selection(
        selection=[
            ("direct", "Direct"),
            ("indirect", "Indirect"),
        ],
        required=True,
        default="direct",
    )
    category_id = fields.Many2one(
        comodel_name="juicy.expense.category",
        string="Category",
        help="Configurable expense category master (Configuration > "
             "Expense Categories) - Admin can create/edit new categories "
             "inline without developer involvement.",
    )
    requires_employee = fields.Boolean(
        compute="_compute_requires_employee",
        string="Requires Employee",
        help="True when Category is the Salary/Advance or Overtime "
             "category.",
    )
    employee_id = fields.Many2one(
        comodel_name="hr.employee",
        string="Employee",
        help="Required when Category is the Salary/Advance or Overtime "
             "category. Salary/Advance also auto-creates/updates a "
             "linked Salary Advance record.",
    )
    job_id = fields.Many2one(
        comodel_name="hr.job",
        string="Job Position",
        related="employee_id.job_id",
        store=True,
    )
    salary_advance_id = fields.Many2one(
        comodel_name="juicy.salary.advance",
        string="Linked Salary Advance Record",
        readonly=True,
        copy=False,
    )
    description = fields.Char(string="Remarks")
    amount = fields.Monetary(string="Amount", required=True)
    payment_mode = fields.Selection(
        selection=[
            ("cash", "Cash"),
            ("card", "Card"),
            ("bank", "Bank"),
        ],
        default="bank",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="daily_entry_id.currency_id",
        store=True,
    )

    @api.depends("category_id.is_salary_advance", "category_id.is_overtime")
    def _compute_requires_employee(self):
        for rec in self:
            rec.requires_employee = bool(
                rec.category_id.is_salary_advance or rec.category_id.is_overtime
            )

    @api.constrains("category_id", "employee_id")
    def _check_salary_advance_employee(self):
        for rec in self:
            if rec.requires_employee and not rec.employee_id:
                raise ValidationError(_(
                    "Select an Employee for the '%s' expense line since "
                    "its category is marked as the Salary/Advance or "
                    "Overtime category."
                ) % (rec.description or rec.category_id.name))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        for line in lines:
            line._sync_salary_advance()
        return lines

    def write(self, vals):
        res = super().write(vals)
        if {"category_id", "employee_id", "amount",
            "payment_mode", "description"} & set(vals):
            for line in self:
                line._sync_salary_advance()
        return res

    def _sync_salary_advance(self):
        self.ensure_one()
        if self.category_id.is_salary_advance and self.amount:
            vals = {
                "employee_id": self.employee_id.id,
                "company_id": self.company_id.id,
                "advance_date": self.daily_entry_id.entry_date,
                "advance_amount": self.amount,
                "payment_mode": "cash" if self.payment_mode == "cash" else "bank",
                "reason": self.description,
            }
            if self.salary_advance_id:
                self.salary_advance_id.write(vals)
            else:
                self.salary_advance_id = self.env["juicy.salary.advance"].create(vals).id
        elif self.salary_advance_id and not self.category_id.is_salary_advance:
            stale = self.salary_advance_id
            self.salary_advance_id = False
            stale.unlink()
