from odoo.exceptions import AccessError
from odoo import Command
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

    def test_studio_autofill_and_reload_button(self):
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
        promotion.action_load_payroll_values()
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

    def test_only_system_administrators_can_apply_career_changes(self):
        promotion = self._promotion()
        regular_user = self.env['res.users'].create({
            'name': 'Promotion Apply User',
            'login': 'promotion_apply_user',
            'company_id': self.env.company.id,
            'company_ids': [Command.set(self.env.company.ids)],
            'group_ids': [Command.set(self.env.ref('base.group_user').ids)],
        })
        with self.assertRaises(AccessError):
            promotion.with_user(regular_user).action_apply_career_change()
