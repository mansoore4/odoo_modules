# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class JuicyDailyEntry(models.Model):
    """Single master daily-entry document per outlet per date (Section 5).
    All other sections (purchases, outsourcing, expenses, salary
    advances) are entered as line items inside this one document.
    """
    _name = "juicy.daily.entry"
    _description = "Daily Outlet Summary Entry"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "entry_date desc, company_id"
    _rec_name = "display_name"

    # ---------------------------------------------------------------
    # Header
    # ---------------------------------------------------------------
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Outlet",
        required=True,
        default=lambda self: self.env.company,
        tracking=True,
        help="Defaults to the user's current company; restricted per "
             "accountant via standard multi-company access if needed.",
    )
    entry_date = fields.Date(
        string="Date",
        required=True,
        default=fields.Date.context_today,
        tracking=True,
    )
    display_name = fields.Char(compute="_compute_display_name", store=True)

    # --- Sales (what was actually sold - Section 9 / dashboard)
    juicy_sale_amount = fields.Monetary(string="Juicy / Dine-in Sale")
    roll_sale_amount = fields.Monetary(string="Kolkatha Roll Sale")
    sales_amount = fields.Monetary(
        string="Total Sales",
        compute="_compute_sales_amount",
        store=True,
        help="Juicy + Roll. Swiggy/Zomato/Other Online are not additional "
             "sales - they're payment channels through which part of "
             "this same total is received (see Payment Received by "
             "Method below), same as Cash/Card/Bank.",
    )

    # --- Payment received by method (must add up to Total Sales)
    cash_amount = fields.Monetary(string="Cash")
    bank_amount = fields.Monetary(string="Bank Transfer")
    card_amount = fields.Monetary(string="Card")
    swiggy_sale_amount = fields.Monetary(string="Swiggy")
    zomato_sale_amount = fields.Monetary(string="Zomato")
    other_online_sale_amount = fields.Monetary(
        string="Other Online Delivery Platforms",
        help="Payment received via online delivery platforms other than "
             "Swiggy/Zomato (e.g. Magicpin, ONDC aggregators, etc.).",
    )
    total_collected = fields.Monetary(
        string="Total Collected",
        compute="_compute_total_collected",
        store=True,
        help="Cash + Card + Bank Transfer + Swiggy + Zomato + Other "
             "Online Platforms - every channel through which the day's "
             "sale money was received.",
    )
    collection_variance = fields.Monetary(
        string="A/C Tally Variance",
        compute="_compute_total_collected",
        store=True,
        help="Total Collected across all payment methods minus Total "
             "Sales. Positive means more was collected than sold "
             "(surplus/excess); negative means a shortfall. Should be "
             "zero once every channel's amount for the day is fully "
             "recorded.",
    )

    # --- Line tabs
    roll_payment_line_ids = fields.One2many(
        comodel_name="juicy.daily.entry.roll.payment.line",
        inverse_name="daily_entry_id",
        string="Kolkatha Roll Payments",
    )
    direct_expense_line_ids = fields.One2many(
        comodel_name="juicy.daily.entry.expense.line",
        inverse_name="daily_entry_id",
        string="Direct Expenses",
        domain=[("expense_type", "=", "direct")],
        context={"default_expense_type": "direct"},
    )
    indirect_expense_line_ids = fields.One2many(
        comodel_name="juicy.daily.entry.expense.line",
        inverse_name="daily_entry_id",
        string="Indirect Expenses",
        domain=[("expense_type", "=", "indirect")],
        context={"default_expense_type": "indirect"},
    )
    salary_line_ids = fields.One2many(
        comodel_name="juicy.daily.entry.salary.line",
        inverse_name="daily_entry_id",
        string="Salary / Advance",
    )

    # --- Computed totals
    total_roll_paid_amount = fields.Monetary(
        string="Total Paid to Roll",
        compute="_compute_totals",
        store=True,
        help="Sum of the Kolkatha Roll Payments lines for the day.",
    )
    roll_balance_amount = fields.Monetary(
        string="Kolkatha Roll Balance",
        compute="_compute_totals",
        store=True,
        help="Kolkatha Roll Sale minus Total Paid to Roll - the amount "
             "still owed to the Roll expense team for the day.",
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
    total_salary_advance = fields.Monetary(
        string="Total Salary & Advance",
        compute="_compute_totals",
        store=True,
    )
    net_day_result = fields.Monetary(
        string="Net Day Result",
        compute="_compute_totals",
        store=True,
        help="Sales - (Paid to Roll + Direct + Indirect Expenses + "
             "Salary/Advance).",
    )
    food_cost_percentage = fields.Float(
        string="Food Cost %",
        compute="_compute_totals",
        store=True,
        digits=(16, 2),
        help="Total Direct Expenses divided by Juicy / Dine-in Sale "
             "(excluding Kolkatha Roll), expressed as a percentage.",
    )

    # --- Today's Cash/Bank/Card reconciliation (Allocation)
    cash_balance_after_expenses = fields.Monetary(
        string="Cash in Hand (After Expenses)",
        compute="_compute_balances_after_expenses",
        store=True,
        help="Cash collected today minus every cash-mode Direct/Indirect "
             "Expense, Salary/Advance and Kolkatha Roll Payment - the "
             "cash that should physically remain in hand at close.",
    )
    bank_balance_after_expenses = fields.Monetary(
        string="Bank Balance (After Expenses)",
        compute="_compute_balances_after_expenses",
        store=True,
        help="Bank Transfer collected today minus every bank-mode "
             "Direct/Indirect Expense, Salary/Advance and Kolkatha Roll "
             "Payment.",
    )
    card_balance_after_expenses = fields.Monetary(
        string="Card Balance (After Expenses)",
        compute="_compute_balances_after_expenses",
        store=True,
        help="Card collected today minus every card-mode Direct/Indirect "
             "Expense and Kolkatha Roll Payment (Salary/Advance has no "
             "Card payment mode).",
    )
    ac_tally_other_expense = fields.Monetary(
        string="Other Expense / Salary / Advance",
        compute="_compute_ac_tally_total",
        store=True,
        help="Indirect Expenses + Salary/Advance for the day.",
    )
    ac_tally_total = fields.Monetary(
        string="Today Sale Reconciliation (Allocation)",
        compute="_compute_ac_tally_total",
        store=True,
        help="Sum of the A/c. Tally section for today: Direct Expenses + "
             "Other Expense/Salary/Advance + Paid to Roll + Swiggy + "
             "Zomato + Other Online Sale + Cash/Bank/Card Balance (After "
             "Expenses).",
    )

    cash_balance_mtd = fields.Monetary(
        string="Cash in Hand (Month to Date)",
        compute="_compute_month_to_date_balances",
        help="Running total of Cash in Hand (After Expenses) for this "
             "outlet, from the 1st of the entry's month through this "
             "date.",
    )
    bank_balance_mtd = fields.Monetary(
        string="Bank Balance (Month to Date)",
        compute="_compute_month_to_date_balances",
        help="Running total of Bank Balance (After Expenses) for this "
             "outlet, from the 1st of the entry's month through this "
             "date.",
    )
    card_balance_mtd = fields.Monetary(
        string="Card Balance (Month to Date)",
        compute="_compute_month_to_date_balances",
        help="Running total of Card Balance (After Expenses) for this "
             "outlet, from the 1st of the entry's month through this "
             "date.",
    )
    direct_expenses_mtd = fields.Monetary(
        string="Direct Expenses (Month to Date)",
        compute="_compute_month_to_date_balances",
        help="Running total of Total Direct Expenses for this outlet, "
             "from the 1st of the entry's month through this date.",
    )
    indirect_expenses_mtd = fields.Monetary(
        string="Indirect Expenses (Month to Date)",
        compute="_compute_month_to_date_balances",
        help="Running total of Total Indirect Expenses for this outlet, "
             "from the 1st of the entry's month through this date.",
    )
    roll_paid_mtd = fields.Monetary(
        string="Paid to Roll (Month to Date)",
        compute="_compute_month_to_date_balances",
        help="Running total of Total Paid to Roll for this outlet, "
             "from the 1st of the entry's month through this date.",
    )
    swiggy_sale_mtd = fields.Monetary(
        string="Swiggy (Month to Date)",
        compute="_compute_month_to_date_balances",
        help="Running total of Swiggy sale amount for this outlet, "
             "from the 1st of the entry's month through this date.",
    )
    zomato_sale_mtd = fields.Monetary(
        string="Zomato (Month to Date)",
        compute="_compute_month_to_date_balances",
        help="Running total of Zomato sale amount for this outlet, "
             "from the 1st of the entry's month through this date.",
    )
    other_online_sale_mtd = fields.Monetary(
        string="Other Online (Month to Date)",
        compute="_compute_month_to_date_balances",
        help="Running total of Other Online Delivery Platforms sale "
             "amount for this outlet, from the 1st of the entry's month "
             "through this date.",
    )
    juicy_sale_mtd = fields.Monetary(
        string="Juicy / Dine-in Sale (Month to Date)",
        compute="_compute_month_to_date_balances",
        help="Running total of Juicy / Dine-in Sale for this outlet, "
             "from the 1st of the entry's month through this date.",
    )
    food_cost_percentage_mtd = fields.Float(
        string="Food Cost % (Month to Date)",
        compute="_compute_month_to_date_balances",
        digits=(16, 2),
        help="Direct Expenses (Month to Date) divided by Juicy / "
             "Dine-in Sale (Month to Date), from the 1st of the entry's "
             "month through this date.",
    )

    remarks = fields.Text(string="Remarks")
    entered_by = fields.Many2one(
        comodel_name="res.users",
        string="Entered By",
        default=lambda self: self.env.user,
        readonly=True,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="company_id.currency_id",
        store=True,
    )

    _outlet_date_uniq = models.Constraint(
        "unique(company_id, entry_date)",
        "A Daily Entry already exists for this outlet and date.",
    )

    # ---------------------------------------------------------------
    # Computes
    # ---------------------------------------------------------------
    @api.depends("company_id", "entry_date")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = "%s - %s" % (
                rec.company_id.display_name or _("Outlet"),
                rec.entry_date or "",
            )

    @api.depends("juicy_sale_amount", "roll_sale_amount")
    def _compute_sales_amount(self):
        for rec in self:
            rec.sales_amount = rec.juicy_sale_amount + rec.roll_sale_amount

    @api.depends(
        "cash_amount", "card_amount", "bank_amount",
        "swiggy_sale_amount", "zomato_sale_amount", "other_online_sale_amount",
        "sales_amount",
    )
    def _compute_total_collected(self):
        for rec in self:
            rec.total_collected = (
                rec.cash_amount
                + rec.card_amount
                + rec.bank_amount
                + rec.swiggy_sale_amount
                + rec.zomato_sale_amount
                + rec.other_online_sale_amount
            )
            rec.collection_variance = rec.total_collected - rec.sales_amount

    @api.depends(
        "roll_payment_line_ids.amount",
        "direct_expense_line_ids.amount",
        "indirect_expense_line_ids.amount",
        "salary_line_ids.advance_amount",
        "sales_amount",
        "roll_sale_amount",
        "juicy_sale_amount",
    )
    def _compute_totals(self):
        for rec in self:
            rec.total_roll_paid_amount = sum(
                rec.roll_payment_line_ids.mapped("amount")
            )
            rec.roll_balance_amount = rec.roll_sale_amount - rec.total_roll_paid_amount
            rec.total_direct_expenses = sum(
                rec.direct_expense_line_ids.mapped("amount")
            )
            rec.total_indirect_expenses = sum(
                rec.indirect_expense_line_ids.mapped("amount")
            )
            rec.total_salary_advance = sum(
                rec.salary_line_ids.mapped("advance_amount")
            )
            rec.net_day_result = rec.sales_amount - (
                rec.total_roll_paid_amount
                + rec.total_direct_expenses
                + rec.total_indirect_expenses
                + rec.total_salary_advance
            )
            rec.food_cost_percentage = (
                (rec.total_direct_expenses / rec.juicy_sale_amount) * 100
                if rec.juicy_sale_amount
                else 0.0
            )

    @api.depends(
        "cash_amount", "bank_amount", "card_amount",
        "direct_expense_line_ids.amount", "direct_expense_line_ids.payment_mode",
        "indirect_expense_line_ids.amount", "indirect_expense_line_ids.payment_mode",
        "salary_line_ids.advance_amount", "salary_line_ids.payment_mode",
        "roll_payment_line_ids.amount", "roll_payment_line_ids.payment_mode",
    )
    def _compute_balances_after_expenses(self):
        for rec in self:
            expense_lines = rec.direct_expense_line_ids + rec.indirect_expense_line_ids
            cash_out = (
                sum(expense_lines.filtered(lambda l: l.payment_mode == "cash").mapped("amount"))
                + sum(rec.salary_line_ids.filtered(lambda l: l.payment_mode == "cash").mapped("advance_amount"))
                + sum(rec.roll_payment_line_ids.filtered(lambda l: l.payment_mode == "cash").mapped("amount"))
            )
            bank_out = (
                sum(expense_lines.filtered(lambda l: l.payment_mode == "bank").mapped("amount"))
                + sum(rec.salary_line_ids.filtered(lambda l: l.payment_mode == "bank").mapped("advance_amount"))
                + sum(rec.roll_payment_line_ids.filtered(lambda l: l.payment_mode == "bank").mapped("amount"))
            )
            card_out = (
                sum(expense_lines.filtered(lambda l: l.payment_mode == "card").mapped("amount"))
                + sum(rec.roll_payment_line_ids.filtered(lambda l: l.payment_mode == "card").mapped("amount"))
            )
            rec.cash_balance_after_expenses = rec.cash_amount - cash_out
            rec.bank_balance_after_expenses = rec.bank_amount - bank_out
            rec.card_balance_after_expenses = rec.card_amount - card_out

    @api.depends(
        "total_direct_expenses", "total_indirect_expenses",
        "total_salary_advance", "total_roll_paid_amount",
        "swiggy_sale_amount", "zomato_sale_amount", "other_online_sale_amount",
        "cash_balance_after_expenses", "bank_balance_after_expenses",
        "card_balance_after_expenses",
    )
    def _compute_ac_tally_total(self):
        for rec in self:
            rec.ac_tally_other_expense = (
                rec.total_indirect_expenses + rec.total_salary_advance
            )
            rec.ac_tally_total = (
                rec.total_direct_expenses
                + rec.ac_tally_other_expense
                + rec.total_roll_paid_amount
                + rec.swiggy_sale_amount
                + rec.zomato_sale_amount
                + rec.other_online_sale_amount
                + rec.cash_balance_after_expenses
                + rec.bank_balance_after_expenses
                + rec.card_balance_after_expenses
            )

    @api.depends(
        "company_id", "entry_date",
        "cash_balance_after_expenses", "bank_balance_after_expenses",
        "card_balance_after_expenses",
        "total_direct_expenses", "total_indirect_expenses",
        "total_roll_paid_amount",
        "swiggy_sale_amount", "zomato_sale_amount", "other_online_sale_amount",
        "juicy_sale_amount",
    )
    def _compute_month_to_date_balances(self):
        for rec in self:
            if not rec.company_id or not rec.entry_date:
                rec.cash_balance_mtd = rec.bank_balance_mtd = rec.card_balance_mtd = 0.0
                rec.direct_expenses_mtd = rec.indirect_expenses_mtd = 0.0
                rec.roll_paid_mtd = 0.0
                rec.swiggy_sale_mtd = rec.zomato_sale_mtd = rec.other_online_sale_mtd = 0.0
                rec.juicy_sale_mtd = 0.0
                rec.food_cost_percentage_mtd = 0.0
                continue
            month_start = rec.entry_date.replace(day=1)
            entries = self.search([
                ("company_id", "=", rec.company_id.id),
                ("entry_date", ">=", month_start),
                ("entry_date", "<=", rec.entry_date),
            ])
            rec.cash_balance_mtd = sum(entries.mapped("cash_balance_after_expenses"))
            rec.bank_balance_mtd = sum(entries.mapped("bank_balance_after_expenses"))
            rec.card_balance_mtd = sum(entries.mapped("card_balance_after_expenses"))
            rec.direct_expenses_mtd = sum(entries.mapped("total_direct_expenses"))
            rec.indirect_expenses_mtd = sum(entries.mapped("total_indirect_expenses"))
            rec.roll_paid_mtd = sum(entries.mapped("total_roll_paid_amount"))
            rec.swiggy_sale_mtd = sum(entries.mapped("swiggy_sale_amount"))
            rec.zomato_sale_mtd = sum(entries.mapped("zomato_sale_amount"))
            rec.other_online_sale_mtd = sum(entries.mapped("other_online_sale_amount"))
            rec.juicy_sale_mtd = sum(entries.mapped("juicy_sale_amount"))
            rec.food_cost_percentage_mtd = (
                (rec.direct_expenses_mtd / rec.juicy_sale_mtd) * 100
                if rec.juicy_sale_mtd
                else 0.0
            )

    @api.model_create_multi
    def create(self, vals_list):
        return super(
            JuicyDailyEntry, self.with_context(tracking_disable=True, mail_notrack=True)
        ).create(vals_list)

    def write(self, vals):
        return super(
            JuicyDailyEntry, self.with_context(tracking_disable=True, mail_notrack=True)
        ).write(vals)
