import { Component, useState, onWillStart } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
import { formatCurrency } from "@web/core/currency";
import { formatDate, serializeDate } from "@web/core/l10n/dates";

const { DateTime } = luxon;

const EMPTY_ENTRY = {
    juicy_sale_amount: 0,
    roll_sale_amount: 0,
    swiggy_sale_amount: 0,
    zomato_sale_amount: 0,
    other_online_sale_amount: 0,
    sales_amount: 0,
    cash_amount: 0,
    bank_amount: 0,
    card_amount: 0,
    total_collected: 0,
    collection_variance: 0,
    total_salary_advance: 0,
    total_roll_paid_amount: 0,
    net_day_result: 0,
};

export class JuicyDayDashboard extends Component {
    static template = "juicy_outlet_management.DayDashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.state = useState({
            companies: [],
            companyId: null,
            date: DateTime.local().startOf("day"),
            entry: { ...EMPTY_ENTRY },
            foodCost: null,
            monthlyFoodCost: null,
            balance: null,
            loading: true,
        });

        onWillStart(async () => {
            await this.loadCompanies();
            await this.loadDashboardData();
        });
    }

    async loadCompanies() {
        const context = this.props.action?.context || {};
        const companies = await this.orm.searchRead(
            "res.company",
            [],
            ["id", "name", "juicy_outlet_sequence", "currency_id"],
            { order: "juicy_outlet_sequence, name" }
        );
        this.state.companies = companies;
        const requestedId = context.default_company_id || context.active_id;
        this.state.companyId =
            (requestedId && companies.some((c) => c.id === requestedId) && requestedId) ||
            (companies.length ? companies[0].id : null);
    }

    get currentCompany() {
        return this.state.companies.find((c) => c.id === this.state.companyId);
    }

    get currencyId() {
        return this.currentCompany?.currency_id?.[0];
    }

    formatAmount(value) {
        return formatCurrency(value || 0, this.currencyId);
    }

    formatDateLabel() {
        return formatDate(this.state.date);
    }

    foodCostClass(pct) {
        if (pct === null || pct === undefined) {
            return "o_juicy_tile_muted";
        }
        if (pct > 40) {
            return "o_juicy_tile_danger";
        }
        if (pct >= 35) {
            return "o_juicy_tile_warning";
        }
        return "o_juicy_tile_success";
    }

    async onCompanyChange(ev) {
        this.state.companyId = parseInt(ev.target.value);
        await this.loadDashboardData();
    }

    async onDateChange(ev) {
        if (ev.target.value && ev.target.value !== this.state.date.toISODate()) {
            this.state.date = DateTime.fromISO(ev.target.value);
            await this.loadDashboardData();
        }
    }

    async goToToday() {
        this.state.date = DateTime.local().startOf("day");
        await this.loadDashboardData();
    }

    async loadDashboardData() {
        if (!this.state.companyId) {
            return;
        }
        this.state.loading = true;
        const dateStr = serializeDate(this.state.date);
        const monthStartStr = serializeDate(this.state.date.startOf("month"));

        const [entries, foodCostRows, monthlyFoodCostRows, balanceRows] = await Promise.all([
            this.orm.searchRead(
                "juicy.daily.entry",
                [["company_id", "=", this.state.companyId], ["entry_date", "=", dateStr]],
                Object.keys(EMPTY_ENTRY),
                { limit: 1 }
            ),
            this.orm.searchRead(
                "juicy.food.cost.daily.report",
                [["company_id", "=", this.state.companyId], ["entry_date", "=", dateStr]],
                ["food_cost_percent", "target_food_cost_percent"],
                { limit: 1 }
            ),
            this.orm.searchRead(
                "juicy.food.cost.monthly.report",
                [["company_id", "=", this.state.companyId], ["month_year", "=", monthStartStr]],
                ["food_cost_percent", "target_food_cost_percent"],
                { limit: 1 }
            ),
            this.orm.searchRead(
                "juicy.outlet.current.balance",
                [["company_id", "=", this.state.companyId]],
                ["cash_balance", "bank_balance", "as_of_date"],
                { limit: 1 }
            ),
        ]);

        this.state.entry = entries.length ? entries[0] : { ...EMPTY_ENTRY };
        this.state.foodCost = foodCostRows.length ? foodCostRows[0] : null;
        this.state.monthlyFoodCost = monthlyFoodCostRows.length ? monthlyFoodCostRows[0] : null;
        this.state.balance = balanceRows.length ? balanceRows[0] : null;
        this.state.loading = false;
    }

    async openDailyEntry() {
        if (!this.state.entry.id) {
            return;
        }
        await this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "juicy.daily.entry",
            res_id: this.state.entry.id,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("juicy_day_dashboard", JuicyDayDashboard);
