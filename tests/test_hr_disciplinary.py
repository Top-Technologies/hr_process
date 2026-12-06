from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase


class TestDisciplinaryMatrixAndWorkflow(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.company
        base_user = cls.env.ref('base.group_user')
        hr_user_group = cls.env.ref('hr.group_hr_user')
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
            'group_ids': [Command.set((base_user | hr_user_group).ids)],
        })
        cls.gm_user = cls.env['res.users'].create({
            'name': 'Disciplinary GM',
            'login': 'disciplinary_gm',
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set((base_user | gm_group).ids)],
        })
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
