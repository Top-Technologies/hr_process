from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


# Employee versions require the complete installed payroll registry on upgrade.
@tagged('post_install', '-at_install')
class TestDisciplinaryMatrixAndWorkflow(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.company
        base_user = cls.env.ref('base.group_user')
        hr_user_group = cls.env.ref('hr.group_hr_user')

        cls.department_user = cls.env['res.users'].create({
            'name': 'Disciplinary Department Head',
            'login': 'disciplinary_department_head',
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set(base_user.ids)],
        })
        cls.hr_user = cls.env['res.users'].create({
            'name': 'Disciplinary HR Officer',
            'login': 'disciplinary_hr_officer',
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set((base_user | hr_user_group).ids)],
        })
        cls.gm_user = cls.env['res.users'].create({
            'name': 'Disciplinary GM',
            'login': 'disciplinary_gm',
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set(base_user.ids)],
        })
        company.process_gm_id = cls.gm_user
        cls.head_employee = cls.env['hr.employee'].create({
            'name': 'Department Head', 'company_id': company.id,
            'user_id': cls.department_user.id,
        })
        cls.department = cls.env['hr.department'].create({
            'name': 'Disciplinary Test Department', 'company_id': company.id,
            'manager_id': cls.head_employee.id,
        })
        cls.job = cls.env['hr.job'].create({
            'name': 'Disciplinary Test Job', 'company_id': company.id,
            'description': '<p>Test job description</p>',
        })
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Disciplinary Test Employee', 'company_id': company.id,
            'department_id': cls.department.id, 'parent_id': cls.head_employee.id,
            'job_id': cls.job.id,
        })

    def _case_values(self, offense, sanction, **extra):
        return {
            'employee_id': self.employee.id,
            'offense_id': offense.id,
            'sanction_id': sanction.id,
            'incident_description': 'Documented test incident.',
            'supporting_file': b'b3JpZ2luYWw=', 'supporting_filename': 'original.txt',
            **extra,
        }

    def test_single_occurrence_offense_and_employee_job_details(self):
        offense = self.env.ref('hr_process.disciplinary_offense_01')
        self.assertEqual(offense.sanction_ids.mapped('occurrence'), ['1'])
        case = self.env['hr.disciplinary.action'].create(
            self._case_values(offense, offense.sanction_ids)
        )
        self.assertEqual(case.recommended_action_type, 'dismissal')
        self.assertEqual(case.recommended_sanction, 'Dismissal')
        self.assertEqual(case.job_id, self.job)
        self.assertIn('Test job description', case.job_description)

    def test_warning_and_salary_deduction_are_separate(self):
        offense = self.env.ref('hr_process.disciplinary_offense_19')
        sanction = offense.sanction_ids.filtered(lambda item: item.occurrence == '1')
        case = self.env['hr.disciplinary.action'].create(
            self._case_values(offense, sanction)
        )
        self.assertEqual(case.recommended_warning_type, 'first_written')
        self.assertEqual(case.recommended_salary_deduction_days, 7)
        self.assertEqual(case.recommended_action_type, 'first_written')

    def test_other_requires_description_and_keeps_manual_recommendation(self):
        offense = self.env.ref('hr_process.disciplinary_offense_26')
        sanction = offense.sanction_ids.filtered(lambda item: item.occurrence == '2')
        with self.assertRaises(ValidationError):
            self.env['hr.disciplinary.action'].create(
                self._case_values(offense, sanction, recommended_sanction='Manual recommendation')
            )
        case = self.env['hr.disciplinary.action'].create(self._case_values(
            offense, sanction,
            other_offense_description='Unlisted policy breach',
            recommended_sanction='Written warning after HR review',
            recommended_warning_type='first_written',
            recommended_salary_deduction_days=2,
        ))
        self.assertEqual(case.recommended_sanction, 'Written warning after HR review')
        self.assertEqual(case.recommended_salary_deduction_days, 2)

    def _pending_gm(self):
        row = self.env.ref('hr_process.disciplinary_sanction_22_1')
        case = self.env['hr.disciplinary.action'].with_user(self.department_user).create(
            self._case_values(row.offense_id, row, action_type='first_written', proposed_days=2))
        case.action_department_submit()
        review = case.with_user(self.hr_user)
        review.write({'hr_recommendation': 'Original', 'escalation_reason': 'Penalty'})
        review.action_hr_submit_gm()
        return case.with_user(self.gm_user)

    def test_simple_gm_decision(self):
        case = self._pending_gm()
        self.assertEqual((case.gm_action, case.gm_days), ('first_written', 2))
        self.assertEqual(case.effective_date, fields.Date.context_today(case))
        case.effective_date = '2026-12-15'
        case.action_gm_approve()
        self.assertEqual(case.decision_outcome, 'approved')
        self.assertEqual(case.approved_days, 2)
        self.assertEqual(str(case.effective_date), '2026-12-15')
        self.assertNotIn(self.gm_user, case.sudo().activity_ids.user_id)

    def test_modified_and_rejected_decisions(self):
        for changes in [{'gm_days': 0}, {'gm_action': 'second_written'}]:
            case = self._pending_gm()
            case.write(changes)
            with self.assertRaises(ValidationError):
                case.action_gm_approve()
            case.decision_reason = 'Adjusted after review'
            case.action_gm_approve()
            self.assertEqual(case.decision_outcome, 'modified')
            self.assertEqual((case.action_type, case.proposed_days), ('first_written', 2))
            self.assertEqual((case.approved_action, case.approved_days), (case.gm_action, case.gm_days))
        case = self._pending_gm()
        for method in (case.action_gm_reject, case.action_gm_return):
            with self.assertRaises(ValidationError):
                method()
        case.decision_reason = 'Insufficient evidence'
        case.action_gm_reject()
        self.assertEqual(case.decision_outcome, 'rejected')

    def test_company_gm_routing(self):
        company = self.env.company
        self.assertEqual(company.process_gm_id, self.gm_user)
        self.assertFalse(self.gm_user.with_user(self.gm_user).has_group('hr_process.group_disciplinary_gm'))
        self.hr_user.write({'group_ids': [Command.link(self.env.ref('hr_process.group_disciplinary_gm').id)]})
        case = self._pending_gm()
        self.assertEqual(case.sudo().activity_ids.user_id, self.gm_user)
        with self.assertRaises(AccessError):
            case.with_user(self.hr_user).action_gm_approve()
        case.action_gm_approve()

    def test_department_hr_gm_escalation(self):
        offense = self.env.ref('hr_process.disciplinary_offense_01')
        case = self.env['hr.disciplinary.action'].with_user(self.department_user).create(
            self._case_values(offense, offense.sanction_ids, action_type='dismissal')
        )
        case.with_user(self.department_user).action_department_submit()
        self.assertIn(self.hr_user, case.sudo().activity_ids.user_id)
        pending = case.sudo().activity_ids.ids
        case.sudo()._sync_case_tasks()
        self.assertEqual(case.sudo().activity_ids.ids, pending)
        self.assertEqual(case.state, 'hr_review')
        hr_case = case.with_user(self.hr_user)
        with self.assertRaises(ValidationError):
            hr_case.action_hr_submit_gm()
        hr_case.write({'hr_recommendation': 'Original', 'escalation_reason': 'Beyond department authority'})
        hr_case.action_hr_submit_gm()
        with self.assertRaises(AccessError):
            hr_case.action_gm_approve()
        gm_case = case.with_user(self.gm_user)
        gm_case.write({'decision_reason': 'Obtain a statement.'})
        self.assertIn(self.gm_user, case.sudo().activity_ids.user_id)
        self.assertNotIn(self.hr_user, case.sudo().activity_ids.user_id)
        gm_case.action_gm_return()
        self.assertEqual(case.sudo().activity_ids.user_id, self.hr_user)
        hr_case.write({'hearing_date': '2026-12-10', 'hearing_findings': 'Reviewed statement',
                       'hr_recommendation': 'Updated'})
        hr_case.action_return_to_hr_review()
        hr_case.action_hr_submit_gm()
        self.assertEqual(hr_case.original_recommendation, 'Original')
        self.assertFalse(hr_case.decided_action)
        self.assertEqual(case.state, 'gm_review')
        gm_case = case.with_user(self.gm_user)
        gm_case.write({'effective_date': '2026-12-11', 'decision_reason': 'The documented matrix requires GM approval.'})
        gm_case.action_gm_approve()
        self.assertEqual(case.state, 'decided')
        self.assertEqual(case.gm_decided_by_id, self.gm_user)

    def test_warning_authority_and_communication(self):
        row = self.env.ref('hr_process.disciplinary_sanction_22_1')
        values = self._case_values(
            row.offense_id, row, action_type='first_written', issued_level='first_written',
            warning_reason='Written warning', warning_date='2026-12-10', signed_warning=b'c2lnbmVk',
        )
        case = self.env['hr.disciplinary.action'].with_user(self.department_user).create(values)
        case.action_department_submit()
        hr_case = case.with_user(self.hr_user)
        with self.assertRaises(UserError):
            hr_case.action_hr_record_warning()
        row.department_level = 'first_written'
        hr_case.proposed_days = 2
        with self.assertRaises(UserError):
            hr_case.action_hr_record_warning()
        hr_case.proposed_days = 0
        hr_case.action_hr_record_warning()
        self.assertEqual(hr_case.decided_action, 'first_written')
        with self.assertRaises(ValidationError):
            hr_case.action_close_case()
        hr_case.communication = 'Delivered'
        hr_case.action_close_case()
        self.assertEqual(hr_case.state, 'closed')

    def test_supporting_file_submission_and_hr_edit(self):
        offense = self.env.ref('hr_process.disciplinary_offense_01')
        values = self._case_values(offense, offense.sanction_ids, supporting_file=False,
                                   supporting_filename=False, action_type='dismissal')
        case = self.env['hr.disciplinary.action'].with_user(self.department_user).create(values)
        self.assertEqual(case.state, 'draft')
        with self.assertRaisesRegex(ValidationError, 'Supporting File'):
            case.action_department_submit()
        case.write({'supporting_file': b'b3JpZ2luYWw=', 'supporting_filename': 'original.txt'})
        case.with_context(bin_size=True).action_department_submit()
        self.assertEqual(case.state, 'hr_review')
        for change in ({'incident_description': 'Rewrite'}, {'supporting_file': b'bmV3'}):
            with self.assertRaises(AccessError):
                case.write(change)
        review = case.with_user(self.hr_user)
        review.write({'incident_description': 'Reviewed', 'supporting_file': b'bmV3',
                      'supporting_filename': 'revised.txt'})
        self.assertEqual(review.incident_description, 'Reviewed')
        self.assertEqual(review.supporting_file, b'bmV3')
        self.assertEqual(review.submitted_file, b'b3JpZ2luYWw=')
        self.assertEqual(review.submitted_filename, 'original.txt')
        self.assertFalse(review.signed_warning)
        self.assertTrue(any(m.author_id == self.hr_user.partner_id and 'Supporting File' in m.body
                            for m in review.message_ids))
        with self.assertRaises(AccessError):
            review.write({'submitted_file': False})
        with self.assertRaises(ValidationError):
            review.write({'supporting_file': False})
        review.write({'hr_recommendation': 'Review', 'escalation_reason': 'Serious'})
        review.action_hr_submit_gm()
        with self.assertRaises(AccessError):
            review.write({'supporting_file': b'bmV3'})
