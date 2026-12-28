from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase


class TestPromotionPayrollAutofill(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        employee_model = cls.env['ir.model']._get('hr.employee')
        cls.env['ir.model.fields'].create([
            {
                'name': 'x_test_position_allowance',
                'field_description': 'Position Allowance',
                'model_id': employee_model.id,
                'ttype': 'float',
                'state': 'manual',
            },
            {
                'name': 'x_test_cost_sharing_percentage',
                'field_description': 'Cost Sharing',
                'model_id': employee_model.id,
                'ttype': 'float',
                'state': 'manual',
            },
        ])
        cls.job = cls.env['hr.job'].create({
            'name': 'Promotion Payroll Test Job',
            'company_id': cls.env.company.id,
        })
        cls.department = cls.env['hr.department'].create({
            'name': 'Promotion Payroll Test Department',
            'company_id': cls.env.company.id,
        })
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Promotion Payroll Test Employee',
            'company_id': cls.env.company.id,
            'job_id': cls.job.id,
            'department_id': cls.department.id,
            'x_test_position_allowance': 1250.0,
            'x_test_cost_sharing_percentage': 7.5,
        })

    def _promotion(self):
        return self.env['hr.promotion'].create({
            'employee_id': self.employee.id,
            'company_id': self.env.company.id,
            'new_job_id': self.job.id,
            'new_wage': 10000.0,
            'justification': 'Payroll autofill regression test',
        })

    def test_studio_autofill_on_submission(self):
        promotion = self._promotion()
        self.assertEqual(promotion.current_department_id, self.employee.department_id)
        self.assertEqual(promotion.current_job_id, self.employee.job_id)
        self.assertEqual(promotion.current_job_title, self.employee.job_title or self.employee.job_id.name)
        self.assertEqual(promotion.current_position_allowance, 1250.0)
        self.assertEqual(promotion.new_position_allowance, 1250.0)
        self.assertEqual(promotion.current_cost_sharing_percentage, 7.5)
        self.assertEqual(promotion.new_cost_sharing_percentage, 7.5)
        self.employee.write({
            'x_test_position_allowance': 1500.0,
            'x_test_cost_sharing_percentage': 10.0,
        })
        promotion.action_submit()
        self.assertEqual(promotion.current_position_allowance, 1500.0)
        self.assertEqual(promotion.new_position_allowance, 1500.0)
        self.assertEqual(promotion.current_cost_sharing_percentage, 10.0)
        self.assertEqual(promotion.new_cost_sharing_percentage, 10.0)

    def test_proposed_values_write_back_to_employee_payroll(self):
        promotion = self._promotion()
        promotion.write({
            'new_wage': 12000.0,
            'new_position_allowance': 1750.0,
            'new_cost_sharing_percentage': 12.5,
        })
        gm = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Payroll test GM', 'login': 'promotion_payroll_test_gm',
            'company_id': self.env.company.id, 'company_ids': [Command.set(self.env.company.ids)],
            'group_ids': [Command.set(self.env.ref('base.group_user').ids)],
        })
        self.env.company.process_gm_id = gm
        promotion.action_submit()
        promotion.action_hr_validate()
        promotion.with_user(gm).action_gm_approve()
        promotion.action_apply_career_change()
        self.assertEqual(self.employee.wage, 12000.0)
        self.assertEqual(self.employee.x_test_position_allowance, 1750.0)
        self.assertEqual(self.employee.x_test_cost_sharing_percentage, 12.5)

    def test_intended_allowance_deduction_and_cost_sharing_fields_exist(self):
        expected = {
            'current_responsibility_allowance', 'new_responsibility_allowance',
            'current_social_contribution', 'new_social_contribution',
            'current_other_deduction', 'new_other_deduction',
            'current_cost_sharing_percentage', 'new_cost_sharing_percentage',
        }
        self.assertTrue(expected.issubset(self.env['hr.promotion']._fields))
        self.assertNotIn('current_meal_allowance', self.env['hr.promotion']._fields)
        self.assertNotIn('current_advance_deduction', self.env['hr.promotion']._fields)


    def test_only_managers_or_admins_apply_gm_approved_proposals_once(self):
        company = self.env.company
        User = self.env['res.users'].with_context(no_reset_password=True)

        def account(role, group):
            return User.create({
                'name': role, 'login': role,
                'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                'group_ids': [Command.set(self.env.ref(group).ids)],
            })

        officer = account('qa_apply_officer', 'hr.group_hr_user')
        manager = account('qa_apply_manager', 'hr.group_hr_manager')
        admin = account('qa_apply_admin', 'base.group_system')
        self.assertFalse(admin.has_group('hr.group_hr_manager'))
        gm = account('qa_apply_gm', 'base.group_user')
        company.process_gm_id = gm
        for kind, user, wage in [('promotion', manager, 12000), ('demotion', admin, 8000)]:
            with self.subTest(kind=kind):
                promotion = self._promotion()
                promotion.write({'process_type': kind, 'new_wage': wage, 'new_position_allowance': 1600})
                with self.assertRaises(AccessError):
                    promotion.with_user(manager).action_apply_career_change()
                promotion.action_submit()
                promotion.action_hr_validate()
                promotion.with_user(gm).action_gm_approve()
                with self.assertRaises(AccessError):
                    promotion.with_user(officer).action_apply_career_change()
                for actor in (officer, manager, admin):
                    with self.assertRaises(AccessError):
                        promotion.with_user(actor).write({'state': 'applied'})
                promotion.with_user(user).action_apply_career_change()
                self.assertEqual(promotion.state, 'applied')
                self.assertEqual(promotion.applied_by_id, user)
                self.assertTrue(promotion.applied_at)
                self.assertEqual(self.employee.wage, wage)
                self.assertEqual(self.employee.x_test_position_allowance, 1600)
                with self.assertRaises(AccessError):
                    promotion.with_user(user).action_apply_career_change()
