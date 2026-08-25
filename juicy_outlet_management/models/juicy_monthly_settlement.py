# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class JuicyMonthlySettlement(models.Model):
    """Monthly settlement per outlet - the monthly true-up that doesn't
    belong in a Daily Entry: the Kolkatha Roll worker's royalty payout,
    Swiggy/Zomato payment corrections, expenses missed on a given day,
    and monthly salary. Feeds juicy.kolkatha.roll.pl.report and
    juicy.branch.pl.report as the source of the monthly Roll royalty %
    (replacing the old juicy.outsourced.product.outlet.config, which was
    static config nobody used) and of the settlement expense/deduction
    totals folded into the Monthly Branch-wise P&L.
    """
    _name = "juicy.monthly.settlement"
    _description = "Monthly Settlement"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "month_year desc, company_id"
    _rec_name = "display_name"

    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Outlet",
        required=True,
        default=lambda self: self.env.company,
        tracking=True,
    )
    month_year = fields.Date(
        string="Month",
        required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1),
        tracking=True,
        help="Any date within the settlement month - normalized to the "
             "1st on change.",
    )
    display_name = fields.Char(compute="_compute_display_name", store=True)
    roll_royalty_percent = fields.Float(
        string="Roll Royalty %",
        required=True,
        default=0.0,
        help="% of this month's Kolkatha Roll sale payable to the roll "
             "worker, entered manually each month.",
    )

    roll_expense_line_ids = fields.One2many(
        comodel_name="juicy.monthly.settlement.roll.expense.line",
        inverse_name="settlement_id",
        string="Roll Worker Expenses",
    )
    sales_deduction_line_ids = fields.One2many(
        comodel_name="juicy.monthly.settlement.sales.deduction.line",
        inverse_name="settlement_id",
        string="Sales Deductions",
    )
    direct_expense_line_ids = fields.One2many(
        comodel_name="juicy.monthly.settlement.direct.expense.line",
        inverse_name="settlement_id",
        string="Direct Expenses",
    )
    indirect_expense_line_ids = fields.One2many(
        comodel_name="juicy.monthly.settlement.indirect.expense.line",
        inverse_name="settlement_id",
        string="Indirect Expenses",
    )

    total_roll_worker_expenses = fields.Monetary(
        string="Total Roll Worker Expenses",
        compute="_compute_totals",
        store=True,
    )
    total_sales_deductions = fields.Monetary(
        string="Total Sales Deductions",
        compute="_compute_totals",
        store=True,
        help="Sum of Sales Deduction lines (positive = extra received, "
             "negative = shortfall/deduction).",
    )
    total_direct_expenses = fields.Monetary(
        string="Total Direct Expenses",
        compute="_compute_totals",
        store=True,
    )
    total_indirect_expenses = fields.Monetary(
        string="Total Indirect Expenses",
        compute="_compute_totals",
        store=True,
    )
    total_roll_sale_for_month = fields.Monetary(
        string="Total Roll Sale (Month)",
        compute="_compute_roll_sale_for_month",
        help="Sum of Daily Entries' Kolkatha Roll Sale for this "
             "outlet/month.",
    )
    roll_royalty_due = fields.Monetary(
        string="Roll Royalty Due",
        compute="_compute_totals",
        store=True,
        help="Total Roll Sale (Month) x Roll Royalty %.",
    )
    total_revenue_from_roll = fields.Monetary(
        string="Total Revenue from Kolkatha Roll",
        compute="_compute_totals",
        store=True,
        help="Roll Royalty Due + Total Roll Worker Expenses.",
    )
    net_settlement_result = fields.Monetary(
        string="Net Settlement Result",
        compute="_compute_totals",
        store=True,
        help="Total Revenue from Kolkatha Roll + Total Sales Deductions "
             "- Total Direct Expenses - Total Indirect Expenses.",
    )

    # ---------------------------------------------------------------
    # P&L Statement (Daily Entry side folded into this month's
    # settlement, laid out to match the client's "This Month's branch
    # P&L" sheet: Revenue from Roll / Revenue from Juicy / Direct
    # Expenses / Gross Profit / Indirect Expenses (Monthly + Daily) /
    # Net Profit).
    # ---------------------------------------------------------------
    total_juicy_sales_for_month = fields.Monetary(
        string="Juicy/Dine-in Sale (Month)",
        compute="_compute_pl_statement",
        help="Sum of Daily Entries' Juicy/Dine-in Sale for this "
             "outlet/month.",
    )
    total_revenue_from_juicy = fields.Monetary(
        string="Total Revenue from Juicy Sales",
        compute="_compute_pl_statement",
        help="Juicy/Dine-in Sale (Month) + Total Sales Deductions "
             "(Swiggy/Zomato reconciliation).",
    )
    total_daily_direct_expenses = fields.Monetary(
        string="Direct Expenses from Daily Entries (Month)",
        compute="_compute_pl_statement",
        help="Sum of this month's Daily Entry Direct Expense lines "
             "(e.g. local food cost purchases).",
    )
    daily_direct_expense_breakdown = fields.Html(
        string="Direct Expense Breakdown (Daily Entries)",
        compute="_compute_pl_statement",
    )
    statement_direct_expenses_total = fields.Monetary(
        string="Total Direct Expenses (Daily + Monthly)",
        compute="_compute_pl_statement",
        help="Direct Expenses from Daily Entries (Month) + Total "
             "Direct Expenses (this Monthly Settlement's own lines).",
    )
    statement_food_cost_percent = fields.Float(
        string="Food Cost %",
        compute="_compute_pl_statement",
        digits=(16, 2),
        help="Total Direct Expenses (Daily + Monthly) divided by "
             "Juicy/Dine-in Sale (Month).",
    )
    statement_gross_profit = fields.Monetary(
        string="Gross Profit from Total Sales",
        compute="_compute_pl_statement",
        help="Total Revenue from Kolkatha Roll + Total Revenue from "
             "Juicy Sales - Total Direct Expenses (Daily + Monthly).",
    )
    total_daily_indirect_expenses = fields.Monetary(
        string="Indirect Expenses from Daily Entries (Month)",
        compute="_compute_pl_statement",
        help="Sum of this month's Daily Entry Indirect Expense lines "
             "(excludes Salary/Advance, shown separately below).",
    )
    daily_indirect_expense_breakdown = fields.Html(
        string="Indirect Expense Breakdown (Daily Entries)",
        compute="_compute_pl_statement",
    )
    total_daily_salary_advance = fields.Monetary(
        string="Salary/Advance from Daily Entries (Month)",
        compute="_compute_pl_statement",
        help="Sum of this month's Daily Entry Salary/Advance lines "
             "(cash already paid out during the month).",
    )
    total_pending_salary_for_month = fields.Monetary(
        string="Pending Salary (Employee Register, Month)",
        compute="_compute_pl_statement",
        help="Sum of Net Payable Salary on the Employee Salary register "
             "for this outlet/month - salary owed to staff on top of "
             "what was already paid out as Salary/Advance via Daily "
             "Entries.",
    )
    total_daily_salary_expenses = fields.Monetary(
        string="Total Salary Expense (This Month)",
        compute="_compute_pl_statement",
        help="Salary/Advance from Daily Entries (Month) + Pending "
             "Salary (Employee Register, Month).",
    )
    daily_salary_breakdown = fields.Html(
        string="Salary Expense Breakdown (This Month)",
        compute="_compute_pl_statement",
    )
    statement_indirect_expenses_daily_total = fields.Monetary(
        string="Total Indirect Expenses from Daily Sales Entry Sheet",
        compute="_compute_pl_statement",
        help="Indirect Expenses from Daily Entries (Month) + Total "
             "Salary Expense (This Month).",
    )
    statement_net_profit = fields.Monetary(
        string="Net Profit of This Month",
        compute="_compute_pl_statement",
        help="Gross Profit from Total Sales - Total Indirect Expenses "
             "(this Monthly Settlement's own lines) - Total Indirect "
             "Expenses from Daily Sales Entry Sheet.",
    )

    entered_by = fields.Many2one(
        comodel_name="res.users",
        string="Entered By",
        default=lambda self: self.env.user,
        readonly=True,
    )
    state = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("confirmed", "Confirmed"),
        ],
        default="draft",
        required=True,
        tracking=True,
        copy=False,
        help="Confirming locks this outlet/month's settlement figures - "
             "required before Partner Profit Distribution can be "
             "generated for this outlet/period.",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="company_id.currency_id",
        store=True,
    )

    _outlet_month_uniq = models.Constraint(
        "unique(company_id, month_year)",
        "A Monthly Settlement already exists for this outlet and month.",
    )

    @api.onchange("month_year")
    def _onchange_month_year(self):
        for rec in self:
            if rec.month_year and rec.month_year.day != 1:
                rec.month_year = rec.month_year.replace(day=1)

    @api.depends("company_id", "month_year")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = "%s - %s" % (
                rec.company_id.display_name or _("Outlet"),
                rec.month_year.strftime("%B %Y") if rec.month_year else "",
            )

    @api.depends(
        "roll_expense_line_ids.amount",
        "sales_deduction_line_ids.amount",
        "direct_expense_line_ids.amount",
        "indirect_expense_line_ids.amount",
        "roll_royalty_percent",
        "total_roll_sale_for_month",
    )
    def _compute_totals(self):
        for rec in self:
            rec.total_roll_worker_expenses = sum(
                rec.roll_expense_line_ids.mapped("amount")
            )
            rec.total_sales_deductions = sum(
                rec.sales_deduction_line_ids.mapped("amount")
            )
            rec.total_direct_expenses = sum(
                rec.direct_expense_line_ids.mapped("amount")
            )
            rec.total_indirect_expenses = sum(
                rec.indirect_expense_line_ids.mapped("amount")
            )
            rec.roll_royalty_due = (
                rec.total_roll_sale_for_month * rec.roll_royalty_percent / 100.0
            )
            rec.total_revenue_from_roll = (
                rec.roll_royalty_due + rec.total_roll_worker_expenses
            )
            rec.net_settlement_result = (
                rec.total_revenue_from_roll
                + rec.total_sales_deductions
                - rec.total_direct_expenses
                - rec.total_indirect_expenses
            )

    @api.depends("company_id", "month_year")
    def _compute_roll_sale_for_month(self):
        for rec in self:
            entries = rec._get_month_daily_entries()
            rec.total_roll_sale_for_month = sum(entries.mapped("roll_sale_amount"))

    def _get_statement_month_range(self):
        """(month_start, month_end) for this record's outlet/month, or
        (False, False) when not yet set.
        """
        self.ensure_one()
        if not (self.company_id and self.month_year):
            return False, False
        month_start = self.month_year.replace(day=1)
        if month_start.month == 12:
            month_end = month_start.replace(year=month_start.year + 1, month=1)
        else:
            month_end = month_start.replace(month=month_start.month + 1)
        return month_start, month_end

    def _get_month_daily_entries(self):
        """Daily Entries for this record's outlet/month, used to fold
        the Daily Entry side (sales, direct/indirect expenses,
        salary/advance) into this Monthly Settlement's P&L Statement.
        """
        self.ensure_one()
        month_start, month_end = self._get_statement_month_range()
        if not month_start:
            return self.env["juicy.daily.entry"]
        return self.env["juicy.daily.entry"].search([
            ("company_id", "=", self.company_id.id),
            ("entry_date", ">=", month_start),
            ("entry_date", "<", month_end),
        ])

    def _get_sales_analysis_lines(self):
        """Sales Analysis Report rows (juicy.sales.analysis.report) for
        this Monthly Settlement's outlet/month, for the "Print > Sales
        Analysis" report on this record.
        """
        self.ensure_one()
        month_start, month_end = self._get_statement_month_range()
        if not month_start:
            return self.env["juicy.sales.analysis.report"]
        return self.env["juicy.sales.analysis.report"].search([
            ("company_id", "=", self.company_id.id),
            ("entry_date", ">=", month_start),
            ("entry_date", "<", month_end),
        ], order="entry_date")

    def _get_sales_analysis_totals(self, lines):
        """Month totals for the Sales Analysis report, formatted in
        this record's currency - Daily Food Cost % is recomputed from
        the monthly totals rather than averaged day to day, matching
        juicy.sales.analysis.report's own formula.
        """
        self.ensure_one()
        total_direct_expenses = sum(lines.mapped("total_direct_expenses"))
        total_juicy_sale = sum(lines.mapped("juicy_sale_amount"))
        return {
            "total_direct_expenses": self.currency_id.format(total_direct_expenses),
            "swiggy_sale_amount": self.currency_id.format(sum(lines.mapped("swiggy_sale_amount"))),
            "zomato_sale_amount": self.currency_id.format(sum(lines.mapped("zomato_sale_amount"))),
            "juicy_sale_amount": self.currency_id.format(total_juicy_sale),
            "roll_sale_amount": self.currency_id.format(sum(lines.mapped("roll_sale_amount"))),
            "total_sale": self.currency_id.format(sum(lines.mapped("total_sale"))),
            "daily_food_cost_percent": "%.2f" % (
                (total_direct_expenses / total_juicy_sale * 100.0)
                if total_juicy_sale else 0.0
            ),
        }

    def _group_pl_lines(self, lines, label_getter, amount_field, groups=None):
        """Group a recordset of Daily Entry expense/salary lines by
        whatever label_getter returns for each line (category name,
        salary line type, ...), adding into an existing groups dict
        when merging more than one source (e.g. Section E's Daily
        Entry Salary/Advance lines + Employee Salary register).
        """
        groups = {} if groups is None else groups
        for line in lines:
            label = label_getter(line) or _("Uncategorized")
            groups[label] = groups.get(label, 0.0) + line[amount_field]
        return groups

    def _render_pl_breakdown(self, groups):
        """Render a read-only breakdown table (Section B/C/E of the
        P&L Statement) from a {label: amount} dict.
        """
        rows = [
            {"label": label, "amount_str": self.currency_id.format(amount)}
            for label, amount in sorted(groups.items())
        ]
        return self.env["ir.qweb"]._render(
            "juicy_outlet_management.pl_statement_breakdown_table",
            {"rows": rows},
        )

    @api.depends(
        "company_id", "month_year",
        "total_revenue_from_roll", "total_sales_deductions",
        "total_direct_expenses", "total_indirect_expenses",
    )
    def _compute_pl_statement(self):
        for rec in self:
            entries = rec._get_month_daily_entries()

            rec.total_juicy_sales_for_month = sum(entries.mapped("juicy_sale_amount"))
            rec.total_revenue_from_juicy = (
                rec.total_juicy_sales_for_month + rec.total_sales_deductions
            )

            direct_lines = entries.direct_expense_line_ids
            rec.total_daily_direct_expenses = sum(direct_lines.mapped("amount"))
            rec.daily_direct_expense_breakdown = rec._render_pl_breakdown(
                rec._group_pl_lines(
                    direct_lines,
                    lambda l: l.category_id.name or l.description, "amount",
                )
            )
            rec.statement_direct_expenses_total = (
                rec.total_daily_direct_expenses + rec.total_direct_expenses
            )
            rec.statement_food_cost_percent = (
                (rec.statement_direct_expenses_total / rec.total_juicy_sales_for_month) * 100.0
                if rec.total_juicy_sales_for_month
                else 0.0
            )
            rec.statement_gross_profit = (
                rec.total_revenue_from_roll
                + rec.total_revenue_from_juicy
                - rec.statement_direct_expenses_total
            )

            indirect_lines = entries.indirect_expense_line_ids
            rec.total_daily_indirect_expenses = sum(indirect_lines.mapped("amount"))
            rec.daily_indirect_expense_breakdown = rec._render_pl_breakdown(
                rec._group_pl_lines(
                    indirect_lines,
                    lambda l: l.category_id.name or l.description, "amount",
                )
            )

            salary_lines = entries.salary_line_ids
            rec.total_daily_salary_advance = sum(salary_lines.mapped("advance_amount"))
            line_type_labels = dict(self.env["juicy.daily.entry.salary.line"]._fields["line_type"].selection)
            salary_groups = rec._group_pl_lines(
                salary_lines,
                lambda l: line_type_labels.get(l.line_type, l.line_type), "advance_amount",
            )

            month_start, month_end = rec._get_statement_month_range()
            pending_salaries = self.env["juicy.employee.salary"]
            if month_start:
                pending_salaries = pending_salaries.search([
                    ("company_id", "=", rec.company_id.id),
                    ("month_year", ">=", month_start),
                    ("month_year", "<", month_end),
                ])
            rec.total_pending_salary_for_month = sum(pending_salaries.mapped("net_payable_salary"))
            if pending_salaries:
                salary_groups[_("Pending Salary (Employee Register)")] = rec.total_pending_salary_for_month
            rec.daily_salary_breakdown = rec._render_pl_breakdown(salary_groups)

            rec.total_daily_salary_expenses = (
                rec.total_daily_salary_advance + rec.total_pending_salary_for_month
            )
            rec.statement_indirect_expenses_daily_total = (
                rec.total_daily_indirect_expenses + rec.total_daily_salary_expenses
            )
            rec.statement_net_profit = (
                rec.statement_gross_profit
                - rec.total_indirect_expenses
                - rec.statement_indirect_expenses_daily_total
            )

    def write(self, vals):
        if "state" not in vals:
            for rec in self:
                if rec.state == "confirmed":
                    raise UserError(_(
                        "This Monthly Settlement is confirmed and locked. "
                        "Reset it to Draft first if you need to make "
                        "changes."
                    ))
        return super().write(vals)

    def action_confirm(self):
        self.write({"state": "confirmed"})

    def action_reset_to_draft(self):
        self.write({"state": "draft"})
