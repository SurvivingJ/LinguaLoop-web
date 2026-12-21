"""A stand-in for ``dt_save_graded_submission`` for tests whose fake database has tables but no
SQL functions.

The real function (migrations/dt_transactional_save.sql) is one transaction: the reproduction,
the error rows and the grade, or nothing; ``False`` when a grade already exists. This double does
the same through the fake's table API (update, insert, delete), so the older route tests keep
checking what reaches ``dt_submission``, ``dt_error_instance`` and ``dt_grade``. The function
itself is tested on a real Postgres in ``test_dt_transactional_save_sql.py`` and its client in
``test_dt_atomic_save.py``; a test that wants the real client overrides the autouse fixture
``_dt_save_over_tables`` (conftest) with a no-op.
"""


def _is_unique_violation(error):
    return getattr(error, 'code', None) == '23505' or 'duplicate key' in str(error).lower()


def save_graded_submission_over_tables(db, *, submission_id, reproduction, idempotency_key,
                                       error_rows, scores, overall_band, diff, grader_trace):
    db.table('dt_submission').update({
        'reproduction': reproduction,
        'idempotency_key': idempotency_key,
    }).eq('id', submission_id).execute()

    inserted = None
    if error_rows:
        inserted = db.table('dt_error_instance').insert(
            [{**row, 'submission_id': submission_id} for row in error_rows]).execute()
    try:
        db.table('dt_grade').insert({
            'submission_id': submission_id,
            'scores': scores,
            'overall_band': overall_band,
            'diff': diff,
            'grader_trace': grader_trace,
        }).execute()
    except Exception as exc:
        data = getattr(inserted, 'data', None)
        ids = [r['id'] for r in data if isinstance(r, dict) and r.get('id') is not None] \
            if isinstance(data, list) else []
        if ids:  # the transaction's rollback
            db.table('dt_error_instance').delete().in_('id', ids).execute()
        if _is_unique_violation(exc):
            return False  # another request's grade is stored
        raise
    return True
