def migrate(cr, version):
    """Keep cases created before the offence matrix on the legacy workflow."""
    cr.execute(
        """
        UPDATE hr_disciplinary_action
           SET matrix_required = FALSE
         WHERE offense_id IS NULL
        """
    )
