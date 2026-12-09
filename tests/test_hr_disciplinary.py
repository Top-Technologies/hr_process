from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase


class TestDisciplinaryMatrixAndWorkflow(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.company
        base_user = cls.env.ref('base.group_user')
        hr_user_group = cls.env.ref('hr.group_hr_user')
        hr_manager_group = cls.env.ref('hr.group_hr_manager')
        gm_group = cls.env.ref('hr_process.group_disciplinary_gm')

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
            'group_ids': [Command.set((base_user | hr_user_group | hr_manager_group).ids)],
        })
        cls.gm_user = cls.env['res.users'].create({
            'name': 'Disciplinary GM',
            'login': 'disciplinary_gm',
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set((base_user | gm_group).ids)],
        })
        cls.head_employee = cls.env['hr.employee'].with_user(cls.hr_user).create({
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
        cls.employee = cls.env['hr.employee'].with_user(cls.hr_user).create({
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


    def _complete_hearing(self, case):
        case.with_user(self.department_user).action_department_submit()
        case.with_user(self.hr_user).action_request_explanation()
        case.with_user(self.hr_user).write({'employee_explanation': 'Employee explanation recorded.'})
        case.with_user(self.hr_user).action_proceed_inquiry()
        case.with_user(self.hr_user).write({
            'hearing_date': fields.Date.today(),
            'hearing_findings': 'The committee reviewed the explanation and evidence.',
        })
        case.with_user(self.hr_user).action_return_to_hr_review()
        self.assertEqual(case.state, 'hr_review')
        self.assertTrue(case.hearing_completed)
        with self.assertRaises(UserError):
            case.with_user(self.hr_user).action_request_explanation()

    def test_completed_hearing_to_hr_warning_final_approval(self):
        offense = self.env.ref('hr_process.disciplinary_offense_19')
        sanction = offense.sanction_ids.filtered(lambda item: item.occurrence == '1')
        case = self.env['hr.disciplinary.action'].with_user(self.department_user).create(
            self._case_values(offense, sanction, action_type='first_written')
        )
        self._complete_hearing(case)
        case.with_user(self.hr_user).write({
            'warning_date': fields.Date.today(),
            'warning_reason': 'The first written warning is approved after the hearing.',
            'signed_warning': 'c2lnbmVkIHdhcm5pbmc=',
            'signed_warning_filename': 'signed-warning.txt',
        })
        case.with_user(self.hr_user).action_hr_record_warning()
        self.assertEqual(case.state, 'closed')
        self.assertEqual(case.hr_recorded_by_id, self.hr_user)
        self.assertTrue(case.hearing_completed)

    def test_completed_hearing_to_gm_final_approval(self):
        offense = self.env.ref('hr_process.disciplinary_offense_01')
        case = self.env['hr.disciplinary.action'].with_user(self.department_user).create(
            self._case_values(offense, offense.sanction_ids, action_type='dismissal')
        )
        self._complete_hearing(case)
        case.with_user(self.hr_user).action_hr_submit_gm()
        self.assertEqual(case.state, 'gm_review')
        gm_case = case.with_user(self.gm_user)
        revised_offense = self.env.ref('hr_process.disciplinary_offense_19')
        revised_occurrence = revised_offense.sanction_ids.filtered(lambda item: item.occurrence == '2')
        history_before = gm_case.warning_history_ids.ids
        gm_case.write({
            'offense_id': revised_offense.id,
            'sanction_id': revised_occurrence.id,
            'recommended_sanction': 'GM adjusted sanction',
            'recommended_warning_type': 'second_written',
            'recommended_salary_deduction_days': 3,
            'recommended_action_type': 'second_written',
            'action_type': 'demotion',
            'decision_reason': 'GM adjusts the decision after reviewing the hearing.',
        })
        self.assertEqual(gm_case.offense_id, revised_offense)
        self.assertEqual(gm_case.sanction_id, revised_occurrence)
        self.assertEqual(gm_case.action_type, 'demotion')
        self.assertEqual(gm_case.recommended_warning_type, 'second_written')
        self.assertTrue(gm_case.message_ids.filtered(
            lambda message: 'GM updated before approval' in (message.body or '')
        ))
        gm_case.action_gm_approve()
        self.assertEqual(case.offense_id, revised_offense)
        self.assertEqual(case.action_type, 'demotion')
        self.assertEqual(case.warning_history_ids.ids, history_before)
        with self.assertRaises(AccessError):
            gm_case.write({'action_type': 'dismissal'})
        self.assertEqual(case.state, 'decided')
        self.assertEqual(case.gm_decided_by_id, self.gm_user)
        case.with_user(self.hr_user).action_close_case()
        self.assertEqual(case.state, 'closed')
        self.assertTrue(case.hearing_completed)

    def test_department_hr_gm_escalation(self):
        offense = self.env.ref('hr_process.disciplinary_offense_01')
        case = self.env['hr.disciplinary.action'].with_user(self.department_user).create(
            self._case_values(offense, offense.sanction_ids, action_type='dismissal')
        )
        case.with_user(self.department_user).action_department_submit()
        self.assertEqual(case.state, 'hr_review')
        case.with_user(self.hr_user).action_hr_submit_gm()
        self.assertEqual(case.state, 'gm_review')
        gm_case = case.with_user(self.gm_user)
        gm_case.write({'decision_reason': 'The documented matrix requires GM approval.'})
        gm_case.action_gm_approve()
        self.assertEqual(case.state, 'decided')
        self.assertEqual(case.gm_decided_by_id, self.gm_user)

    def test_offence_type_is_optional_through_submission_and_gm_approval(self):
        case = self.env['hr.disciplinary.action'].with_user(self.department_user).create({
            'employee_id': self.employee.id,
            'incident_description': 'Documented incident with no offence classification yet.',
            'action_type': 'dismissal',
        })
        self.assertFalse(case.offense_id)
        self._complete_hearing(case)
        case.with_user(self.hr_user).action_hr_submit_gm()
        gm_case = case.with_user(self.gm_user)
        gm_case.write({'decision_reason': 'Approved while offence classification is omitted.'})
        gm_case.action_gm_approve()
        self.assertEqual(case.state, 'decided')
        self.assertFalse(case.offense_id)
