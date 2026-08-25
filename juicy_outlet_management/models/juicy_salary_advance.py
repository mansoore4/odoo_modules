# -*- coding: utf-8 -*-
from odoo import api, fields, models


class JuicySalaryAdvance(models.Model):
    """Salary advance register with repayment tracking (Section 15.2)."""
    _name = "juicy.salary.advance"
    _description = "Salary Advance"
    _inherit = ["mail.thread"]
    _order = "advance_date desc"

    employee_id = fields.Many2one(
        comodel_name="hr.employee",
        string="Employee",
    )
    employee_name = fields.Char(string="Employee Name")
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Outlet",
        required=True,
        default=lambda self: self.env.company,
    )
    advance_date = fields.Date(string="Advance Date", required=True)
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
    reason = fields.Text(string="Reason/Remarks")
    repayment_plan = fields.Selection(
        selection=[
            ("lump_sum", "Lump Sum"),
            ("installments", "Monthly Installments"),
        ],
        default="lump_sum",
    )
    installment_count = fields.Integer(string="Number of Installments")
    repayment_line_ids = fields.One2many(
        comodel_name="juicy.salary.advance.repayment",
        inverse_name="advance_id",
        string="Repayments",
    )
    amount_repaid = fields.Monetary(
        string="Amount Repaid to Date",
        compute="_compute_amounts",
        store=True,
    )
    outstanding_balance = fields.Monetary(
        string="Outstanding Balance",
        compute="_compute_amounts",
        store=True,
    )
    status = fields.Selection(
        selection=[
            ("open", "Open"),
            ("fully_repaid", "Fully Repaid"),
        ],
        default="open",
        compute="_compute_amounts",
        store=True,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="company_id.currency_id",
        store=True,
    )

    @api.depends("advance_amount", "repayment_line_ids.amount")
    def _compute_amounts(self):
        for rec in self:
            rec.amount_repaid = sum(rec.repayment_line_ids.mapped("amount"))
            rec.outstanding_balance = rec.advance_amount - rec.amount_repaid
            rec.status = (
                "fully_repaid" if rec.outstanding_balance <= 0 else "open"
            )

    @api.model_create_multi
    def create(self, vals_list):
        return super(
            JuicySalaryAdvance, self.with_context(tracking_disable=True, mail_notrack=True)
        ).create(vals_list)

    def write(self, vals):
        return super(
            JuicySalaryAdvance, self.with_context(tracking_disable=True, mail_notrack=True)
        ).write(vals)


class JuicySalaryAdvanceRepayment(models.Model):
    """Individual repayment installment against a salary advance."""
    _name = "juicy.salary.advance.repayment"
    _description = "Salary Advance Repayment Line"

    advance_id = fields.Many2one(
        comodel_name="juicy.salary.advance",
        string="Advance",
        required=True,
        ondelete="cascade",
    )
    repayment_date = fields.Date(string="Repayment Date", required=True,
                                  default=fields.Date.context_today)
    amount = fields.Monetary(string="Amount Repaid", required=True)
    payment_mode = fields.Selection(
        selection=[
            ("cash", "Cash"),
            ("bank", "Bank"),
        ],
        string="Received Via",
        default="cash",
        required=True,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="advance_id.currency_id",
        store=True,
    )
