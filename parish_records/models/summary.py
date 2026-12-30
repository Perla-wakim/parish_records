from odoo import api, fields, models
from odoo.tools import SQL


class ParishSummary(models.Model):
    """One line per baptism, marriage and death, for counting by year.

    A certificate printed again for the same person and date is counted once.
    """
    _name = 'parish.summary'
    _description = 'Yearly parish summary'
    _auto = False
    _order = 'year desc'
    _depends = {
        'parish.baptism': ['name', 'baptism_date'],
        'parish.marriage': ['name', 'date'],
        'parish.death': ['name', 'death_date'],
    }

    year = fields.Char('السنة', readonly=True)
    kind = fields.Selection([
        ('baptism', 'معمودية'),
        ('marriage', 'إكليل'),
        ('death', 'وفاة'),
    ], string='النوع', readonly=True)

    @property
    def _table_sql(self) -> SQL:
        return SQL("""(
            SELECT row_number() OVER () AS id, to_char(day, 'YYYY') AS year, kind
              FROM (
                    SELECT name, baptism_date AS day, 'baptism' AS kind FROM parish_baptism
                    UNION
                    SELECT name, date, 'marriage' FROM parish_marriage
                    UNION
                    SELECT name, death_date, 'death' FROM parish_death
                   ) AS events
             WHERE day IS NOT NULL
        )""")
