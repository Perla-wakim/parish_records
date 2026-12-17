from odoo.tools import parse_version

TARGET = '20.0.3.5.0'

# Location field -> matching city field on the same certificate row.
CITY_FIELD = {
    'birth_place': 'birth_city_id',
    'baptism_place': 'baptism_city_id',
    'town': 'town_city_id',
    'issue_place': 'issue_city_id',
    'church': 'church_city_id',
    'daughter_town': 'daughter_town_city_id',
    'man_town': 'man_town_city_id',
    'groom_birth_place': 'groom_birth_city_id',
    'bride_birth_place': 'bride_birth_city_id',
    'place': 'place_city_id',
    'death_place': 'death_city_id',
    'funeral_place': 'funeral_city_id',
    'burial_place': 'burial_city_id',
}


def migrate(cr, version):
    """Convert old parish.place ids to parish.parish ids and fill the city."""
    if version and parse_version(version) >= parse_version(TARGET):
        return
    cr.execute("SELECT to_regclass('parish_records_location_migration')")
    if not cr.fetchone()[0]:
        return

    cr.execute("""
        SELECT DISTINCT table_name, field_name
          FROM parish_records_location_migration
    """)
    for table, field in cr.fetchall():
        city_field = CITY_FIELD.get(field)
        if not city_field:
            continue
        cr.execute(
            """
            UPDATE {table} t
               SET {field} = p.parish_id,
                   {city_field} = p.city_id
              FROM parish_place p, parish_records_location_migration m
             WHERE m.table_name = %s
               AND m.field_name = %s
               AND m.record_id = t.id
               AND m.place_id = p.id
               AND p.parish_id IS NOT NULL
            """.format(table=table, field=field, city_field=city_field),
            (table, field),
        )

    cr.execute("DROP TABLE parish_records_location_migration")
