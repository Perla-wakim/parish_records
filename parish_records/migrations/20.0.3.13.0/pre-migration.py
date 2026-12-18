from odoo.tools import parse_version

TARGET = '20.0.3.13.0'

# (table, church column that is removed, typed-text column that replaces it).
RENAMED = (
    ('parish_baptism', 'parish', 'parish_text'),
    ('parish_freestatus', 'parish', 'parish_servant'),
    ('parish_freestatus', 'church', 'church_text'),
    ('parish_marriage', 'parish', 'parish_text'),
    ('parish_death', 'parish', 'parish_text'),
)


def _column_exists(cr, table, column):
    cr.execute(
        """
        SELECT 1
          FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = %s
           AND column_name = %s
        """,
        (table, column),
    )
    return bool(cr.fetchone())


def migrate(cr, version):
    """Remember the church names chosen on existing papers before the list is removed."""
    if version and parse_version(version) >= parse_version(TARGET):
        return
    if not _column_exists(cr, 'parish_parish', 'name'):
        return
    cr.execute("DROP TABLE IF EXISTS parish_records_church_migration")
    cr.execute("""
        CREATE TABLE parish_records_church_migration (
            table_name text,
            record_id integer,
            target text,
            name text
        )
    """)
    for table, column, target in RENAMED:
        if not _column_exists(cr, table, column):
            continue
        cr.execute(
            """
            INSERT INTO parish_records_church_migration (table_name, record_id, target, name)
            SELECT %s, t.id, %s, p.name
              FROM {table} t
              JOIN parish_parish p ON p.id = t.{column}
            """.format(table=table, column=column),
            (table, target),
        )
