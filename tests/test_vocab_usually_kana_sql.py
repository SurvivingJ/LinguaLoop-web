"""migrations/vocab_usually_kana.sql: which Japanese words the word check asks a reading for."""

from pathlib import Path

from tests._temp_postgres import temp_postgres

MIGRATIONS = Path(__file__).resolve().parents[1] / 'migrations'
EXEMPT = "SELECT calibration_placement_reading_exempt('{}', {}::smallint);"


def test_the_flag_decides_and_the_rollback_restores():
    sql = {n: (MIGRATIONS / f'vocab_usually_kana{n}.sql').read_text('utf-8') for n in ('', '_rollback')}
    with temp_postgres('usually-kana-') as p:
        p.query("""DO $$ BEGIN CREATE ROLE anon; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
            DO $$ BEGIN CREATE ROLE authenticated; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
            DO $$ BEGIN CREATE ROLE service_role; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
            CREATE TABLE dim_vocabulary (id serial, lemma text, language_id smallint, UNIQUE (language_id, lemma));
            INSERT INTO dim_vocabulary (lemma, language_id) VALUES ('迚も', 3), ('学校', 3), ('する', 3), ('テレビ', 3), ('学校', 1);""")

        def exempt(lemma, lang=3):
            return p.query(EXEMPT.format(lemma, lang)).strip()

        p.query(sql[''])
        assert p.query('SELECT lemma FROM dim_vocabulary WHERE usually_kana ORDER BY id;').split() == ['迚も', 'する', 'テレビ']
        assert [exempt(w) for w in ('迚も', '学校', 'する')] == ['t', 'f', 't']
        assert (exempt('学校', 1), exempt('school', 2)) == ('f', 't')
        p.query("UPDATE dim_vocabulary SET usually_kana = true WHERE lemma = '学校' AND language_id = 3;")
        assert exempt('学校') == 't'
        p.query(sql['_rollback'])
        assert [exempt(w) for w in ('迚も', 'する')] == ['f', 't']
