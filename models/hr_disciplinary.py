# -*- coding: utf-8 -*-
from .routing import reviewers
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


WARNING_TYPES = ('verbal', 'first_written', 'second_written', 'final_written')
DEPARTMENT_WARNING_TYPES = ('verbal', 'first_written', 'second_written')
HR_GROUP = 'hr.group_hr_user'
ACTION_TYPES = [
    ('verbal', 'Verbal Warning'),
    ('first_written', 'First Written Warning'),
    ('second_written', 'Second Written Warning'),
    ('final_written', 'Final Written Warning'),
    ('suspension', 'Suspension'),
    ('demotion', 'Disciplinary Demotion'),
    ('dismissal', 'Dismissal / Termination'),
    ('corrective', 'Corrective Action Plan'),
    ('salary_adjustment', 'Salary Adjustment'),
    ('none', 'No Disciplinary Action'),
    ('other', 'Other'),
]
OCCURRENCES = [
    ('1', '1st Occurrence'), ('2', '2nd Occurrence'),
    ('3', '3rd Occurrence'), ('4', '4th Occurrence'),
]
AUDIT_FIELDS = {
    'submitted_file', 'submitted_filename', 'department_approver_id',
    'decision_outcome', 'escalation_date', 'closed_on', 'original_recommendation',
    'clearance_ref', 'approved_action', 'approved_days',
    'state', 'sanction_approved_by', 'department_submitted_by_id', 'hr_submitted_by_id',
    'hr_recorded_by_id', 'gm_decided_by_id', 'decision_date',
}
SUPPORT_FIELDS = {'supporting_file', 'supporting_filename'}
CASE_FIELDS = SUPPORT_FIELDS | {
    'report_reason', 'severity', 'heard', 'conclusion', 'implementation', 'acknowledgment', 'payroll_note',
    'investigation_document', 'investigation_filename',
    'location', 'witnesses', 'department_recommendation', 'proposed_days',
    'hr_recommendation', 'escalation_reason', 'effective_date', 'communication',
    'gm_action', 'gm_days', 'issued_level',
    'employee_id', 'company_id', 'incident_date', 'incident_description', 'offense_category',
    'action_type', 'warning_date', 'department_approver_id', 'signed_warning', 'signed_warning_filename',
    'employee_explanation', 'hearing_date', 'hearing_findings', 'suspension_days', 'suspension_start',
    'suspension_end', 'warning_validity_months', 'decision_reason', 'offense_id', 'sanction_id',
    'other_offense_description', 'recommended_sanction', 'recommended_warning_type',
    'recommended_salary_deduction_days', 'recommended_action_type', 'warning_reason',
}


class HrDisciplinaryOffense(models.Model):
    _name = 'hr.disciplinary.offense'
    _description = 'Disciplinary Offence'
    _order = 'sequence, id'

    name = fields.Text(required=True, translate=True)
    code = fields.Char(required=True, index=True)
    sequence = fields.Integer(required=True, default=10)
    is_other = fields.Boolean(default=False)
    active = fields.Boolean(default=True)
    sanction_ids = fields.One2many('hr.disciplinary.sanction', 'offense_id', string='Defined Occurrences')

    _code_unique = models.Constraint('UNIQUE(code)', 'The disciplinary offence code must be unique.')


class HrDisciplinarySanction(models.Model):
    _name = 'hr.disciplinary.sanction'
    _description = 'Disciplinary Offence Occurrence and Recommendation'
    _order = 'offense_id, occurrence, id'
    _rec_name = 'occurrence_label'

    offense_id = fields.Many2one('hr.disciplinary.offense', required=True, ondelete='cascade', index=True)
    occurrence = fields.Selection(OCCURRENCES, required=True)
    occurrence_label = fields.Char(compute='_compute_occurrence_label', store=True)
    recommendation = fields.Char(required=True)
    warning_type = fields.Selection(ACTION_TYPES, string='Recommended Warning Level')
    salary_deduction_days = fields.Integer(string='Recommended Salary Deduction (Days)')
    action_type = fields.Selection(ACTION_TYPES, string='Recommended Action')

    # The matrix is shared. Authorization is specific to the company and exact row.
    department_level = fields.Selection(
        [(key, label) for key, label in ACTION_TYPES if key in DEPARTMENT_WARNING_TYPES],
        company_dependent=True, string='Confirmed department warning limit',
        help='Only set for an explicitly authorized warning without deductions.')

    _offense_occurrence_unique = models.Constraint(
        'UNIQUE(offense_id, occurrence)', 'Each occurrence can be defined only once per offence.',
    )

    @api.depends('occurrence')
    def _compute_occurrence_label(self):
        labels = dict(OCCURRENCES)
        for sanction in self:
            sanction.occurrence_label = labels.get(sanction.occurrence, '')


class HrDisciplinaryAction(models.Model):
    _name = 'hr.disciplinary.action'
    _description = 'Employee Disciplinary Action'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default=lambda self: _('New'))
    employee_id = fields.Many2one('hr.employee', string='Employee', required=True, tracking=True)
    company_id = fields.Many2one('res.company', string='Company', default=lambda self: self.env.company, required=True)
    department_id = fields.Many2one('hr.department', string='Department', related='employee_id.department_id', store=True)
    manager_id = fields.Many2one('hr.employee', string='Direct Manager', related='employee_id.parent_id', store=True)
    job_id = fields.Many2one('hr.job', string='Job Position', related='employee_id.job_id', store=True)
    job_description = fields.Html(string='Job Description', related='job_id.description')

    location = fields.Char(tracking=True)
    witnesses = fields.Text()
    department_recommendation = fields.Text(tracking=True)
    issued_level = fields.Selection(ACTION_TYPES[:4], string='Issued Warning Level', tracking=True)
    proposed_days = fields.Integer(string='Proposed Deduction (Days)', tracking=True)
    hr_recommendation = fields.Text(tracking=True, copy=False)
    original_recommendation = fields.Text(readonly=True, copy=False)
    escalation_reason = fields.Text(tracking=True, copy=False)
    escalation_date = fields.Date(readonly=True, copy=False)
    gm_action = fields.Selection(ACTION_TYPES, string='GM Action', tracking=True, copy=False)
    gm_days = fields.Integer(string='GM Penalty Days', tracking=True, copy=False)
    effective_date = fields.Date(tracking=True, copy=False)
    decision_outcome = fields.Selection([
        ('recorded', 'Warning recorded'), ('resolved', 'Resolved by HR'), ('approved', 'Approved'), ('modified', 'Modified'),
        ('returned', 'Returned for investigation'), ('rejected', 'Rejected'),
    ], tracking=True, readonly=True, copy=False)
    approved_action = fields.Selection(ACTION_TYPES, readonly=True, copy=False)
    approved_days = fields.Integer(string='Decided Deduction (Days)', readonly=True, copy=False)
    decided_action = fields.Selection(ACTION_TYPES, compute='_compute_decision')
    expiry_status = fields.Char(compute='_compute_decision')
    authority_status = fields.Char(compute='_compute_authority')
    communication = fields.Text(tracking=True, copy=False)
    closed_on = fields.Date(readonly=True, copy=False)
    clearance_ref = fields.Integer(readonly=True, copy=False)

    @api.depends('approved_action', 'state', 'action_type', 'decision_outcome', 'warning_expiry_date')
    def _compute_decision(self):
        for case in self:
            legacy = case.state in ('decided', 'closed') and not case.decision_outcome
            case.decided_action = case.approved_action or (case.action_type if legacy else False)
            expiry = case.warning_expiry_date
            case.expiry_status = False
            if case.decided_action in WARNING_TYPES:
                case.expiry_status = ('Unknown' if not expiry else
                                      'Expired' if expiry < fields.Date.context_today(case) else 'Active')

    @api.depends('company_id', 'sanction_id.department_level', 'offense_id', 'action_type',
                 'issued_level', 'proposed_days', 'recommended_salary_deduction_days',
                 'suspension_days', 'suspension_start', 'suspension_end')
    def _compute_authority(self):
        for case in self:
            row = case.sanction_id.with_company(case.company_id or self.env.company)
            if (case.proposed_days or case.recommended_salary_deduction_days or row.salary_deduction_days
                    or case.suspension_days or case.suspension_start or case.suspension_end):
                case.authority_status = _('GM review required for deductions or suspension')
            elif (not row or row.offense_id != case.offense_id or case.is_other_offense
                  or not row.department_level):
                case.authority_status = _('Unmapped authority - HR review required')
            elif (case.action_type != row.department_level or row.action_type != case.action_type
                  or row.warning_type != case.action_type or case.issued_level != case.action_type):
                case.authority_status = _('Outside confirmed department authority')
            else:
                case.authority_status = False

    @api.constrains('proposed_days', 'gm_days', 'recommended_salary_deduction_days')
    def _check_days(self):
        for case in self:
            if min(case.proposed_days, case.gm_days, case.recommended_salary_deduction_days) < 0:
                raise ValidationError(_('Deduction days cannot be negative.'))

    department_head_id = fields.Many2one(related='department_id.manager_id.user_id', string='Department Manager')
    report_reason = fields.Text(tracking=True)
    severity = fields.Selection([('1', 'Minor'), ('2', 'Moderate'), ('3', 'Serious'),
                                 ('4', 'Gross Misconduct')], tracking=True)
    heard = fields.Selection([('yes', 'Yes'), ('no', 'No')], string='Employee Heard?', tracking=True)
    conclusion = fields.Selection([('confirmed', 'Substantiated'), ('negative', 'Not Substantiated'),
                                   ('open', 'Inconclusive')], tracking=True)
    investigation_document = fields.Binary(copy=False)
    investigation_filename = fields.Char(copy=False)
    implementation = fields.Text(tracking=True)
    acknowledgment = fields.Text(string='Employee Acknowledgment', tracking=True)
    payroll_note = fields.Text(string='Payroll Adjustment Notes', tracking=True)
    incident_date = fields.Date(string='Incident Date', required=True, default=fields.Date.today, tracking=True)
    action_type = fields.Selection(ACTION_TYPES, string='Proposed Action', tracking=True)

    offense_category = fields.Selection([
        ('attendance', 'Attendance / Lateness / Absenteeism'),
        ('conduct', 'Misconduct / Insubordination'),
        ('performance', 'Poor Performance / Negligence'),
        ('policy', 'Company Policy / Safety Violation'),
        ('integrity', 'Integrity / Fraud / Theft'),
        ('other', 'Other Incident'),
    ], string='Offense Category', required=True, default='conduct', tracking=True)

    offense_id = fields.Many2one(
        'hr.disciplinary.offense', string='Type of Offence', tracking=True, ondelete='restrict',
        domain=[('active', '=', True)],
    )
    is_other_offense = fields.Boolean(related='offense_id.is_other')
    other_offense_description = fields.Text(string='Other Offence Description', tracking=True)
    sanction_id = fields.Many2one(
        'hr.disciplinary.sanction', string='Select Occurrence', tracking=True, ondelete='restrict',
        domain="[('offense_id', '=', offense_id)]",
    )
    occurrence = fields.Char(
        string='Occurrence', related='sanction_id.occurrence_label', store=True, readonly=True,
    )
    recommended_sanction = fields.Char(string='Recommended Sanction', tracking=True)
    recommended_warning_type = fields.Selection(
        ACTION_TYPES, string='Recommended Warning Level', tracking=True,
    )
    recommended_salary_deduction_days = fields.Integer(
        string='Recommended Salary Deduction (Days)', tracking=True,
        help='Recorded separately for HR reference. Payroll processing is outside this workflow.',
    )
    recommended_action_type = fields.Selection(ACTION_TYPES, string='Recommended Action', tracking=True)

    incident_description = fields.Text(string='Incident Description / Violation', required=True, tracking=True)
    employee_explanation = fields.Text(string='Employee Explanation / Defense', tracking=True)
    hearing_date = fields.Date(string='Hearing / Committee Date', tracking=True)
    hearing_findings = fields.Text(string='Investigation & Committee Findings', tracking=True)

    suspension_days = fields.Integer(string='Suspension Duration (Days)', default=0)
    suspension_start = fields.Date(string='Suspension Start Date')
    suspension_end = fields.Date(string='Suspension End Date')

    warning_validity_months = fields.Integer(string='Warning Expiry / Validity (Months)', default=6,
                                             help="Period after which the warning record is considered expired from active consideration.")
    warning_expiry_date = fields.Date(string='Warning Expiry Date', compute='_compute_warning_expiry', store=True)

    state = fields.Selection([
        ('draft', 'Incident Logged'),
        ('explanation', 'Awaiting Employee Explanation'),
        ('inquiry', 'Under Inquiry / Hearing'),
        ('hr_review', 'Submitted to HR'),
        ('gm_review', 'Submitted to GM'),
        ('decided', 'Decision / Communication'),
        ('appealed', 'Under Appeal'),
        ('closed', 'Closed / Case Concluded'),
        ('cancelled', 'Cancelled / Exonerated'),
    ], string='Status', default='draft', tracking=True, copy=False)

    sanction_approved_by = fields.Many2one('res.users', string='Sanction Approved By', readonly=True, copy=False)

    warning_date = fields.Date(copy=False, tracking=True)
    warning_reason = fields.Text(string='Warning Reason', copy=False, tracking=True)
    department_approver_id = fields.Many2one('res.users', string='Department Approver', copy=False, tracking=True,
                                             domain="[('share', '=', False)]")
    # Keep the submitted snapshot on the case, protected by its write checks.
    supporting_file = fields.Binary(attachment=False, copy=False)
    supporting_filename = fields.Char(copy=False, tracking=True)
    submitted_file = fields.Binary(attachment=False, readonly=True, copy=False)
    submitted_filename = fields.Char(readonly=True, copy=False)
    signed_warning = fields.Binary(attachment=True, copy=False)
    signed_warning_filename = fields.Char(copy=False)
    decision_reason = fields.Text(copy=False, tracking=True)
    decision_date = fields.Date(readonly=True, copy=False)
    department_submitted_by_id = fields.Many2one('res.users', string='Department Submitted By', readonly=True, copy=False)
    hr_submitted_by_id = fields.Many2one('res.users', string='HR Escalated By', readonly=True, copy=False, index=True)
    gm_history_visible = fields.Boolean(compute='_compute_gm_history_visible', store=True, compute_sudo=True)
    hr_recorded_by_id = fields.Many2one('res.users', string='HR Recorded By', readonly=True, copy=False)
    gm_decided_by_id = fields.Many2one('res.users', string='GM Decision By', readonly=True, copy=False)
    warning_history_ids = fields.Many2many(
        'hr.disciplinary.action', relation='hr_disciplinary_warning_history_rel',
        column1='case_id', column2='prior_case_id', compute='_compute_warning_history',
        string='Disciplinary History',
    )
    can_department_submit = fields.Boolean(compute='_compute_disciplinary_permissions')
    can_hr_review = fields.Boolean(compute='_compute_disciplinary_permissions')
    can_gm_decide = fields.Boolean(compute='_compute_disciplinary_permissions')
    is_department_warning = fields.Boolean(compute='_compute_disciplinary_permissions')
    matrix_required = fields.Boolean(default=True, readonly=True, copy=False)
    disciplinary_date = fields.Date(compute='_compute_history_display', store=True)
    offense_name = fields.Char(compute='_compute_history_display', store=True)
    sanction_display = fields.Char(compute='_compute_history_display', store=True)
    history_reason = fields.Text(compute='_compute_history_display', store=True)

    @api.depends('company_id', 'employee_id.disciplinary_ids.hr_submitted_by_id',
                 'employee_id.disciplinary_ids.company_id')
    def _compute_gm_history_visible(self):
        escalated_cases = self.search([
            ('employee_id', 'in', self.employee_id.ids),
            ('company_id', 'in', self.company_id.ids),
            ('hr_submitted_by_id', '!=', False),
        ])
        escalated_pairs = {(case.employee_id.id, case.company_id.id) for case in escalated_cases}
        for case in self:
            case.gm_history_visible = (case.employee_id.id, case.company_id.id) in escalated_pairs

    @api.depends('employee_id', 'company_id')
    @api.depends_context('uid')
    def _compute_warning_history(self):
        warnings = self.search([
            ('employee_id', 'in', self.employee_id.ids),
            ('company_id', 'in', self.company_id.ids),
            ('state', '!=', 'draft'),
        ], order='disciplinary_date desc, id desc')
        for case in self:
            case.warning_history_ids = warnings.filtered(
                lambda warning: warning.employee_id == case.employee_id
                and warning.company_id == case.company_id and warning != case._origin
            )

    @api.depends(
        'warning_date', 'decision_date', 'incident_date', 'offense_id.name', 'offense_category',
        'other_offense_description', 'occurrence', 'action_type', 'recommended_sanction',
        'warning_reason', 'decision_reason', 'incident_description', 'state', 'approved_action', 'decision_outcome',
    )
    def _compute_history_display(self):
        category_labels = dict(self._fields['offense_category'].selection)
        action_labels = dict(ACTION_TYPES)
        for case in self:
            case.disciplinary_date = case.warning_date or case.decision_date or case.incident_date
            if case.offense_id:
                case.offense_name = (
                    case.other_offense_description if case.is_other_offense else case.offense_id.name
                )
            else:
                case.offense_name = category_labels.get(case.offense_category, '')
            case.sanction_display = action_labels.get(case.decided_action) or False
            case.history_reason = case.warning_reason or case.decision_reason or case.incident_description

    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        if self.employee_id:
            self.company_id = self.employee_id.company_id

    @api.onchange('offense_id')
    def _onchange_offense_id(self):
        self.sanction_id = False
        self.recommended_sanction = False
        self.recommended_warning_type = False
        self.recommended_salary_deduction_days = 0
        self.recommended_action_type = False
        if not self.is_other_offense:
            self.other_offense_description = False

    @api.onchange('sanction_id')
    def _onchange_sanction_id(self):
        if self.sanction_id and not self.is_other_offense:
            self.update(self._recommendation_values(self.sanction_id))

    @api.model
    def _recommendation_values(self, sanction):
        return {
            'recommended_sanction': sanction.recommendation,
            'recommended_warning_type': sanction.warning_type,
            'recommended_salary_deduction_days': sanction.salary_deduction_days,
            'recommended_action_type': sanction.action_type,
        }

    def _validate_offense_matrix(self):
        self.ensure_one()
        if not self.offense_id:
            if self.sanction_id:
                raise ValidationError(_('Clear the occurrence when no offence is selected.'))
            return
        if self.is_other_offense and not (self.other_offense_description or '').strip():
            raise ValidationError(_('Enter the Other Offence Description.'))
        if not self.sanction_id or self.sanction_id.offense_id != self.offense_id:
            raise ValidationError(_('Select an occurrence defined for the selected offence.'))
        if self.is_other_offense:
            if not (self.recommended_sanction or '').strip():
                raise ValidationError(_('Enter the recommended sanction for Other.'))
            return
        expected = self._recommendation_values(self.sanction_id)
        if any(self[field_name] != value for field_name, value in expected.items()):
            raise ValidationError(_('The recommendation must match the selected offence and occurrence.'))

    @api.depends('company_id.process_gm_id', 'department_id.manager_id.user_id', 'action_type', 'department_submitted_by_id', 'state')
    @api.depends_context('uid')
    def _compute_disciplinary_permissions(self):
        is_hr = self.env.user.has_group(HR_GROUP)
        for case in self:
            head = case.department_id.sudo().manager_id.user_id
            case.can_department_submit = bool(case.employee_id and (is_hr or head == self.env.user))
            case.can_hr_review = is_hr and case.company_id in self.env.companies
            case.can_gm_decide = case.company_id in self.env.companies and self.env.user in reviewers(case, gm=True)
            case.is_department_warning = case.action_type in DEPARTMENT_WARNING_TYPES

    @api.constrains('employee_id', 'company_id')
    def _check_employee_company(self):
        for case in self:
            if case.employee_id.sudo().company_id != case.company_id:
                raise ValidationError(_('Select an employee from the disciplinary case company.'))

    @api.constrains('offense_id', 'other_offense_description')
    def _check_other_offense_description(self):
        for case in self:
            if case.is_other_offense and not (case.other_offense_description or '').strip():
                raise ValidationError(_('Enter the Other Offence Description.'))

    @api.constrains('offense_id', 'sanction_id')
    def _check_occurrence_matches_offense(self):
        for case in self:
            if case.sanction_id and case.sanction_id.offense_id != case.offense_id:
                raise ValidationError(_('The occurrence does not belong to the selected offence.'))

    @api.model_create_multi
    def create(self, vals_list):
        restricted = {'decision_reason', 'effective_date', 'communication', 'gm_action', 'gm_days',
                      'hr_recommendation', 'escalation_reason'}
        if any('default_' + key in self.env.context for key in restricted):
            raise AccessError(_('Review fields cannot be supplied as defaults.'))
        for vals in vals_list:
            if any(vals.get(key) for key in restricted):
                raise AccessError(_('Review fields are unavailable in draft.'))
        if ('default_gm_history_visible' in self.env.context
                or any({'gm_history_visible', 'matrix_required'} & vals.keys() for vals in vals_list)):
            raise AccessError(_('Workflow and history control fields are managed by the disciplinary process.'))
        for vals in vals_list:
            if vals.get('state') not in (None, False, 'draft') or any(vals.get(key) for key in AUDIT_FIELDS - {'state'}):
                raise AccessError(_('Create an incident in draft and use the disciplinary workflow to submit it.'))
            vals.update(dict.fromkeys(AUDIT_FIELDS - {'state'}, False), state='draft')
            vals['matrix_required'] = True
            if vals.get('employee_id'):
                employee = self.env['hr.employee'].browse(vals['employee_id']).exists()
                if employee:
                    vals['company_id'] = employee.company_id.id
            sanction = self.env['hr.disciplinary.sanction'].browse(vals.get('sanction_id')).exists()
            offense = self.env['hr.disciplinary.offense'].browse(vals.get('offense_id')).exists()
            if sanction:
                offense = offense or sanction.offense_id
                if sanction.offense_id != offense:
                    raise ValidationError(_('The occurrence does not belong to the selected offence.'))
                vals['offense_id'] = offense.id
                if not offense.is_other:
                    vals.update(self._recommendation_values(sanction))
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('hr.disciplinary.action') or _('New')
        records = super().create(vals_list)
        for record in records:
            if not record.can_department_submit and record.manager_id.sudo().user_id != self.env.user:
                raise AccessError(_('Only HR, the department head or the direct manager may log an incident.'))
            if record.department_head_id:
                record.sudo()._sync_case_tasks()
        return records

    @api.depends('incident_date', 'warning_date', 'warning_validity_months')
    def _compute_warning_expiry(self):
        from dateutil.relativedelta import relativedelta
        for rec in self:
            date = rec.warning_date or rec.incident_date
            if date and rec.warning_validity_months:
                rec.warning_expiry_date = date + relativedelta(months=rec.warning_validity_months)
            else:
                rec.warning_expiry_date = False

    def _lock_workflow(self):
        self.check_access('write')
        self.flush_recordset()
        self.env.cr.execute('SELECT id FROM hr_disciplinary_action WHERE id IN %s ORDER BY id FOR UPDATE', [tuple(self.ids)])
        self.invalidate_recordset()
        self.check_access('write')

    def write(self, vals):
        if {'name', 'decided_action', 'expiry_status', 'authority_status'} & vals.keys() or AUDIT_FIELDS.intersection(vals) or {'gm_history_visible', 'matrix_required'} & vals.keys():
            raise AccessError(_('Use the disciplinary workflow to update the status or approval details.'))
        vals = dict(vals)
        if 'employee_id' in vals and vals['employee_id']:
            employee = self.env['hr.employee'].browse(vals['employee_id']).exists()
            if employee:
                vals['company_id'] = employee.company_id.id
        if 'offense_id' in vals and 'sanction_id' not in vals:
            vals.update({
                'sanction_id': False, 'recommended_sanction': False,
                'recommended_warning_type': False, 'recommended_salary_deduction_days': 0,
                'recommended_action_type': False,
            })
        if vals.get('sanction_id'):
            sanction = self.env['hr.disciplinary.sanction'].browse(vals['sanction_id']).exists()
            target_offense = self.env['hr.disciplinary.offense'].browse(
                vals.get('offense_id') or (self.offense_id.id if len(self) == 1 else False)
            ).exists()
            if not sanction or not target_offense or sanction.offense_id != target_offense:
                raise ValidationError(_('The occurrence does not belong to the selected offence.'))
            if not target_offense.is_other:
                vals.update(self._recommendation_values(sanction))
        edits = CASE_FIELDS.intersection(vals)
        if edits and self:
            self._lock_workflow()
            for case in self:
                gm_fields = {'decision_reason', 'effective_date', 'gm_action', 'gm_days'}
                if case.state == 'gm_review' and case.can_gm_decide and edits <= gm_fields:
                    continue
                if case.state == 'decided' and case.can_hr_review:
                    allowed = {'communication', 'implementation', 'acknowledgment', 'payroll_note'}
                    if case.decided_action in WARNING_TYPES:
                        if not case.signed_warning:
                            allowed.update({'signed_warning', 'signed_warning_filename'})
                        if not case.warning_date:
                            allowed.add('warning_date')
                        if not case.warning_reason:
                            allowed.add('warning_reason')
                    if edits <= allowed:
                        continue
                if case.state not in ('draft', 'explanation', 'inquiry', 'hr_review') or edits & (gm_fields | {'communication', 'implementation', 'acknowledgment', 'payroll_note'}):
                    raise AccessError(_('Case details are locked for this stage.'))
                if case.state == 'draft':
                    if not case.can_department_submit or edits & {'escalation_reason', 'hr_recommendation'}:
                        raise AccessError(_('Only the department head or HR may edit incident details.'))
                else:
                    case._check_hr()
                    if edits & SUPPORT_FIELDS:
                        if case.state != 'hr_review':
                            raise AccessError(_('Supporting files can only be updated during HR Review.'))
                        if 'supporting_file' in vals and not vals['supporting_file']:
                            raise ValidationError(_('Replace the Supporting File instead of removing it.'))
                    if edits & {'company_id', 'employee_id'}:
                        raise AccessError(_('The employee and company are fixed after submission.'))
                    if case.signed_warning and edits & {'signed_warning', 'signed_warning_filename', 'issued_level',
                                                        'department_approver_id', 'warning_date', 'warning_reason'}:
                        raise AccessError(_('Submitted signed evidence is locked.'))
                    if case.hr_submitted_by_id and edits & {'sanction_id', 'offense_id', 'recommended_sanction',
                            'recommended_warning_type', 'recommended_salary_deduction_days', 'recommended_action_type',
                            'other_offense_description'}:
                        raise AccessError(_('The original matrix recommendation is locked.'))
        reviewed = self.filtered(lambda case: case.state == 'hr_review') if edits else self.browse()
        result = super().write(vals)
        if 'employee_id' in vals:
            for case in self.filtered(lambda r: r.state == 'draft'):
                case.sudo()._sync_case_tasks()
        if reviewed:
            labels = ', '.join(self._fields[key].string for key in sorted(edits))
            for case in reviewed:
                case.message_post(body=_('HR updated: %s', labels), subtype_xmlid='mail.mt_note')
        return result

    def _prior_incidents(self):
        self.ensure_one()
        return self.warning_history_ids.filtered(
            lambda case: (case.incident_date, case.id) < (self.incident_date, self.id))

    def _check_stage(self, states):
        self.ensure_one()
        self.check_access('write')
        self._lock_workflow()
        if self.state not in states:
            raise UserError(_('This action is unavailable at the current stage.'))

    def _check_hr(self):
        if not self.can_hr_review:
            raise AccessError(_('Only HR can review or record this disciplinary case.'))

    def _validate_signed_warning(self):
        if not (self.warning_date and self.signed_warning):
            raise ValidationError(_('Enter the warning date and attach the signed warning.'))

    def _advance_case(self, values):
        # All callers already hold the workflow lock and checked the acting role.
        super().write(values)
        self.sudo()._sync_case_tasks()

    def _sync_case_tasks(self):
        self.ensure_one()
        kind = self.env.ref('hr_process.activity_type_disciplinary_review')
        tasks = self.activity_ids.filtered(lambda task: task.activity_type_id == kind)
        title = {
            'draft': _('Review incident and submit to HR'),
            'hr_review': _('Review disciplinary case'),
            'explanation': _('Record employee explanation'),
            'inquiry': _('Complete disciplinary investigation'),
            'gm_review': _('Decide disciplinary case'),
            'decided': _('Communicate and close disciplinary case'),
        }.get(self.state)
        if not title:
            tasks.action_feedback()
            return
        gm = self.state == 'gm_review'
        users = self.department_head_id if self.state == 'draft' else reviewers(self, gm, required=gm)
        eligible = self.env['res.users']
        for user in users:
            if not user.active or user.share or self.company_id not in user.company_ids:
                continue
            case = self.with_user(user).with_context(allowed_company_ids=self.company_id.ids)
            if case.has_access('read') and case.has_access('write') and (
                    case.can_gm_decide if gm else case.can_department_submit if self.state == 'draft' else case.can_hr_review):
                eligible |= user
        if self.state == 'draft' and not eligible:
            tasks.action_feedback()
            return
        if not gm:
            eligible = (eligible & self.hr_submitted_by_id or eligible & self.hr_recorded_by_id
                        or eligible & self.employee_id.hr_responsible_id or eligible)
        if not eligible:
            raise UserError(_('No eligible reviewer for %(step)s in %(company)s. Check company access, approval groups and separation of duties.',
                              step=title, company=self.company_id.name))
        summary = '%s - %s' % (title, self.name)
        for task in tasks:
            if task.user_id in eligible and task.summary == summary:
                eligible -= task.user_id
            else:
                task.action_feedback()
        for user in eligible:
            self.activity_schedule(activity_type_id=kind.id, user_id=user.id, summary=summary)

    def action_department_submit(self):
        self._check_stage(('draft',))
        if not self.can_department_submit:
            raise AccessError(_('Only the department head or HR can submit this case to HR.'))
        evidence = self.with_context(bin_size=False, bin_size_supporting_file=False).supporting_file
        if not evidence:
            raise ValidationError(_('Upload a Supporting File before submitting this case to HR.'))
        if self.matrix_required:
            self._validate_offense_matrix()
        vals = {
            'state': 'hr_review', 'department_submitted_by_id': self.env.uid,
            'department_approver_id': self.department_head_id.id,
            'submitted_file': evidence, 'submitted_filename': self.supporting_filename or _('Supporting File'),
        }
        if self.issued_level or self.signed_warning or self.warning_date:
            if not self.issued_level or not (self.warning_reason or '').strip():
                raise ValidationError(_('Enter the issued warning level and reason.'))
            self._validate_signed_warning()
        self._advance_case(vals)
        self.message_post(body=_('Disciplinary case submitted to HR.'))

    def action_hr_resolve(self):
        self._check_stage(('hr_review',))
        self._check_hr()
        if (self.action_type not in ('none', 'corrective') or self.issued_level or self.signed_warning
                or self.proposed_days or self.suspension_days or self.recommended_salary_deduction_days):
            raise UserError(_('Use the warning or escalation route for sanctions.'))
        today = fields.Date.context_today(self)
        self._advance_case(dict(state='decided', approved_action=self.action_type,
                                hr_recorded_by_id=self.env.uid, sanction_approved_by=self.env.uid,
                                decision_outcome='resolved', decision_date=today, effective_date=today))

    def action_hr_record_warning(self):
        self._check_stage(('hr_review',))
        self._check_hr()
        if self.authority_status:
            raise UserError(self.authority_status)
        if not self.is_department_warning:
            raise UserError(_('Select a department-level warning or submit the case to GM.'))
        if self.matrix_required:
            self._validate_offense_matrix()
        head = self.department_head_id
        if not head or (self.department_approver_id and self.department_approver_id != head):
            raise ValidationError(_('Check the issuing department manager on the employee department.'))
        if not (self.warning_reason or '').strip():
            raise ValidationError(_('Enter the warning reason.'))
        self._validate_signed_warning()
        self._advance_case({
            'state': 'decided', 'decision_outcome': 'recorded', 'approved_action': self.action_type,
            'effective_date': self.warning_date, 'sanction_approved_by': head.id, 'department_approver_id': head.id,
            'hr_recorded_by_id': self.env.uid, 'decision_date': fields.Date.context_today(self),
        })
        self.message_post(body=_('HR recorded the department warning for communication.'))

    def action_hr_submit_gm(self):
        self._check_stage(('hr_review',))
        self._check_hr()
        if not self.action_type:
            raise ValidationError(_('Select the proposed action before submitting to GM.'))
        if self.matrix_required:
            self._validate_offense_matrix()
        if not (self.escalation_reason or '').strip() or not (self.hr_recommendation or '').strip():
            raise ValidationError(_('Provide the escalation reason and HR recommendation.'))
        self._advance_case({
            'state': 'gm_review', 'hr_submitted_by_id': self.env.uid,
            'escalation_date': fields.Date.context_today(self),
            'original_recommendation': self.original_recommendation or self.hr_recommendation,
            'gm_action': self.action_type, 'gm_days': self.proposed_days,
            'decision_reason': False, 'effective_date': fields.Date.context_today(self),
            'decision_outcome': False, 'gm_decided_by_id': False, 'decision_date': False,
        })
        self.message_post(body=_('Submitted to GM: %(proposal)s. Reason: %(why)s',
                                 proposal=self.hr_recommendation, why=self.escalation_reason))

    def _gm_decide(self, outcome):
        self._check_stage(('gm_review',))
        if self.env.user not in reviewers(self, gm=True, required=True):
            raise AccessError(_('Only the company\'s configured General Manager can decide this case.'))
        today = fields.Date.context_today(self)
        # Older pending cases had blank GM fields until a modification was entered.
        action = self.gm_action or self.action_type
        days = self.gm_days if self.gm_action or self.gm_days else self.proposed_days
        if outcome == 'approved' and (action != self.action_type or days != self.proposed_days):
            outcome = 'modified'
        reason = (self.decision_reason or '').strip()
        if outcome != 'approved' and not reason:
            raise ValidationError(_('Enter a reason to modify, reject or return the case.'))
        vals = dict(state='inquiry' if outcome == 'returned' else 'decided',
                    decision_outcome=outcome, gm_decided_by_id=self.env.uid, decision_date=today,
                    effective_date=self.effective_date or today)
        if outcome in ('approved', 'modified'):
            if not action:
                raise ValidationError(_('Select the GM action.'))
            vals.update(approved_action=action, approved_days=days, gm_action=action, gm_days=days,
                        sanction_approved_by=self.env.uid)
        if outcome == 'returned' and self.hearing_findings:
            self.message_post(body=_('Prior investigation findings: %s', self.hearing_findings))
            vals.update(hearing_findings=False, hearing_date=False)
        self.message_post(body=_('GM decision: %(result)s on %(date)s. %(reason)s',
                                 result=outcome, date=today, reason=reason))
        self._advance_case(vals)

    def action_gm_approve(self):
        self._gm_decide('approved')

    def action_gm_reject(self):
        self._gm_decide('rejected')

    def action_gm_return(self):
        self._gm_decide('returned')

    def action_request_explanation(self):
        self._check_stage(('hr_review',))
        self._check_hr()
        self._advance_case({'state': 'explanation'})
        self.message_post(body=_('Further investigation requested.'))

    def action_proceed_inquiry(self):
        self._check_stage(('explanation',))
        self._check_hr()
        self._advance_case({'state': 'inquiry'})
        self.message_post(body=_('Explanation received. Case forwarded to Disciplinary Hearing / Committee.'))

    def action_return_to_hr_review(self):
        """Return a completed hearing to HR for the existing warning/GM decision paths."""
        self._check_stage(('inquiry',))
        self._check_hr()
        if not self.hearing_date or not (self.hearing_findings or '').strip():
            raise ValidationError(_('Enter the hearing date and findings before submitting the case to HR.'))
        self._advance_case({'state': 'hr_review'})
        self.message_post(body=_('Hearing completed. Case returned to HR for action and approval.'))

    def action_decide_sanction(self):
        return self.action_hr_record_warning() if not self.authority_status else self.action_hr_submit_gm()

    def action_close_case(self):
        self._check_stage(('decided',))
        self._check_hr()
        if not (self.communication or '').strip():
            raise ValidationError(_('Record communication of the decision before closing.'))
        if self.decided_action in WARNING_TYPES:
            if not (self.warning_reason or '').strip():
                raise ValidationError(_('Provide the warning reason.'))
            self._validate_signed_warning()
        self._advance_case({'state': 'closed', 'closed_on': fields.Date.context_today(self)})
        self.message_post(body=_('Disciplinary case closed and archived into employee records.'))

    def action_cancel(self):
        self._check_stage(('draft', 'hr_review', 'explanation', 'inquiry'))
        if self.state != 'draft' or not self.can_department_submit:
            self._check_hr()
        self._advance_case({'state': 'cancelled'})
        self.message_post(body=_('Case cancelled or employee exonerated by %s.', self.env.user.name))

    @api.ondelete(at_uninstall=False)
    def _protect_decision_history(self):
        if any(case.state != 'draft' for case in self):
            raise UserError(_('Only draft disciplinary cases can be deleted.'))

    def action_trigger_dismissal_clearance(self):
        """When action is dismissal, seamlessly initiate exit clearance."""
        self.ensure_one()
        self._check_stage(('decided',))
        self._check_hr()
        if self.decided_action != 'dismissal' or not self.gm_decided_by_id or not self.sanction_approved_by:
            raise UserError(_("Exit clearance can only be initiated when penalty is Dismissal / Termination."))

        if 'hr.clearance' in self.env:
            clearance = self.env['hr.clearance'].browse(self.clearance_ref).exists()
            if not clearance:
                values = {'employee_id': self.employee_id.id}
                if 'termination_reason' in clearance._fields and 'company_decision' in dict(
                        clearance._fields['termination_reason']._description_selection(self.env)):
                    values['termination_reason'] = 'company_decision'
                if self.effective_date and 'date_of_termination' in clearance._fields:
                    values['date_of_termination'] = self.effective_date
                clearance = self.env['hr.clearance'].with_company(self.company_id).create(values)
                super().write({'clearance_ref': clearance.id})
            return {
                'name': _('Employee Clearance'),
                'type': 'ir.actions.act_window',
                'res_model': 'hr.clearance',
                'res_id': clearance.id,
                'view_mode': 'form',
            }

        return {
            'name': _('Employee Offboarding / Departure'),
            'type': 'ir.actions.act_window',
            'res_model': 'hr.departure.wizard',
            'views': [[False, 'form']],
            'target': 'new',
            'context': {
                'active_id': self.employee_id.id,
                'active_ids': self.employee_id.ids,
                'default_employee_id': self.employee_id.id,
            },
        }
