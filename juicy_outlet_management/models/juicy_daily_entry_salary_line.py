# -*- coding: utf-8 -*-
from odoo import api, fields, models


class JuicyDailyEntrySalaryLine(models.Model):
    """Salary/Advance tab inside the Daily Entry (Section 5). Used to
    quickly log a new advance disbursed on a given day; creates/links a
    juicy.salary.advance record rather than duplicating the data
    (Section 15.2).
    """
    _name = "juicy.daily.entry.salary.line"
    _description = "Daily Salary/Advance Quick Entry"

    daily_entry_id = fields.Many2one(
        comodel_name="juicy.daily.entry",
        string="Daily Entry",
        required=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        related="daily_entry_id.company_id", store=True, string="Outlet",
    )
    entry_date = fields.Date(
        related="daily_entry_id.entry_date", store=True, string="Date",
    )
    employee_id = fields.Many2one(
        comodel_name="hr.employee",
        string="Employee",
        help="hr.employee if the HR module is present; otherwise use "
             "employee_name below.",
    )
    employee_name = fields.Char(
        string="Employee Name",
        help="Fallback free-text name when hr.employee master is not "
             "used for this outlet.",
    )
    employee_position = fields.Char(
        string="Position",
        related="employee_id.job_title",
        help="Auto-filled from the Job Position set on the employee's "
             "HR record.",
    )
    line_type = fields.Selection(
        selection=[
            ("advance", "Advance"),
            ("overtime", "Overtime"),
        ],
        string="Type",
        default="advance",
        required=True,
        help="Advance disbursements are linked to a Salary Advance "
             "register record for repayment tracking; Overtime entries "
             "are not.",
    )
    advance_amount = fields.Monetary(string="Advance Amount", required=True)
    payment_mode = fields.Selection(
        selection=[
            ("cash", "Cash"),
            ("bank", "Bank"),
        ],
        string="Paid Via",
        default="cash",
        required=True,
    )
    reason = fields.Char(string="Reason/Remarks")
    salary_advance_id = fields.Many2one(
        comodel_name="juicy.salary.advance",
        string="Linked Salary Advance Record",
        readonly=True,
        copy=False,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="daily_entry_id.currency_id",
        store=True,
    )

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        for line in lines:
            if line.line_type == "advance" and not line.salary_advance_id and line.advance_amount:
                advance = self.env["juicy.salary.advance"].create({
                    "employee_id": line.employee_id.id,
                    "employee_name": line.employee_name,
                    "company_id": line.company_id.id,
                    "advance_date": line.entry_date,
                    "advance_amount": line.advance_amount,
                    "payment_mode": line.payment_mode,
                    "reason": line.reason,
                })
                line.salary_advance_id = advance.id
        return lines
