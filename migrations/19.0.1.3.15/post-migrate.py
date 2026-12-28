from odoo import api, SUPERUSER_ID
from odoo.tools import SQL
from odoo.tools.sql import column_exists


def migrate(cr, version):
    # The existing stored process_gm_id is authoritative. Only fill empty
    # assignments on older installations, including uninstalled legacy addons.
    for field in ('acme_gm_user_id', 'eval_gm_user_id'):
        if column_exists(cr, 'res_company', field):
            cr.execute(SQL('''
                UPDATE res_company c SET process_gm_id = u.id
                FROM res_users u
                WHERE c.process_gm_id IS NULL AND c.%s = u.id
            ''', SQL.identifier(field)))
    env = api.Environment(cr, SUPERUSER_ID, {})
    companies = env['res.company'].search([])
    companies.invalidate_recordset(['process_gm_id'])
    companies._refresh_gm_tasks()
