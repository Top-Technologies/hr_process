from math import isfinite

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class Company(models.Model):
    _inherit = 'res.company'

    process_ops_dgm_id = fields.Many2one('res.users', string='Operations DGM', copy=False)

    def write(self, vals):
        res = super().write(vals)
        if {'process_ops_dgm_id', 'process_gm_id'} & vals.keys():
            for row in self.env['hr.commission.approval'].sudo().search([
                    ('company_id', 'in', self.ids), ('state', '=', 'verified')]):
                row._route()
        return res


class CommissionApproval(models.Model):
    _name = 'hr.commission.approval'
    _description = 'Sales Commission Approval'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'payment_date desc, id desc'
    _unique_source = models.Constraint('UNIQUE(company_id, plan_id, salesperson_id, payment_date)',
                                       'This commission period is already recorded.')

    name = fields.Char(required=True)
    company_id = fields.Many2one('res.company', required=True, index=True)
    employee_id = fields.Many2one('hr.employee', required=True, index=True, ondelete='restrict')
    salesperson_id = fields.Many2one('res.users', required=True)
    plan_id = fields.Many2one('sale.commission.plan', required=True, ondelete='restrict')
    input_id = fields.Many2one('hr.payslip.input.type', ondelete='restrict')
    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True)
    payment_date = fields.Date(required=True, index=True)
    currency_id = fields.Many2one('res.currency', required=True)
    calculated = fields.Monetary(required=True, tracking=True)
    amount = fields.Monetary(required=True, tracking=True)
    reason = fields.Text(tracking=True)
    approved_by = fields.Many2one('res.users', tracking=True)
    approved_at = fields.Datetime()
    payslip_id = fields.Many2one('hr.payslip', ondelete='restrict', tracking=True)
    state = fields.Selection([('draft', 'Department Head'), ('submitted', 'HR Review'),
                              ('verified', 'Operations DGM / GM'), ('approved', 'Approved'),
                              ('released', 'Released'), ('rejected', 'Rejected')],
                             default='draft', required=True, tracking=True)
    can_act = fields.Boolean(compute='_compute_can_act')

    def _owners(self):
        row = self.sudo()
        company = row.company_id
        if row.state == 'draft':
            users = row.employee_id.department_id.manager_id.user_id
        elif row.state == 'verified':
            users = company.process_ops_dgm_id or company.process_gm_id
        elif row.state in ('submitted', 'approved'):
            group = 'hr.group_hr_user' if row.state == 'submitted' else 'hr_payroll.group_hr_payroll_user'
            users = row.env.ref(group).all_user_ids
        else:
            return row.env['res.users']
        return users.filtered(lambda u: u.active and not u.share and company in u.company_ids)

    @api.depends_context('uid', 'company')
    @api.depends('state', 'company_id.process_ops_dgm_id', 'company_id.process_gm_id',
                 'employee_id.department_id.manager_id.user_id')
    def _compute_can_act(self):
        for row in self:
            row.can_act = row.company_id in self.env.companies and self.env.user in row._owners()

    def _route(self):
        self.ensure_one()
        row = self.sudo()
        owners = row._owners()
        if not owners and row.state not in ('released', 'rejected'):
            raise UserError(_('No eligible reviewer for %s. Check the department manager, HR, Operations DGM or GM, and Payroll settings.', row.name))
        kind = 'hr_process.activity_commission'
        tasks = row.activity_ids.filtered(lambda a: a.activity_type_id == row.env.ref(kind))
        label = dict(row._fields['state']._description_selection(row.env))[row.state]
        summary = _('Commission — %s — %s', label, row.name)
        for task in tasks:
            if task.user_id in owners and task.summary == summary:
                owners -= task.user_id
            else:
                task.action_done()
        for owner in owners:
            row.activity_schedule(kind, summary=summary, user_id=owner.id)

    @api.model
    def action_open_commissions(self):
        self.check_access('read')
        company = self.env.company
        employees = self.env['hr.employee'].sudo().search([
            ('company_id', '=', company.id), ('department_id.manager_id.user_id', '=', self.env.uid),
            ('user_id', '!=', False)])
        if employees:
            self.with_context({}, allowed_company_ids=[company.id]).sudo()._sync_commissions(company, employees)
        return self.env['ir.actions.actions']._for_xml_id('hr_process.action_commission_list')

    @api.model
    def _sync_commissions(self, company, employees):
        # The native report groups targets per plan, salesperson and payment date.
        reports = self.env['sale.commission.report'].with_company(company).search([
            ('company_id', '=', company.id), ('user_id', 'in', employees.user_id.ids),
            ('payment_date', '!=', False)])
        for src in reports:
            employee = employees.filtered(lambda e: e.user_id == src.user_id)
            if len(employee) != 1:
                raise UserError(_('Check the employee linked to salesperson %s.', src.user_id.name))
            self.env.cr.execute('SELECT id FROM hr_employee WHERE id = %s FOR UPDATE', [employee.id])
            row = self.search([('company_id', '=', company.id), ('plan_id', '=', src.plan_id.id),
                               ('salesperson_id', '=', src.user_id.id), ('payment_date', '=', src.payment_date)])
            if row and row.state != 'draft':
                continue
            if not row and not src.commission:
                continue
            targets = src.plan_id.target_ids.filtered(lambda t: t.payment_date == src.payment_date)
            start, end = min(targets.mapped('date_from')), max(targets.mapped('date_to'))
            vals = dict(calculated=src.commission, date_from=start, date_to=end,
                        input_id=src.plan_id.commission_payroll_input.id, amount=src.commission)
            if not row:
                row = self.create(dict(vals, name=f'{employee.name} / {src.plan_id.name} / {src.payment_date}',
                    plan_id=src.plan_id.id, employee_id=employee.id, company_id=company.id,
                    salesperson_id=src.user_id.id, payment_date=src.payment_date, currency_id=src.currency_id.id))
            else:
                row._lock_review()
                if row.state != 'draft':
                    continue
                super(CommissionApproval, row).write(vals)
            row._route()

    def _lock_review(self):
        self.ensure_one()
        self.check_access('write')
        self.env.cr.execute('SELECT id FROM hr_commission_approval WHERE id=%s FOR UPDATE', [self.id])
        self.invalidate_recordset()
        self.check_access('write')

    def write(self, vals):
        if not vals or vals.keys() - {'amount', 'reason'}:
            raise AccessError(_('Use the commission review buttons.'))
        self._lock_review()
        if self.state not in ('submitted', 'verified') or not self.can_act:
            raise AccessError(_('Only the current reviewer may adjust commission.'))
        if not (vals.get('reason') or '').strip():
            raise UserError(_('Enter an adjustment reason for this change.'))
        amount = float(vals.get('amount', self.amount))
        if not isfinite(amount) or amount < 0:
            raise UserError(_('Enter a non-negative commission amount.'))
        return super().write(vals)

    def _move(self, source, target):
        self._lock_review()
        if self.state not in source or not self.can_act:
            raise AccessError(_('You cannot decide this commission at this stage.'))
        vals = {'state': target}
        if target == 'approved':
            vals.update(approved_by=self.env.uid, approved_at=fields.Datetime.now())
        if target == 'submitted':
            if not self.calculated:
                raise UserError(_('There is no calculated commission to submit.'))
            if not self.input_id:
                raise UserError(_('Configure the plan payslip input and reopen Commission Approvals.'))
        if target == 'released':
            if self.employee_id.sudo().company_id != self.company_id or self.employee_id.sudo().user_id != self.salesperson_id:
                raise UserError(_('The employee or company assignment changed. Review the salesperson before release.'))
            if not self.input_id or self.sudo().plan_id.commission_payroll_input != self.input_id:
                raise UserError(_('The commission plan payroll input has changed. Review the mapping.'))
            if not self.env['hr.salary.rule'].sudo().search_count([
                    ('amount_select', '=', 'input'), ('amount_other_input_id', '=', self.input_id.id)], limit=1):
                raise UserError(_('Configure an active Other Input salary rule for the commission input before release.'))
            if self.env['hr.payslip.input'].sudo().search_count([
                    ('payslip_id.employee_id', '=', self.employee_id.id),
                    ('payslip_id.company_id', '=', self.company_id.id),
                    ('payslip_id.state', 'in', ['validated', 'paid']),
                    ('payslip_id.date_from', '<=', self.payment_date), ('payslip_id.date_to', '>=', self.payment_date),
                    ('input_type_id', '=', self.input_id.id)], limit=1):
                raise UserError(_('A confirmed payslip already contains this commission input. Review with Payroll.'))
        super(CommissionApproval, self).write(vals)
        self._route()

    def action_submit(self):
        self._move(('draft',), 'submitted')

    def action_verify(self):
        self._move(('submitted',), 'verified')

    def action_approve(self):
        self._move(('verified',), 'approved')

    def action_reject(self):
        self._move(('submitted', 'verified'), 'rejected')

    def action_release(self):
        self._move(('approved',), 'released')

    def _mark_paid_on(self, slip):
        super(CommissionApproval, self).write({'payslip_id': slip.id})
