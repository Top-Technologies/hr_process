# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


WARNING_TYPES = ('verbal', 'first_written', 'second_written', 'final_written')
DEPARTMENT_WARNING_TYPES = ('verbal', 'first_written', 'second_written')
GM_GROUP = 'hr_process.group_disciplinary_gm'
HR_GROUP = 'hr.group_hr_user'
ACTION_TYPES = [
    ('verbal', 'Verbal Warning'),
    ('first_written', 'First Written Warning'),
    ('second_written', 'Second Written Warning'),
    ('final_written', 'Final Written Warning'),
    ('suspension', 'Suspension'),
    ('demotion', 'Disciplinary Demotion'),
    ('dismissal', 'Dismissal / Termination'),
]
OCCURRENCES = [
    ('1', '1st Occurrence'), ('2', '2nd Occurrence'),
    ('3', '3rd Occurrence'), ('4', '4th Occurrence'),
]
AUDIT_FIELDS = {
    'state', 'sanction_approved_by', 'department_submitted_by_id', 'hr_submitted_by_id',
    'hr_recorded_by_id', 'gm_decided_by_id', 'decision_date', 'hearing_completed',
}
GM_EDITABLE_FIELDS = {
    'offense_id', 'other_offense_description', 'sanction_id', 'recommended_sanction',
    'recommended_warning_type', 'recommended_salary_deduction_days', 'recommended_action_type', 'action_type',
}
CASE_FIELDS = {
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

    incident_date = fields.Date(string='Incident Date', required=True, default=fields.Date.today, tracking=True)
    action_type = fields.Selection(ACTION_TYPES, string='Action / Penalty Type', tracking=True)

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
    hearing_completed = fields.Boolean(string='Hearing Completed', readonly=True, copy=False, tracking=True)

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
        ('decided', 'Sanction Decided / Approved'),
        ('appealed', 'Under Appeal'),
        ('closed', 'Closed / Case Concluded'),
        ('cancelled', 'Cancelled / Exonerated'),
    ], string='Status', default='draft', tracking=True, copy=False)

    sanction_approved_by = fields.Many2one('res.users', string='Sanction Approved By', readonly=True, copy=False)

    warning_date = fields.Date(copy=False, tracking=True)
    warning_reason = fields.Text(string='Warning Reason', copy=False, tracking=True)
    department_approver_id = fields.Many2one('res.users', string='Department Approver', copy=False, tracking=True,
                                             domain="[('share', '=', False)]")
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
        ], order='decision_date desc, warning_date desc, incident_date desc, id desc')
        for case in self:
            case.warning_history_ids = warnings.filtered(
                lambda warning: warning.employee_id == case.employee_id
                and warning.company_id == case.company_id and warning != case._origin
            )

    @api.depends(
        'warning_date', 'decision_date', 'incident_date', 'offense_id.name', 'offense_category',
        'other_offense_description', 'occurrence', 'action_type', 'recommended_sanction',
        'warning_reason', 'decision_reason', 'incident_description',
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
            case.sanction_display = action_labels.get(case.action_type) or case.recommended_sanction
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

    @api.depends('department_id.manager_id.user_id', 'action_type')
    @api.depends_context('uid')
    def _compute_disciplinary_permissions(self):
        is_hr = self.env.user.has_group(HR_GROUP)
        is_gm = self.env.user.has_group(GM_GROUP)
        for case in self:
            head = case.department_id.sudo().manager_id.user_id
            case.can_department_submit = bool(case.employee_id and (is_hr or head == self.env.user))
            case.can_hr_review = is_hr
            case.can_gm_decide = is_gm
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
        return super().create(vals_list)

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
        if AUDIT_FIELDS.intersection(vals) or {'gm_history_visible', 'matrix_required'} & vals.keys():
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
                recommendations = self._recommendation_values(sanction)
                gm_can_edit = bool(self) and all(
                    case.state == 'gm_review' and case.can_gm_decide for case in self
                )
                if gm_can_edit:
                    for field_name, value in recommendations.items():
                        vals.setdefault(field_name, value)
                else:
                    vals.update(recommendations)
        edits = CASE_FIELDS.intersection(vals)
        if edits and self:
            self._lock_workflow()
            for case in self:
                if (case.state == 'decided' and case.hr_submitted_by_id and case.can_hr_review
                        and case.action_type in WARNING_TYPES and not (case.signed_warning and case.warning_date)
                        and edits <= {'warning_date', 'signed_warning', 'signed_warning_filename'}):
                    continue
                if case.state in ('gm_review', 'decided', 'closed', 'cancelled', 'appealed'):
                    if (case.state == 'gm_review' and case.can_gm_decide
                            and edits <= (GM_EDITABLE_FIELDS | {'decision_reason'})):
                        continue
                    raise AccessError(_('Case details are locked for the current stage.'))
                if case.state == 'hr_review' and not case.can_hr_review:
                    raise AccessError(_('Only HR can edit a submitted case.'))
                if case.state != 'draft' and edits.intersection({'employee_id', 'company_id'}):
                    raise AccessError(_('The employee and company are fixed after submission.'))
        gm_changed = bool(edits & GM_EDITABLE_FIELDS)
        result = super().write(vals)
        if gm_changed:
            labels = ', '.join(self._fields[field_name].string for field_name in sorted(edits & GM_EDITABLE_FIELDS))
            for case in self.filtered(lambda item: item.state == 'gm_review' and item.can_gm_decide):
                case.message_post(body=_('GM updated before approval: %s', labels))
        return result

    def _check_stage(self, states):
        self.ensure_one()
        self._lock_workflow()
        if self.state not in states:
            raise UserError(_('This action is unavailable at the current stage.'))

    def _check_hr(self):
        if not self.can_hr_review:
            raise AccessError(_('Only HR can review or record this disciplinary case.'))

    def _validate_signed_warning(self):
        if not (self.warning_date and self.signed_warning):
            raise ValidationError(_('Enter the warning date and attach the signed warning.'))

    def action_department_submit(self):
        self._check_stage(('draft',))
        if not self.can_department_submit:
            raise AccessError(_('Only the department head or HR can submit this case to HR.'))
        if self.matrix_required:
            self._validate_offense_matrix()
        vals = {'state': 'hr_review', 'department_submitted_by_id': self.env.uid}
        if self.is_department_warning and self.department_id.sudo().manager_id.user_id == self.env.user:
            vals['department_approver_id'] = self.env.uid
        super().write(vals)
        self.message_post(body=_('Disciplinary case submitted to HR.'))

    def action_hr_record_warning(self):
        self._check_stage(('hr_review', 'inquiry'))
        self._check_hr()
        if not self.is_department_warning:
            raise UserError(_('Select a department-level warning or submit the case to GM.'))
        if self.matrix_required:
            self._validate_offense_matrix()
        if not self.department_approver_id:
            raise ValidationError(_('Enter the approver who issued the warning.'))
        if not (self.warning_reason or '').strip():
            raise ValidationError(_('Enter the warning reason.'))
        self._validate_signed_warning()
        super().write({
            'state': 'closed', 'sanction_approved_by': self.department_approver_id.id,
            'hr_recorded_by_id': self.env.uid, 'decision_date': fields.Date.context_today(self),
        })
        self.message_post(body=_('HR recorded and closed the department warning.'))

    def action_hr_submit_gm(self):
        self._check_stage(('hr_review', 'inquiry'))
        self._check_hr()
        if not self.action_type:
            raise ValidationError(_('Select the proposed action before submitting to GM.'))
        if self.matrix_required:
            self._validate_offense_matrix()
        super().write({'state': 'gm_review', 'hr_submitted_by_id': self.env.uid})
        self.message_post(body=_('HR submitted the case to GM for a decision.'))

    def _check_gm_decision(self):
        self._check_stage(('gm_review',))
        if not self.can_gm_decide:
            raise AccessError(_('Only a Disciplinary GM Approver can decide this case.'))
        if not self.action_type:
            raise ValidationError(_('Select the decided action before GM approval.'))
        if not (self.decision_reason or '').strip():
            raise ValidationError(_('Enter the GM decision reason.'))

    def action_gm_approve(self):
        self._check_gm_decision()
        self.message_post(body=_('GM approved the disciplinary action.'))
        super().write({
            'state': 'decided', 'sanction_approved_by': self.env.uid,
            'gm_decided_by_id': self.env.uid, 'decision_date': fields.Date.context_today(self),
        })

    def action_gm_reject(self):
        self._check_gm_decision()
        self.message_post(body=_('GM rejected the proposed disciplinary action.'))
        super().write({
            'state': 'cancelled', 'gm_decided_by_id': self.env.uid, 'decision_date': fields.Date.context_today(self),
        })

    def action_request_explanation(self):
        self._check_stage(('draft', 'hr_review'))
        if self.state == 'hr_review':
            self._check_hr()
            if self.hearing_completed:
                raise UserError(_('An explanation cannot be requested again after the hearing is complete.'))
        super().write({'state': 'explanation'})
        self.message_post(body=_('Explanation formally requested from employee regarding the reported incident.'))

    def action_proceed_inquiry(self):
        self._check_stage(('explanation',))
        super().write({'state': 'inquiry'})
        self.message_post(body=_('Explanation received. Case forwarded to Disciplinary Hearing / Committee.'))

    def action_return_to_hr_review(self):
        """Return a completed hearing to HR for the existing warning/GM decision paths."""
        self._check_stage(('inquiry',))
        self._check_hr()
        if not self.hearing_date or not (self.hearing_findings or '').strip():
            raise ValidationError(_('Enter the hearing date and findings before submitting the case to HR.'))
        super().write({'state': 'hr_review', 'hearing_completed': True})
        self.message_post(body=_('Hearing completed. Case returned to HR for action and approval.'))

    def action_decide_sanction(self):
        return self.action_hr_record_warning() if self.is_department_warning else self.action_hr_submit_gm()

    def action_close_case(self):
        self._check_stage(('decided',))
        self._check_hr()
        if self.hr_submitted_by_id and self.action_type in WARNING_TYPES:
            self._validate_signed_warning()
        super().write({'state': 'closed'})
        self.message_post(body=_('Disciplinary case closed and archived into employee records.'))

    def action_cancel(self):
        self._check_stage(('draft', 'hr_review', 'explanation', 'inquiry'))
        if self.state != 'draft':
            self._check_hr()
        super().write({'state': 'cancelled'})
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
        if self.action_type != 'dismissal':
            raise UserError(_("Exit clearance can only be initiated when penalty is Dismissal / Termination."))

        if 'hr.clearance' in self.env:
            clearance = self.env['hr.clearance'].create({
                'employee_id': self.employee_id.id,
            })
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
