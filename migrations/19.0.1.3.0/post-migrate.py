def migrate(cr, version):
    """Keep pre-matrix disciplinary cases on the legacy workflow."""
    cr.execute(
        """
        UPDATE hr_disciplinary_action
           SET matrix_required = FALSE
         WHERE offense_id IS NULL
        """
    )
