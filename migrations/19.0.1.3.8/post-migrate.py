def migrate(cr, version):
    """Mark legacy HR-review cases with completed hearings to block repeat explanations."""
    cr.execute(
        """
        UPDATE hr_disciplinary_action
           SET hearing_completed = TRUE
         WHERE state = 'hr_review'
           AND hearing_date IS NOT NULL
           AND NULLIF(BTRIM(hearing_findings), '') IS NOT NULL
        """
    )
