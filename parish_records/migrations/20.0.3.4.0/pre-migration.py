from odoo.tools import parse_version

TARGET = '20.0.3.4.0'


def migrate(cr, version):
    """Remember the old parish.place ids before the field changes to parish.parish."""
    if version and parse_version(version) >= parse_version(TARGET):
        return
    cr.execute("""
        CREATE TABLE IF NOT EXISTS parish_records_place_migration (
            model text,
            record_id integer,
            place_id integer
        )
    """)
    cr.execute("DELETE FROM parish_records_place_migration")
    cr.execute("""
        INSERT INTO parish_records_place_migration (model, record_id, place_id)
        SELECT 'baptism', id, parish FROM parish_baptism WHERE parish IS NOT NULL
        UNION ALL
        SELECT 'freestatus', id, parish FROM parish_freestatus WHERE parish IS NOT NULL
    """)
