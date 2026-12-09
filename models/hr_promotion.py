# -*- coding: utf-8 -*-
import re

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


PAYROLL_FIELDS = {
    'position_allowance': ('position allowance',),
    'responsibility_allowance': ('responsibility allowance', 'responsiblity allowance'),
    'transportation_allowance': ('transportation allowance', 'transport allowance', 'transportation', 'transport allow'),
    'project_allowance': ('project allowance', 'project allow'),
    'other_allowance': ('other allowance',),
    'house_allowance': ('house allowance', 'housing allowance', 'house', 'hra'),
    'social_contribution': ('social contribution', 'social contribution deduction'),
    'other_deduction': ('other deduction', 'other deductions'),
    'cost_sharing_percentage': ('cost sharing', 'cost sharing percentage', 'cost sharing rate'),
}
PAYROLL_MODELS = ('hr.version', 'hr.employee')
NUMERIC_TYPES = ('monetary', 'float', 'integer')


class HrPromotion(models.Model):
    _name = 'hr.promotion'
    _description = 'Employee Promotion / Demotion'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default=lambda self: _('New'))
    employee_id = fields.Many2one('hr.employee', string='Employee', required=True, tracking=True)
    company_id = fields.Many2one('res.company', string='Company', default=lambda self: self.env.company, required=True)
    process_type = fields.Selection([
        ('promotion', 'Promotion (Upward Advancement)'),
        ('demotion', 'Demotion (Downward / Reassignment)'),
    ], string='Process Type', default='promotion', required=True, tracking=True)

    effective_date = fields.Date(string='Effective Date', required=True, default=fields.Date.today, tracking=True)
    justification = fields.Text(string='Justification / Performance Appraisal', required=True, tracking=True)

    # Current Position & Compensation
    current_job_id = fields.Many2one('hr.job', string='Current Job Position', readonly=True, tracking=True)
    current_job_title = fields.Char(string='Current Job Title', readonly=True)
    current_wage = fields.Monetary(string='Current Wage / Salary', readonly=True, currency_field='currency_id', tracking=True)
    current_department_id = fields.Many2one('hr.department', string='Current Department', readonly=True)

    current_position_allowance = fields.Monetary(
        string='Current Position Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    current_transportation_allowance = fields.Monetary(
        string='Current Transportation Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    current_project_allowance = fields.Monetary(
        string='Current Project Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    current_other_allowance = fields.Monetary(
        string='Current Other Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    current_house_allowance = fields.Monetary(
        string='Current House Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    current_responsibility_allowance = fields.Monetary(
        string='Current Responsibility Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    current_social_contribution = fields.Monetary(
        string='Current Social Contribution Deduction', currency_field='currency_id', tracking=True, copy=False,
    )
    current_other_deduction = fields.Monetary(
        string='Current Other Deduction', currency_field='currency_id', tracking=True, copy=False,
    )
    current_cost_sharing_percentage = fields.Float(
        string='Current Cost Sharing (%)', digits=(16, 4), tracking=True, copy=False,
    )

    # Proposed Position & Compensation
    new_job_id = fields.Many2one('hr.job', string='New Job Position', required=True, tracking=True)
    new_job_title = fields.Char(string='New Job Title', tracking=True)
    new_wage = fields.Monetary(string='New Wage / Salary', currency_field='currency_id', required=True, tracking=True)
    new_department_id = fields.Many2one('hr.department', string='New Department')
    salary_change_percentage = fields.Float(string='Salary Change (%)', compute='_compute_salary_change', store=True)

    new_position_allowance = fields.Monetary(
        string='Proposed Position Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    new_transportation_allowance = fields.Monetary(
        string='Proposed Transportation Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    new_project_allowance = fields.Monetary(
        string='Proposed Project Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    new_other_allowance = fields.Monetary(
        string='Proposed Other Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    new_house_allowance = fields.Monetary(
        string='Proposed House Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    new_responsibility_allowance = fields.Monetary(
        string='Proposed Responsibility Allowance', currency_field='currency_id', tracking=True, copy=False,
    )
    new_social_contribution = fields.Monetary(
        string='Proposed Social Contribution Deduction', currency_field='currency_id', tracking=True, copy=False,
    )
    new_other_deduction = fields.Monetary(
        string='Proposed Other Deduction', currency_field='currency_id', tracking=True, copy=False,
    )
    new_cost_sharing_percentage = fields.Float(
        string='Proposed Cost Sharing (%)', digits=(16, 4), tracking=True, copy=False,
    )

    currency_id = fields.Many2one('res.currency', string='Currency', related='company_id.currency_id')

    state = fields.Selection([
        ('draft', 'Draft / Recommendation'),
        ('submitted', 'Submitted to HR'),
        ('hr_validated', 'Validated by HR'),
        ('approved', 'Approved by GM'),
        ('applied', 'Applied / Promoted'),
        ('rejected', 'Rejected'),
    ], string='Status', default='draft', tracking=True, copy=False)

    approved_by_id = fields.Many2one('res.users', string='Approved By', readonly=True, copy=False)
    approval_date = fields.Date(string='Approval Date', readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        defaults = self.default_get(['employee_id', 'company_id'])
        for vals in vals_list:
            employee = self.env['hr.employee'].browse(vals.get('employee_id', defaults.get('employee_id')))
            company = self.env['res.company'].browse(vals.get('company_id', defaults.get('company_id')))
            if employee and employee.company_id == company:
                vals.setdefault('current_department_id', employee.department_id.id)
                vals.setdefault('current_job_id', employee.job_id.id)
                vals.setdefault('current_job_title', employee.job_title or employee.job_id.name)
                vals.setdefault('current_wage', employee.wage or 0.0)
                vals.setdefault('new_wage', vals['current_wage'])
                vals.setdefault('new_job_id', employee.job_id.id)
            for key, value in self._payroll_snapshot(employee, company).items():
                vals.setdefault('current_' + key, value)
                vals.setdefault('new_' + key, vals['current_' + key])
            if vals.get('name', _('New')) == _('New'):
                seq_code = 'hr.promotion' if vals.get('process_type') == 'promotion' else 'hr.demotion'
                vals['name'] = self.env['ir.sequence'].next_by_code(seq_code) or _('New')
        return super().create(vals_list)

    @api.model
    def _payroll_bindings(self, employee, company):
        if not employee or not company or company not in self.env.companies:
            return {}
        try:
            employee.check_access('read')
            if employee.company_id != company:
                return {}
        except AccessError:
            return {}

        sources = [employee]
        try:
            version = employee.version_id
            if version:
                version.check_access('read')
                sources.insert(0, version)
        except AccessError:
            pass

        readable = {
            source._name: (source, source.with_context(lang='en_US').fields_get(attributes=['type', 'string']))
            for source in sources
        }
        params = self.env['ir.config_parameter'].sudo()
        bindings = {}
        for key, aliases in PAYROLL_FIELDS.items():
            allowed_types = ('float', 'integer') if key == 'cost_sharing_percentage' else NUMERIC_TYPES
            configured = params.get_param('hr_process.payroll_source.' + key)
            for model in PAYROLL_MODELS:
                if model not in readable or (configured and not configured.startswith(model + '.')):
                    continue
                source, metadata = readable[model]
                candidates = [
                    name for name, definition in metadata.items()
                    if name.startswith('x_') and definition['type'] in allowed_types and (
                        configured == model + '.' + name if configured else
                        re.sub(r'[^a-z0-9]+', ' ', definition['string'].lower()).strip() in aliases
                    )
                ]
                if not candidates:
                    continue
                if len(candidates) != 1:
                    break
                name = candidates[0]
                try:
                    currency_field = getattr(source._fields[name], 'currency_field', None)
                    if currency_field and source[currency_field] != company.currency_id:
                        break
                    source[name]
                    bindings[key] = (source, name)
                except AccessError:
                    pass
                break
        return bindings

    @api.model
    def _payroll_snapshot(self, employee, company):
        values = {}
        for key, (source, name) in self._payroll_bindings(employee, company).items():
            try:
                values[key] = source[name] or 0.0
            except AccessError:
                pass
        return values

    def write(self, vals):
        if not {'employee_id', 'company_id'}.intersection(vals):
            return super().write(vals)
        for record in self:
            employee = self.env['hr.employee'].browse(vals['employee_id']) if 'employee_id' in vals else record.employee_id
            company = self.env['res.company'].browse(vals['company_id']) if 'company_id' in vals else record.company_id
            changes = dict(vals)
            if employee != record.employee_id or company != record.company_id:
                snapshot = self._payroll_snapshot(employee, company)
                wage = employee.wage or 0.0 if employee and employee.company_id == company else 0.0
                changes.setdefault('current_department_id', employee.department_id.id if employee else False)
                changes.setdefault('current_job_id', employee.job_id.id if employee else False)
                changes.setdefault(
                    'current_job_title',
                    (employee.job_title or employee.job_id.name) if employee else False,
                )
                changes.setdefault('current_wage', wage)
                changes.setdefault('new_wage', wage)
                if employee != record.employee_id:
                    changes.setdefault('new_job_id', employee.job_id.id if employee else False)
                for key in PAYROLL_FIELDS:
                    changes.setdefault('current_' + key, snapshot.get(key, 0.0))
                    changes.setdefault('new_' + key, changes['current_' + key])
            super(HrPromotion, record).write(changes)
        return True

    def action_load_payroll_values(self):
        self.ensure_one()
        self.check_access('write')
        if not self.env.user.has_group('hr.group_hr_user') or self.state not in ('draft', 'submitted'):
            raise AccessError(_('Only HR can reload payroll values before validation.'))
        snapshot = self._payroll_snapshot(self.employee_id, self.company_id)
        wage = self.employee_id.wage or 0.0
        if not snapshot and not self.employee_id:
            raise UserError(_('No employee payroll values are available to load.'))
        changes = {}
        if self.new_wage == self.current_wage:
            changes['new_wage'] = wage
        changes['current_wage'] = wage
        for key, amount in snapshot.items():
            current, proposed = 'current_' + key, 'new_' + key
            if self[proposed] == self[current]:
                changes[proposed] = amount
            changes[current] = amount
        self.write(changes)

    @api.onchange('employee_id', 'company_id')
    def _onchange_payroll_snapshot(self):
        snapshot = self._payroll_snapshot(self.employee_id, self.company_id)
        for key in PAYROLL_FIELDS:
            self['current_' + key] = snapshot.get(key, 0.0)
            self['new_' + key] = snapshot.get(key, 0.0)
        if self.employee_id and self.employee_id.company_id == self.company_id:
            self.current_wage = self.employee_id.wage or 0.0
            self.new_wage = self.current_wage

    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        if self.employee_id:
            self.current_job_id = self.employee_id.job_id
            self.current_job_title = self.employee_id.job_title or self.employee_id.job_id.name
            self.current_department_id = self.employee_id.department_id
            self.current_wage = self.employee_id.wage or 0.0
            self.new_job_id = self.employee_id.job_id
            if not self.new_department_id:
                self.new_department_id = self.employee_id.department_id

    @api.onchange('new_job_id')
    def _onchange_new_job_id(self):
        if self.new_job_id and not self.new_job_title:
            self.new_job_title = self.new_job_id.name

    @api.depends('current_wage', 'new_wage')
    def _compute_salary_change(self):
        for rec in self:
            if rec.current_wage and rec.new_wage:
                diff = rec.new_wage - rec.current_wage
                rec.salary_change_percentage = (diff / rec.current_wage) * 100.0
            else:
                rec.salary_change_percentage = 0.0

    def action_submit(self):
        for rec in self:
            rec.state = 'submitted'
            rec.message_post(body=_("Career adjustment submitted to HR for validation."))

    def action_hr_validate(self):
        for rec in self:
            rec.state = 'hr_validated'
            rec.message_post(body=_("Validated by HR (%s). Submitted for General Manager (GM) approval.") % self.env.user.name)

    def action_gm_approve(self):
        for rec in self:
            rec.state = 'approved'
            rec.approved_by_id = self.env.user
            rec.approval_date = fields.Date.today()
            rec.message_post(body=_("Approved by General Manager (%s). Ready to apply.") % self.env.user.name)

    def action_apply_career_change(self):
        """Apply new job title, position, and salary directly to employee profile and contract."""
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Only system administrators can apply promotion or demotion changes.'))
        for rec in self:
            if not rec.employee_id:
                continue
            payroll_bindings = rec._payroll_bindings(rec.employee_id, rec.company_id)
            vals = {}
            if rec.new_job_id:
                vals['job_id'] = rec.new_job_id.id
            if rec.new_job_title:
                vals['job_title'] = rec.new_job_title
            if rec.new_department_id:
                vals['department_id'] = rec.new_department_id.id
            vals['wage'] = rec.new_wage

            rec.employee_id.sudo().write(vals)
            payroll_updates = {}
            for key, (source, name) in payroll_bindings.items():
                payroll_updates.setdefault(source, {})[name] = rec['new_' + key]
            for source, source_vals in payroll_updates.items():
                source.sudo().write(source_vals)
            rec.state = 'applied'
            rec.message_post(body=_(
                "Career change applied to employee profile. Job, wage, allowances, deductions, "
                "and cost sharing were updated successfully."
            ))

    def action_reject(self):
        for rec in self:
            rec.state = 'rejected'
            rec.message_post(body=_("Career transition request rejected by %s.") % self.env.user.name)

    def action_reset_draft(self):
        for rec in self:
            rec.state = 'draft'
