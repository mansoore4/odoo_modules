# -*- coding: utf-8 -*-
from odoo import api, fields, models


class JuicyEmployeeSalary(models.Model):
    """Monthly salary master per employee per outlet (Section 15.1)."""
    _name = "juicy.employee.salary"
    _description = "Monthly Employee Salary"
    _order = "month_year desc, company_id"

    employee_id = fields.Many2one(
        comodel_name="hr.employee",
        string="Employee",
    )
    employee_name = fields.Char(
        string="Employee Name",
        help="Fallback free-text name when hr.employee master is not "
             "used for this outlet.",
    )
    position = fields.Char(string="Position")
    department_id = fields.Many2one(
        comodel_name="hr.department",
        string="Department",
        related="employee_id.department_id",
        store=True,
        help="Used to group this outlet/month's Salary sheet into "
             "sections (Kitchen Staff, Roll, Counter Staff, ...), same "
             "as the client's sheet.",
    )
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Outlet",
        required=True,
        default=lambda self: self.env.company,
    )
    month_year = fields.Date(
        string="Month/Year",
        required=True,
        help="Use the first day of the month to represent the period.",
    )
    basic_salary = fields.Monetary(string="Salary")
    this_month_salary = fields.Monetary(
        string="This Month Salary",
        help="Actual amount earned this month, pro-rated for partial "
             "days worked (see Remarks, e.g. '21 days working') - "
             "defaults to Salary and is editable.",
    )
    remarks = fields.Char(string="Remarks")
    advance_deducted = fields.Monetary(
        string="Advance Deducted (this month)",
        compute="_compute_advance_deducted",
        store=True,
        help="Live preview of the outstanding balance on this employee's "
             "open Salary Advance(s) while Draft. Confirming this record "
             "actually deducts it - creating repayment lines against "
             "those Salary Advance records so their status updates to "
             "Fully Repaid - after which this figure is locked in.",
    )
    net_payable_salary = fields.Monetary(
        string="Net Payable Salary",
        compute="_compute_net_payable",
        store=True,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="company_id.currency_id",
        store=True,
    )
    state = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("confirmed", "Confirmed"),
        ],
        default="draft",
        required=True,
        copy=False,
    )

    @api.onchange("employee_id")
    def _onchange_employee_id(self):
        for rec in self:
            if rec.employee_id and not rec.position:
                rec.position = rec.employee_id.job_id.name

    @api.onchange("basic_salary")
    def _onchange_basic_salary(self):
        for rec in self:
            if not rec.this_month_salary:
                rec.this_month_salary = rec.basic_salary

    @api.depends("employee_id", "employee_name", "company_id", "month_year")
    def _compute_advance_deducted(self):
        Advance = self.env["juicy.salary.advance"]
        for rec in self:
            if not rec.month_year:
                rec.advance_deducted = 0.0
                continue
            domain = [
                ("company_id", "=", rec.company_id.id),
                ("status", "=", "open"),
            ]
            if rec.employee_id:
                domain.append(("employee_id", "=", rec.employee_id.id))
            elif rec.employee_name:
                domain.append(("employee_name", "=", rec.employee_name))
            else:
                rec.advance_deducted = 0.0
                continue
            advances = Advance.search(domain)
            rec.advance_deducted = sum(advances.mapped("advance_amount")) - sum(
                advances.mapped("amount_repaid")
            )

    @api.depends("this_month_salary", "advance_deducted")
    def _compute_net_payable(self):
        for rec in self:
            rec.net_payable_salary = rec.this_month_salary - rec.advance_deducted

    def action_confirm(self):
        Advance = self.env["juicy.salary.advance"]
        for rec in self:
            if rec.state == "confirmed":
                continue
            domain = [
                ("company_id", "=", rec.company_id.id),
                ("status", "=", "open"),
            ]
            if rec.employee_id:
                domain.append(("employee_id", "=", rec.employee_id.id))
            elif rec.employee_name:
                domain.append(("employee_name", "=", rec.employee_name))
            else:
                domain = None
            if domain:
                for advance in Advance.search(domain, order="advance_date"):
                    if advance.outstanding_balance > 0:
                        self.env["juicy.salary.advance.repayment"].create({
                            "advance_id": advance.id,
                            "repayment_date": rec.month_year,
                            "amount": advance.outstanding_balance,
                            "payment_mode": advance.payment_mode,
                        })
            rec.state = "confirmed"
