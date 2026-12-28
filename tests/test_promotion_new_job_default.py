from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPromotionNewJobDefault(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.company
        cls.job_one = cls.env["hr.job"].create({
            "name": "Current Position One",
            "company_id": company.id,
            **({"alias_name": "current-position-one-test"} if "alias_name" in cls.env["hr.job"]._fields else {}),
        })
        cls.job_two = cls.env["hr.job"].create({
            "name": "Current Position Two",
            "company_id": company.id,
            **({"alias_name": "current-position-two-test"} if "alias_name" in cls.env["hr.job"]._fields else {}),
        })
        cls.employee_one = cls.env["hr.employee"].create({
            "name": "Promotion Job Default Employee One",
            "company_id": company.id,
            "job_id": cls.job_one.id,
        })
        cls.employee_two = cls.env["hr.employee"].create({
            "name": "Promotion Job Default Employee Two",
            "company_id": company.id,
            "job_id": cls.job_two.id,
        })

    def _values(self, employee, **extra):
        return {
            "employee_id": employee.id,
            "company_id": self.env.company.id,
            "new_wage": 10000.0,
            "justification": "Proposed position default test.",
            **extra,
        }

    def test_create_defaults_to_current_job_and_keeps_explicit_proposal(self):
        Promotion = self.env["hr.promotion"]
        defaulted = Promotion.create(self._values(self.employee_one))
        self.assertEqual(defaulted.new_job_id, self.job_one)
        self.assertEqual(Promotion.browse(defaulted.id).new_job_id, self.job_one)

        manually_selected = Promotion.create(self._values(
            self.employee_one,
            new_job_id=self.job_two.id,
        ))
        self.assertEqual(manually_selected.new_job_id, self.job_two)
        self.assertEqual(Promotion.browse(manually_selected.id).new_job_id, self.job_two)

    def test_employee_onchange_and_write_refresh_default(self):
        form = self.env["hr.promotion"].new(self._values(
            self.employee_one,
            new_job_id=self.job_two.id,
        ))
        form._onchange_employee_id()
        self.assertEqual(form.new_job_id, self.job_one)
        form.employee_id = self.employee_two
        form._onchange_employee_id()
        self.assertEqual(form.new_job_id, self.job_two)

        promotion = self.env["hr.promotion"].create(self._values(
            self.employee_one,
            new_job_id=self.job_two.id,
        ))
        promotion.write({"employee_id": self.employee_two.id})
        self.assertEqual(promotion.new_job_id, self.job_two)
        promotion.write({"new_job_id": self.job_one.id})
        self.assertEqual(self.env["hr.promotion"].browse(promotion.id).new_job_id, self.job_one)
