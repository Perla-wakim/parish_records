import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .records import _norm_arabic_person_name

# Arabic letters check: used to leave Arabic names unchanged.
ARABIC_CHAR = re.compile(r'[\u0600-\u06FF]')

# Approximation only: used when a contact name is written in Latin letters.
# It is applied solely inside parish certificate fields and PDFs.
TRANSLIT_PAIRS = (
    ('ou', 'و'), ('oo', 'و'), ('oh', 'و'), ('th', 'ث'), ('sh', 'ش'),
    ('ch', 'ش'), ('gh', 'غ'), ('kh', 'خ'), ('ee', 'ي'), ('aa', 'ا'),
)
TRANSLIT_CHARS = {
    'a': 'ا', 'b': 'ب', 'c': 'ك', 'd': 'د', 'e': 'ه', 'f': 'ف',
    'g': 'ج', 'h': 'ه', 'i': 'ي', 'j': 'ج', 'k': 'ك', 'l': 'ل',
    'm': 'م', 'n': 'ن', 'o': 'و', 'p': 'ب', 'q': 'ق', 'r': 'ر',
    's': 'س', 't': 'ت', 'u': 'و', 'v': 'ف', 'w': 'و', 'x': 'كس',
    'y': 'ي', 'z': 'ز',
}
# Characters that are safe to drop during transliteration (apostrophes, quotes,
# punctuation marks that the Arabic-only validator would reject).
_DROP_CHARS = str.maketrans('', '', "'\"`’‘’“”.,;:!?()[]{}")


def _to_arabic_name(value):
    """Return an Arabic rendering of a Latin name; keep Arabic names unchanged."""
    if not value:
        return ''
    text = ' '.join(value.split())
    if ARABIC_CHAR.search(text):
        return text
    text = text.casefold().rstrip('e').translate(_DROP_CHARS)
    for latin, arabic in TRANSLIT_PAIRS:
        text = text.replace(latin, arabic)
    result = []
    for char in text:
        mapped = TRANSLIT_CHARS.get(char)
        if mapped is not None:
            result.append(mapped)
        elif char == ' ' or char == '-':
            result.append(char)
        elif ARABIC_CHAR.match(char):
            result.append(char)
        # other non-Arabic chars are dropped so the suggestion passes validation
    return ' '.join(''.join(result).split())


class ResPartner(models.Model):
    _inherit = 'res.partner'

    gender = fields.Selection([
        ('male', 'ذكر'),
        ('female', 'أنثى'),
    ], string='الجنس')
    family_name = fields.Char('الاسم العائلي')
    arabic_name = fields.Char('الاسم بالعربية')
    is_deceased = fields.Boolean('متوفى (مرحوم)')
    register_city_id = fields.Many2one('parish.city', string='سجل')
    register_no = fields.Char('رقم')
    sect = fields.Char('الطائفة')
    father_id = fields.Many2one(
        'res.partner', string='الأب', domain=[('is_company', '=', False)],
    )
    mother_id = fields.Many2one(
        'res.partner', string='الأم', domain=[('is_company', '=', False)],
    )
    birth_city_id = fields.Many2one('parish.city', string='مدينة الولادة')
    birth_date = fields.Date(string='تاريخ الولادة')

    @api.constrains('father_id', 'mother_id', 'name', 'family_name', 'arabic_name')
    def _check_not_own_parent(self):
        """A contact cannot be their own father or mother.

        Compared by ID; a different contact with the same normalized Arabic
        full name is rejected too.
        """
        for partner in self:
            own_name = None
            for field, ar_text, en_text in (
                ('father_id', 'أباً', 'father'), ('mother_id', 'أمّاً', 'mother'),
            ):
                parent = partner[field]
                if not parent:
                    continue
                if own_name is None:
                    own_name = _norm_arabic_person_name(partner._parish_base_arabic_name())
                parent_name = _norm_arabic_person_name(parent._parish_base_arabic_name())
                if parent.id == partner.id or (own_name and own_name == parent_name):
                    raise ValidationError(
                        'لا يمكن أن يكون الشخص %s لنفسه.\n'
                        'A person cannot be their own %s.' % (ar_text, en_text)
                    )

    def _parish_base_name(self):
        """First + last name only, as typed, without any company or prefix."""
        self.ensure_one()
        name = (self.name or '').strip()
        family = (self.family_name or '').strip()
        parts = [name] if name else []
        if family and family.casefold() not in name.casefold():
            parts.append(family)
        return ' '.join(parts)

    def _parish_certificate_name(self):
        """Name shown on certificates: 'مرحوم' prefix for deceased contacts."""
        self.ensure_one()
        base = self._parish_base_name()
        if self.is_deceased and base and not base.startswith('مرحوم'):
            return 'مرحوم ' + base
        return base

    def _parish_plain_name(self):
        return self._parish_certificate_name()

    def _parish_base_arabic_name(self):
        """Arabic rendering without the deceased prefix (used for comparisons)."""
        self.ensure_one()
        return (self.arabic_name or '').strip() or _to_arabic_name(self._parish_base_name())

    def _parish_arabic_name(self):
        """Arabic name shown on certificates, with 'مرحوم' when deceased."""
        self.ensure_one()
        value = self._parish_base_arabic_name()
        if self.is_deceased and value and not value.startswith('مرحوم'):
            return 'مرحوم ' + value
        return value

    @api.depends('name', 'family_name', 'is_deceased')
    @api.depends_context('parish_certificate_name')
    def _compute_display_name(self):
        super()._compute_display_name()
        if self.env.context.get('parish_certificate_name'):
            for partner in self:
                partner.display_name = partner._parish_certificate_name() or partner.display_name


class ResPartnerParishRecords(models.Model):
    _inherit = 'res.partner'

    parish_baptism_count = fields.Integer(compute='_compute_parish_counts', groups='parish_records.group_user')
    parish_freestatus_count = fields.Integer(compute='_compute_parish_counts', groups='parish_records.group_user')
    parish_marriage_count = fields.Integer(compute='_compute_parish_counts', groups='parish_records.group_user')
    parish_death_count = fields.Integer(compute='_compute_parish_counts', groups='parish_records.group_user')

    def _parish_record_domain(self, model):
        self.ensure_one()
        if model == 'parish.marriage':
            return ['|', ('name', '=', self.id), ('bride', '=', self.id)]
        return [('name', '=', self.id)]

    def _compute_parish_counts(self):
        for partner in self:
            partner.parish_baptism_count = self.env['parish.baptism'].search_count(
                partner._parish_record_domain('parish.baptism')) if partner.id else 0
            partner.parish_freestatus_count = self.env['parish.freestatus'].search_count(
                partner._parish_record_domain('parish.freestatus')) if partner.id else 0
            partner.parish_marriage_count = self.env['parish.marriage'].search_count(
                partner._parish_record_domain('parish.marriage')) if partner.id else 0
            partner.parish_death_count = self.env['parish.death'].search_count(
                partner._parish_record_domain('parish.death')) if partner.id else 0

    def action_parish_baptism(self):
        return self._parish_open('parish.baptism', 'baptism')

    def action_parish_freestatus(self):
        return self._parish_open('parish.freestatus', 'freestatus')

    def action_parish_marriage(self):
        return self._parish_open('parish.marriage', 'marriage')

    def action_parish_death(self):
        return self._parish_open('parish.death', 'death')

    def _parish_open(self, model, kind):
        action = self.env['ir.actions.act_window']._for_xml_id('parish_records.%s_action' % kind)
        action['domain'] = self._parish_record_domain(model)
        return action
