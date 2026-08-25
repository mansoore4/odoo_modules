# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class JuicyMonthlySettlementIndirectExpenseLine(models.Model):
    """Remaining Indirect Expense settlements for the month, including
    Monthly Salary when the selected Category is flagged
    is_monthly_salary (see juicy.expense.category) - auto-creates/updates
    a linked juicy.employee.salary record for that Employee/Outlet/Month,
    same convention as juicy.daily.entry.expense.line's Salary/Advance
    sync.
    """
    _name = "juicy.monthly.settlement.indirect.expense.line"
    _inherit = ["juicy.monthly.settlement.line.lock.mixin"]
    _description = "Monthly Settlement - Indirect Expense Line"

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
    requires_employee = fields.Boolean(
        compute="_compute_requires_employee",
        help="True when the Category is flagged as the Monthly Salary "
             "category.",
    )
    employee_id = fields.Many2one(
        comodel_name="hr.employee",
        string="Employee",
    )
    job_id = fields.Many2one(
        comodel_name="hr.job",
        string="Job Position",
        related="employee_id.job_id",
        store=True,
    )
    employee_salary_id = fields.Many2one(
        comodel_name="juicy.employee.salary",
        string="Linked Salary Record",
        readonly=True,
        copy=False,
    )
    description = fields.Char(string="Description")
    amount = fields.Monetary(string="Amount", required=True)
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="settlement_id.currency_id",
        store=True,
    )

    @api.depends("category_id.is_monthly_salary")
    def _compute_requires_employee(self):
        for rec in self:
            rec.requires_employee = bool(rec.category_id.is_monthly_salary)

    @api.constrains("category_id", "employee_id")
    def _check_monthly_salary_employee(self):
        for rec in self:
            if rec.requires_employee and not rec.employee_id:
                raise ValidationError(_(
                    "Select an Employee for the '%s' expense line since "
                    "its category is marked as the Monthly Salary category."
                ) % (rec.description or rec.category_id.name))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        for line in lines:
            line._sync_monthly_salary()
        return lines

    def write(self, vals):
        res = super().write(vals)
        if {"category_id", "employee_id", "amount", "description"} & set(vals):
            for line in self:
                line._sync_monthly_salary()
        return res

    def _sync_monthly_salary(self):
        self.ensure_one()
        if self.category_id.is_monthly_salary and self.amount:
            vals = {
                "employee_id": self.employee_id.id,
                "position": self.job_id.name,
                "company_id": self.company_id.id,
                "month_year": self.settlement_id.month_year,
                "basic_salary": self.amount,
                "this_month_salary": self.amount,
                "remarks": self.description,
            }
            if self.employee_salary_id:
                self.employee_salary_id.write(vals)
            else:
                self.employee_salary_id = self.env["juicy.employee.salary"].create(vals).id
        elif self.employee_salary_id and not self.category_id.is_monthly_salary:
            stale = self.employee_salary_id
            self.employee_salary_id = False
            stale.unlink()
