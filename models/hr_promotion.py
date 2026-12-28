# -*- coding: utf-8 -*-
import re
from .routing import reviewers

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
    new_job_id = fields.Many2one('hr.job', string='New Job Position', tracking=True)
    new_job_title = fields.Char(string='New Job Title', tracking=True)
    new_wage = fields.Monetary(string='New Wage / Salary', currency_field='currency_id', tracking=True)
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

    department_head_id = fields.Many2one(related='employee_id.department_id.manager_id.user_id', string='Department Manager')
    can_reject = fields.Boolean(compute='_compute_can_reject')

    def _may_reject(self):
        self.ensure_one()
        return self.company_id in self.env.companies and (
            (self.state == 'submitted' and self.env.user.has_group('hr.group_hr_user'))
            or (self.state == 'hr_validated' and self.env.user in reviewers(self, gm=True))
        )

    @api.depends_context('uid', 'company')
    @api.depends('state', 'company_id.process_gm_id')
    def _compute_can_reject(self):
        for rec in self:
            rec.can_reject = rec._may_reject()

    can_gm_approve = fields.Boolean(compute='_compute_can_gm_approve')

    @api.depends_context('uid')
    @api.depends('company_id.process_gm_id')
    def _compute_can_gm_approve(self):
        for record in self:
            record.can_gm_approve = record.company_id in self.env.companies and self.env.user in reviewers(record, gm=True)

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
    applied_by_id = fields.Many2one('res.users', readonly=True, copy=False, tracking=True)
    applied_at = fields.Datetime(readonly=True, copy=False, tracking=True)
    can_apply_change = fields.Boolean(compute='_compute_can_apply_change')

    @api.depends_context('uid')
    @api.depends('state', 'approved_by_id', 'approval_date', 'company_id')
    def _compute_can_apply_change(self):
        authorized = self.env.user.has_group('hr.group_hr_manager') or self.env.user.has_group('base.group_system')
        for record in self:
            record.can_apply_change = bool(authorized and record.company_id in self.env.companies
                                           and record.state == 'approved' and record.approved_by_id
                                           and record.approval_date)


    can_edit_proposal = fields.Boolean(compute='_compute_can_edit_proposal')

    @api.depends('state', 'employee_id', 'department_head_id')
    @api.depends_context('uid')
    def _compute_can_edit_proposal(self):
        hr = self.env.user.has_group('hr.group_hr_user')
        for rec in self:
            rec.can_edit_proposal = (rec.state == 'draft' or (rec.state == 'submitted' and hr))

    @api.model
    def _employee_defaults(self, employee, company):
        values = dict(job_id=False, job_title=False, department_id=False, wage=0.0)
        values.update(dict.fromkeys(PAYROLL_FIELDS, 0.0))
        if not employee or not company or company not in self.env.companies:
            return values
        profile = employee if self.env.user.has_group('hr.group_hr_user') else (
            self.env['hr.employee.public'].browse(employee.id))
        profile.check_access('read')
        if profile.company_id != company:
            raise UserError(_('Select an employee in the proposal company.'))
        values.update(job_id=profile.job_id.id, department_id=profile.department_id.id,
                      job_title=profile.job_title or profile.job_id.name)
        values['wage'] = self.browse()._readable_wage(employee, company) or 0.0
        if profile == employee:
            values.update(self._payroll_snapshot(employee, company))
        return values

    @api.model
    def _set_defaults(self, vals, employee, company):
        defaults = self._employee_defaults(employee, company)
        for key, value in defaults.items():
            vals['current_' + key] = value
            vals.setdefault('new_' + key, value)
        if vals['new_job_id'] and vals['new_job_id'] != defaults['job_id'] and (
                not vals['new_job_title'] or vals['new_job_title'] == defaults['job_title']):
            vals['new_job_title'] = self.env['hr.job'].browse(vals['new_job_id']).name

    def _readable_wage(self, employee, company):
        if not employee or not company or company not in self.env.companies:
            return None
        profile = self.env['hr.employee.public'].browse(employee.id)
        profile.check_access('read')
        if profile.company_id != company:
            return None
        hr = self.env.user.has_group('hr.group_hr_user')
        head = profile.department_id.manager_id.user_id == self.env.user
        # A GM may read only a saved proposal routed to them, never arbitrary onchange IDs.
        if not (hr or head):
            if not self or not self.id or self.state != 'hr_validated' or self.employee_id != employee or self.company_id != company:
                return None
            self.check_access('read')
            if self.env.user not in reviewers(self, gm=True):
                return None
        return employee.with_company(company).sudo().wage or 0.0

    @api.model_create_multi
    def create(self, vals_list):
        defaults = self.default_get(['employee_id', 'company_id'])
        for vals in vals_list:
            if {'applied_by_id', 'applied_at'} & vals.keys():
                raise AccessError(_('Application audit fields are set by Apply Changes.'))
            if vals.get('state', 'draft') != 'draft' or {'approved_by_id', 'approval_date'} & vals.keys():
                raise AccessError(_('Create a career change in draft before submitting it.'))
            vals.update(state='draft', approved_by_id=False, approval_date=False,
                        applied_by_id=False, applied_at=False)
            employee = self.env['hr.employee'].browse(vals.get('employee_id', defaults.get('employee_id')))
            company = self.env['res.company'].browse(vals.get('company_id', defaults.get('company_id')))
            self._set_defaults(vals, employee, company)
            if vals.get('name', _('New')) == _('New'):
                seq_code = 'hr.promotion' if vals.get('process_type') == 'promotion' else 'hr.demotion'
                vals['name'] = self.env['ir.sequence'].next_by_code(seq_code) or _('New')
        records = super().create(vals_list)
        records.filtered(lambda r: r.department_head_id)._sync_approval_activities()
        return records

    @api.model
    def _payroll_bindings(self, employee, company):
        if (not employee or not company or company not in self.env.companies
                or (not self.env.su and not self.env.user.has_group('hr.group_hr_user'))):
            return {}
        try:
            employee.check_access('read')
            if employee.company_id != company:
                return {}
        except AccessError:
            return {}

        sources = [employee]
        try:
            version = employee.version_id if 'version_id' in employee.fields_get(['version_id'], attributes=['type']) else False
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
        if vals.get('state') == 'applied' or {'applied_by_id', 'applied_at'} & vals.keys():
            raise AccessError(_('Use Apply Changes to apply the approved proposal.'))
        if any(key.startswith('current_') for key in vals):
            raise AccessError(_('Current values come from the employee record.'))
        if any(key.startswith('new_') or key in ('employee_id', 'company_id') for key in vals):
            for rec in self:
                if not rec.can_edit_proposal or (rec.state != 'draft' and {'employee_id', 'company_id'} & vals.keys()):
                    raise AccessError(_('This proposal is locked for editing.'))
        if 'state' not in vals and not self.env.user.has_group('hr.group_hr_user') and (
                {'effective_date', 'process_type', 'justification'} & vals.keys()) and any(r.state != 'draft' for r in self):
            raise AccessError(_('Submitted proposals can only be edited by HR.'))
        if {'approved_by_id', 'approval_date'} & vals.keys():
            raise AccessError(_('Use GM approval to record the decision.'))
        if 'state' in vals:
            self.check_access('write')
            if self:
                self.env.cr.execute(
                    'SELECT id FROM hr_promotion WHERE id IN %s ORDER BY id FOR UPDATE', [tuple(self.ids)],
                )
                self.invalidate_recordset(['state'])
            state = vals['state']
            if state in ('approved', 'rejected') and set(vals) != {'state'}:
                raise AccessError(_('Save proposal changes separately before deciding.'))
            for record in self:
                if state == 'submitted' and (record.state != 'draft' or not (
                        self.env.user.has_group('hr.group_hr_user') or self.env.user == record.department_head_id
                        or (not record.department_head_id and record.employee_id.sudo().parent_id.user_id == self.env.user))):
                    raise AccessError(_('The department manager or HR submits this request.'))
                if state == 'draft' and record.state not in ('draft', 'rejected'):
                    raise AccessError(_('Only a rejected request can be reset.'))
            if state in ('hr_validated', 'approved', 'rejected'):
                for record in self:
                    if state == 'hr_validated':
                        allowed = record.state == 'submitted' and self.env.user.has_group('hr.group_hr_user')
                    elif state == 'approved':
                        allowed = record.state == 'hr_validated' and self.env.user in reviewers(record, gm=True, required=True)
                    else:
                        allowed = record._may_reject()
                    if not allowed or record.company_id not in self.env.companies:
                        raise AccessError(_('You cannot decide this career change at its current stage.'))
            if state == 'approved':
                vals = dict(vals, approved_by_id=self.env.uid, approval_date=fields.Date.today())
        result = self._write_promotion_values(vals)
        if {'state', 'employee_id', 'company_id'} & vals.keys():
            self._sync_approval_activities()
        return result

    def _review_values(self):
        # Preview on form open, persist at HR save/validation. Never write on read.
        employee = self.employee_id
        hr = self.env.user.has_group('hr.group_hr_user')
        amounts = self._payroll_snapshot(employee, self.company_id) if hr and self.state != 'hr_validated' else {}
        wage = self._readable_wage(employee, self.company_id)
        if wage is not None and (not self.current_wage or (hr and self.state != 'hr_validated')):
            amounts['wage'] = wage
        changes = {}
        for key, value in amounts.items():
            current, proposed = 'current_' + key, 'new_' + key
            if self[current] != value:
                changes[current] = value
                if self[proposed] == self[current]:
                    changes[proposed] = value
        return changes

    def web_read(self, specification):
        rows = super().web_read(specification)
        if 'current_wage' in specification or 'new_wage' in specification:
            for row in rows:
                if not row.get('id'):
                    continue
                rec = self.browse(row['id'])
                if rec.state not in ('draft', 'submitted', 'hr_validated') or (rec.state == 'draft' and rec.current_wage):
                    continue
                row.update({k: v for k, v in rec._review_values().items() if k in row})
                if 'salary_change_percentage' in row and row.get('current_wage') and 'new_wage' in row:
                    row['salary_change_percentage'] = (row['new_wage'] / row['current_wage'] - 1) * 100
        return rows

    def _has_change(self, changes):
        for key in ('job_id', 'job_title', 'department_id', 'wage', *PAYROLL_FIELDS):
            current, proposed = 'current_' + key, 'new_' + key
            old, new = self[current], self[proposed]
            if key.endswith('_id'):
                old, new = old.id, new.id
            old, new = changes.get(current, old), changes.get(proposed, new)
            if key in ('job_id', 'job_title', 'department_id'):
                if new and new != old:
                    return True
            elif key == 'wage':
                if new and self.currency_id.compare_amounts(new, old):
                    if self.currency_id.compare_amounts(new, self.employee_id.sudo().wage):
                        return True
            elif key == 'cost_sharing_percentage':
                if round(new - old, 4):
                    return True
            elif self.currency_id.compare_amounts(new, old):
                return True
        return False

    def _write_promotion_values(self, vals):
        for record in self:
            changes = dict(vals)
            if {'employee_id', 'company_id'}.intersection(vals):
                employee = self.env['hr.employee'].browse(vals.get('employee_id', record.employee_id.id))
                company = self.env['res.company'].browse(vals.get('company_id', record.company_id.id))
                if employee != record.employee_id or company != record.company_id:
                    self._set_defaults(changes, employee, company)
            elif vals.get('new_job_id') and 'new_job_title' not in vals and (
                    not record.new_job_title or record.new_job_title in (record.current_job_title, record.new_job_id.name)):
                changes['new_job_title'] = self.env['hr.job'].browse(vals['new_job_id']).name
            reviewing = record.state == 'submitted' and (
                vals.get('state') == 'hr_validated' or any(
                    k.startswith('new_') or k in ('justification', 'effective_date') for k in vals
                )
            )
            if vals.get('state') in ('submitted', 'approved') or reviewing:
                changes = {**record._review_values(), **changes}
            if vals.get('state') in ('submitted', 'hr_validated'):
                if not changes.get('new_wage', record.new_wage):
                    changes['new_wage'] = changes.get('current_wage', record.current_wage)
                if not record._has_change(changes):
                    raise UserError(_('Change at least one proposed position or compensation value before submitting.'))
            super(HrPromotion, record).write(changes)
        return True

    def _sync_approval_activities(self):
        dm_type = self.env.ref('hr_process.activity_type_promotion_head')
        Activity = self.env['mail.activity'].sudo()
        hr_type = self.env.ref('hr_process.activity_type_promotion_hr')
        gm_type = self.env.ref('hr_process.activity_type_promotion_gm')
        for record in self:
            activities = Activity.search([
                ('res_model', '=', self._name), ('res_id', '=', record.id),
                ('activity_type_id', 'in', (hr_type | gm_type | dm_type).ids),
            ])
            draft = record.state == 'draft'
            current_type = dm_type if draft and record.department_head_id else hr_type if record.state == 'submitted' else gm_type if record.state == 'hr_validated' else False
            activities.filtered(lambda a: a.activity_type_id != current_type).action_feedback(
                feedback=_('Career change approval completed or cancelled.')
            )
            if not current_type:
                continue
            company = record.company_id
            users = record.department_head_id if draft else reviewers(record, current_type == gm_type, required=current_type == gm_type)
            responsible = record.employee_id.sudo().hr_responsible_id if not draft and current_type == hr_type else False
            eligible = self.env['res.users']
            for user in users:
                try:
                    candidate = record.with_user(user).with_context(allowed_company_ids=company.ids)
                    candidate.check_access('read')
                    candidate.check_access('write')
                    eligible |= user
                except AccessError:
                    continue
            if current_type == hr_type and responsible and responsible in eligible:
                eligible = responsible
            if not eligible and draft:
                activities.filtered(lambda a: a.activity_type_id == dm_type).action_feedback()
                continue
            if not eligible:
                raise UserError(_('No authorized approver can access this career change. Check the approver group and company assignment.'))
            # Reassignment cancels obsolete tasks without recording an approval.
            activities.filtered(lambda a: a.activity_type_id == current_type and a.user_id not in eligible).unlink()
            existing = self.env['res.users']
            for task in activities.exists().filtered(lambda a: a.activity_type_id == current_type and a.user_id in eligible):
                if task.user_id in existing:
                    task.unlink()
                else:
                    existing |= task.user_id
            approval = 'Department review' if draft else _('HR validation') if current_type == hr_type else _('GM approval')
            for user in eligible - existing:
                Activity.create({
                    'activity_type_id': current_type.id, 'res_model_id': self.env['ir.model']._get_id(self._name),
                    'res_id': record.id, 'user_id': user.id,
                    'summary': _('%(approval)s: %(employee)s — %(reference)s',
                                 approval=approval, employee=record.employee_id.name, reference=record.name),
                    'note': _('%(approval)s required for %(employee)s (%(reference)s).',
                              approval=approval, employee=record.employee_id.name, reference=record.name),
                })

    @api.onchange('employee_id', 'company_id')
    def _onchange_employee_id(self):
        values = {}
        self._set_defaults(values, self.employee_id, self.company_id)
        self.update(values)

    @api.onchange('new_job_id')
    def _onchange_new_job_id(self):
        if self.new_job_id and self.new_job_id != self.current_job_id and (
                not self.new_job_title or self.new_job_title in (self.current_job_title, self._origin.new_job_id.name)):
            self.new_job_title = self.new_job_id.name
        elif self.new_job_id == self.current_job_id and self.new_job_title == self._origin.new_job_id.name:
            self.new_job_title = self.current_job_title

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
            rec.message_post(body=_("Approved by General Manager (%s). Ready to apply.") % self.env.user.name)

    def action_apply_career_change(self):
        """Apply new job title, position, and salary directly to employee profile and contract."""
        self.check_access('read')
        if self:
            self.env.cr.execute('SELECT id FROM hr_promotion WHERE id IN %s ORDER BY id FOR UPDATE', [tuple(self.ids)])
            self.invalidate_recordset(['state', 'approval_date', 'approved_by_id', 'applied_at'])
        if any(not rec.can_apply_change or rec.applied_at or rec.employee_id.sudo().company_id != rec.company_id for rec in self):
            raise AccessError(_('Only an HR Manager or system administrator may apply a GM-approved change once.'))
        for rec in self:
            payroll_bindings = rec.sudo()._payroll_bindings(rec.employee_id.sudo(), rec.company_id)
            vals = {}
            for key in ('job_id', 'job_title', 'department_id', 'wage'):
                proposed = rec['new_' + key]
                if proposed and proposed != rec['current_' + key]:
                    vals[key] = proposed.id if key.endswith('_id') else proposed
            if vals:
                rec.employee_id.sudo().write(vals)
            payroll_updates = {}
            for key, (source, name) in payroll_bindings.items():
                if rec['new_' + key] != rec['current_' + key]:
                    payroll_updates.setdefault(source, {})[name] = rec['new_' + key]
            for source, source_vals in payroll_updates.items():
                source.sudo().write(source_vals)
            super(HrPromotion, rec.sudo()).write({
                'state': 'applied', 'applied_by_id': self.env.uid, 'applied_at': fields.Datetime.now(),
            })
            rec.sudo().message_post(body=_(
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


class MailActivity(models.Model):
    _inherit = 'mail.activity'

    def _action_done(self, feedback=False, attachment_ids=None):
        hr_type = self.env.ref('hr_process.activity_type_promotion_hr', raise_if_not_found=False)
        gm_type = self.env.ref('hr_process.activity_type_promotion_gm', raise_if_not_found=False)
        for activity in self.filtered(lambda a: a.res_model == 'hr.promotion'):
            record = self.env['hr.promotion'].sudo().browse(activity.res_id).exists()
            if record and ((hr_type and activity.activity_type_id == hr_type and record.state == 'submitted')
                           or (gm_type and activity.activity_type_id == gm_type and record.state == 'hr_validated')):
                raise UserError(_('Use the career change approval buttons to complete this activity.'))
        return super()._action_done(feedback=feedback, attachment_ids=attachment_ids)
