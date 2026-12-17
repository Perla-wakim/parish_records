from odoo.tools import parse_version

TARGET = '20.0.3.5.0'

# Fields that still stored a parish.place id before this update. The main
# "parish" field was already migrated to parish.parish in 20.0.3.4.0.
OLD_PLACE_FIELDS = {
    'parish_baptism': (
        'birth_place', 'baptism_place', 'town', 'issue_place',
    ),
    'parish_freestatus': (
        'church', 'town', 'birth_place', 'issue_place',
        'daughter_town', 'man_town',
    ),
    'parish_marriage': (
        'groom_birth_place', 'bride_birth_place', 'place',
    ),
    'parish_death': (
        'birth_place', 'death_place', 'funeral_place', 'burial_place',
    ),
}


def migrate(cr, version):
    """Save old parish.place ids before these fields become parish.parish."""
    if version and parse_version(version) >= parse_version(TARGET):
        return
    cr.execute("DROP TABLE IF EXISTS parish_records_location_migration")
    cr.execute("""
        CREATE TABLE parish_records_location_migration (
            table_name text,
            field_name text,
            record_id integer,
            place_id integer
        )
    """)
    for table, fields in OLD_PLACE_FIELDS.items():
        for field in fields:
            cr.execute(
                """
                INSERT INTO parish_records_location_migration
                    (table_name, field_name, record_id, place_id)
                SELECT %s, %s, id, {field}
                  FROM {table}
                 WHERE {field} IS NOT NULL
                """.format(table=table, field=field),
                (table, field),
            )
