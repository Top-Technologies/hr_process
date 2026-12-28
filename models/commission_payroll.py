from collections import defaultdict

from odoo import _, api, models
from odoo.exceptions import UserError


class Payslip(models.Model):
    _inherit = 'hr.payslip'

    def _commission_data(self, lock=False):
        self.ensure_one()
        slip = self.sudo()
        if not (slip.company_id and slip.employee_id and slip.date_from and slip.date_to) or slip.credit_note:
            return set(), {}, self.env['hr.commission.approval']
        plans = self.env['sale.commission.plan'].sudo().with_context(active_test=False).search([
            ('company_id', '=', slip.company_id.id), ('commission_payroll_input', '!=', False)])
        Approval = self.env['hr.commission.approval'].sudo()
        rows = Approval.search([('company_id', '=', slip.company_id.id), ('employee_id', '=', slip.employee_id.id),
                                ('payment_date', '>=', slip.date_from), ('payment_date', '<=', slip.date_to)])
        types = plans.commission_payroll_input | rows.input_id
        if lock:
            # Also reject a manually inserted native commission when no plan is mapped.
            types |= slip.input_line_ids.input_type_id.filtered(lambda t: t.code == 'COMMISSION')
            types |= slip.line_ids.salary_rule_id.amount_other_input_id.filtered(lambda t: t.code == 'COMMISSION')
        if lock and rows:
            self.env.cr.execute('SELECT id FROM hr_commission_approval WHERE id IN %s ORDER BY id FOR UPDATE',
                                [tuple(rows.ids)])
            rows.invalidate_recordset()
        totals = defaultdict(float)
        eligible = Approval
        for row in rows:
            if row.state != 'released' or (row.payslip_id and row.payslip_id != slip):
                continue
            if row.input_id.struct_ids and slip.struct_id not in row.input_id.struct_ids:
                continue
            totals[row.input_id.id] += row.currency_id._convert(
                row.amount, slip.currency_id, company=slip.company_id, date=slip.date_to)
            eligible |= row
        return set(types.ids), {k: v for k, v in totals.items() if v}, eligible

    def _refresh_commission_inputs(self):
        for slip in self.filtered(lambda s: s.state == 'draft'):
            managed, totals, _rows = slip._commission_data()
            if not managed:
                continue
            old = slip.input_line_ids.filtered(lambda line: line.input_type_id.id in managed)
            if len(old) == len(totals) and {l.input_type_id.id: l.amount for l in old} == totals:
                continue
            lines = slip.input_line_ids - old
            for key, amount in totals.items():
                lines |= self.env['hr.payslip.input'].new({'input_type_id': key, 'amount': amount,
                                                          'payslip_id': slip.id})
            slip.input_line_ids = lines

    def _compute_input_line_ids(self):
        result = super()._compute_input_line_ids()
        self._refresh_commission_inputs()
        return result

    def compute_sheet(self):
        self._refresh_commission_inputs()
        return super().compute_sheet()

    def _claim_commissions(self):
        for slip in self.sorted('id'):
            managed, totals, rows = slip._commission_data(lock=True)
            if not managed:
                continue
            inputs = slip.input_line_ids.filtered(lambda l: l.input_type_id.id in managed)
            actual = {l.input_type_id.id: l.amount for l in inputs}
            if len(inputs) != len(actual) or actual.keys() != totals.keys() or any(
                    slip.currency_id.compare_amounts(actual[k], v) for k, v in totals.items()):
                raise UserError(_('Unreleased, duplicate or stale commission. Recompute the payslip before confirmation.'))
            earnings = slip.sudo().line_ids.filtered(lambda l: l.salary_rule_id.amount_select == 'input')
            for key in managed:
                lines = earnings.filtered(lambda l: l.salary_rule_id.amount_other_input_id.id == key)
                if len(lines) > 1 or slip.currency_id.compare_amounts(sum(lines.mapped('total')), totals.get(key, 0)):
                    raise UserError(_('Commission earnings do not match the release. Check the salary rule and recompute.'))
            for row in rows:
                row._mark_paid_on(slip)

    def write(self, vals):
        if vals.get('state') in ('validated', 'paid'):
            self.check_access('write')
            # Existing confirmed payslips predate approval history and must remain payable.
            confirming = self.filtered(lambda s: s.state not in ('validated', 'paid'))
            with self.env.cr.savepoint():
                result = super().write(vals)
                confirming._claim_commissions()
                return result
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        slips = super().create(vals_list)
        slips.filtered(lambda s: s.state in ('validated', 'paid'))._claim_commissions()
        return slips
