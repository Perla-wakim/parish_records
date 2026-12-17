from odoo.tools import parse_version

TARGET = '20.0.3.4.0'


def migrate(cr, version):
    """Map old parish.place ids to parish.parish + city after the schema update."""
    if version and parse_version(version) >= parse_version(TARGET):
        return
    cr.execute("SELECT to_regclass('parish_records_place_migration')")
    if not cr.fetchone()[0]:
        return

    for model, table in (
        ('baptism', 'parish_baptism'),
        ('freestatus', 'parish_freestatus'),
    ):
        cr.execute(
            """
            UPDATE {table} t
               SET parish = p.parish_id,
                   city_id = p.city_id
              FROM parish_place p, parish_records_place_migration m
             WHERE m.model = %s
               AND m.record_id = t.id
               AND m.place_id = p.id
               AND p.parish_id IS NOT NULL
            """.format(table=table),
            (model,),
        )

    cr.execute("DROP TABLE parish_records_place_migration")
