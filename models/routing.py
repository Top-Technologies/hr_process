from odoo.exceptions import UserError
from odoo import api, fields, models


class Company(models.Model):
    _inherit = 'res.company'

    process_gm_id = fields.Many2one(
        'res.users', string='General Manager', copy=False, ondelete='set null',
        help='Approves disciplinary escalations, promotions and demotions for this company.',
    )

    @api.constrains('process_gm_id')
    def _check_process_gm(self):
        for company in self:
            if company.process_gm_id:
                reviewers(company, gm=True, required=True)

    def write(self, vals):
        result = super().write(vals)
        if 'process_gm_id' in vals:
            self.sudo()._refresh_gm_tasks()
        return result

    def _refresh_gm_tasks(self):
        for company in self:
            cases = self.env['hr.disciplinary.action'].search([
                ('company_id', '=', company.id), ('state', '=', 'gm_review')])
            changes = self.env['hr.promotion'].search([
                ('company_id', '=', company.id), ('state', '=', 'hr_validated')])
            if not reviewers(company, gm=True):
                for records, kind in ((cases, 'disciplinary_review'), (changes, 'promotion_gm')):
                    activity_type = self.env.ref('hr_process.activity_type_' + kind)
                    records.activity_ids.filtered(lambda a: a.activity_type_id == activity_type).unlink()
                continue
            for case in cases:
                case._sync_case_tasks()
            changes._sync_approval_activities()


def reviewers(record, gm=False, required=False):
    company = record.sudo() if record._name == 'res.company' else record.company_id.sudo()
    users = (company.process_gm_id if gm else
             record.env.ref('hr.group_hr_user').sudo().all_user_ids)
    eligible = users.filtered(lambda u: u.active and not u.share and company in u.company_ids)
    if gm and required and not eligible:
        raise UserError(record.env._('Configure an active internal General Manager with access to %s under Settings > Users & Companies > Companies > General Manager.',
                          company.display_name))
    return eligible
