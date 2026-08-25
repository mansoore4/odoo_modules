# -*- coding: utf-8 -*-
import itertools

from odoo import models


def _build_salary_groups(salaries):
    """Group Monthly Employee Salary records by Outlet/Month and then by
    Department, mirroring the client's Salary sheet sections (Kitchen
    Staff, Roll, Counter Staff, ...) with one grand total per
    Outlet/Month. Shared by both the Employee Salary report and the
    Monthly Settlement report (see ReportJuicySettlementSalary below).
    """
    ordered = salaries.sorted(lambda r: (
        r.company_id.name or "",
        r.month_year or "",
        not r.department_id,
        r.department_id.name or "",
        r.position or "",
        r.id,
    ))
    empty = salaries.browse()

    groups = []
    for (company, month_year), month_lines in itertools.groupby(
        ordered, key=lambda r: (r.company_id, r.month_year)
    ):
        month_lines = sum(month_lines, empty)
        departments = [
            {"name": department.name or "Other", "lines": sum(dept_lines, empty)}
            for department, dept_lines in itertools.groupby(
                month_lines, key=lambda r: r.department_id
            )
        ]
        groups.append({
            "company_name": company.display_name,
            "month_label": month_year.strftime("%B %Y") if month_year else "",
            "departments": departments,
            "currency_id": month_lines[:1].currency_id,
            "total_this_month_salary": sum(month_lines.mapped("this_month_salary")),
            "total_advance_deducted": sum(month_lines.mapped("advance_deducted")),
            "total_net_payable_salary": sum(month_lines.mapped("net_payable_salary")),
        })
    return groups


class ReportJuicyEmployeeSalary(models.AbstractModel):
    """Monthly Salary Statement, printed from the Employee Salary list
    itself (select the rows for one Outlet/Month and Print).
    """
    _name = "report.juicy_outlet_management.report_juicy_employee_salary"
    _description = "Monthly Salary Statement Report"

    def _get_report_values(self, docids, data=None):
        salaries = self.env["juicy.employee.salary"].browse(docids)
        return {
            "doc_ids": docids,
            "doc_model": "juicy.employee.salary",
            "docs": salaries,
            "groups": _build_salary_groups(salaries),
        }


class ReportJuicySettlementSalary(models.AbstractModel):
    """Same Monthly Salary Statement, printed from a Monthly Settlement
    record instead - looks up that record's Outlet/Month Salary records
    and renders them with the same grouped template (see
    report_juicy_employee_salary.xml, reused via t-call).
    """
    _name = "report.juicy_outlet_management.report_juicy_settlement_salary"
    _description = "Monthly Salary Statement Report (from Monthly Settlement)"

    def _get_report_values(self, docids, data=None):
        settlements = self.env["juicy.monthly.settlement"].browse(docids)
        Salary = self.env["juicy.employee.salary"]
        salaries = Salary
        for settlement in settlements:
            month_start, month_end = settlement._get_statement_month_range()
            if not month_start:
                continue
            salaries |= Salary.search([
                ("company_id", "=", settlement.company_id.id),
                ("month_year", ">=", month_start),
                ("month_year", "<", month_end),
            ])
        return {
            "doc_ids": docids,
            "doc_model": "juicy.monthly.settlement",
            "docs": settlements,
            "groups": _build_salary_groups(salaries),
        }
