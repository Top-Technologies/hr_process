from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # Legacy group rules were loaded with noupdate on existing installations.
    for key in ('rule_disciplinary_gm_read', 'rule_disciplinary_gm_write', 'rule_process_career_role'):
        rule = env.ref('hr_process.' + key, raise_if_not_found=False)
        if rule:
            rule.active = False
    # Company assignment and pending activities are migrated in 19.0.1.3.15.
