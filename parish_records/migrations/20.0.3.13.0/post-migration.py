from odoo.tools import parse_version

TARGET = '20.0.3.13.0'

# (table, typed-text column) that receives the remembered church names.
RENAMED = (
    ('parish_baptism', 'parish_text'),
    ('parish_freestatus', 'parish_servant'),
    ('parish_freestatus', 'church_text'),
    ('parish_marriage', 'parish_text'),
    ('parish_death', 'parish_text'),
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
    """Copy the remembered church names into the typed-text columns.

    The old church list and its link columns are removed by Odoo itself at the
    end of the upgrade; they are only read here.
    """
    if version and parse_version(version) >= parse_version(TARGET):
        return
    cr.execute("SELECT to_regclass('parish_records_church_migration')")
    if not cr.fetchone()[0]:
        return
    for table, target in RENAMED:
        if not _column_exists(cr, table, target):
            continue
        cr.execute(
            """
            UPDATE {table} t
               SET {target} = m.name
              FROM parish_records_church_migration m
             WHERE m.table_name = %s
               AND m.target = %s
               AND m.record_id = t.id
               AND t.{target} IS NULL
            """.format(table=table, target=target),
            (table, target),
        )
    cr.execute("DROP TABLE parish_records_church_migration")
