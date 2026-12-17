import re

from odoo import api, fields, models

# Arabic letters, digits (both kinds), spaces and common punctuation.
ARABIC = re.compile(r'[\u0621-\u065F\u0660-\u0669\u0670-\u06D3\u060C\u061B\u061F0-9\s.,:;()/\-]+')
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


def _to_arabic_name(value):
    """Return an Arabic rendering of a Latin name; keep Arabic names unchanged."""
    if not value:
        return ''
    text = ' '.join(value.split())
    if ARABIC_CHAR.search(text):
        return text
    text = text.casefold().rstrip('e')
    for latin, arabic in TRANSLIT_PAIRS:
        text = text.replace(latin, arabic)
    return ''.join(TRANSLIT_CHARS.get(char, char) for char in text)


class ResPartner(models.Model):
    _inherit = 'res.partner'

    gender = fields.Selection([
        ('male', 'ذكر'),
        ('female', 'أنثى'),
    ], string='الجنس')
    family_name = fields.Char('الاسم العائلي')

    def _parish_certificate_label(self):
        """First + last name only, in Arabic, without any company suffix."""
        name = (self.name or '').strip()
        family = (self.family_name or '').strip()
        parts = [name] if name else []
        if family and family.casefold() not in name.casefold():
            parts.append(family)
        return _to_arabic_name(' '.join(parts))

    @api.model
    def name_get(self):
        if not self.env.context.get('parish_certificate_name'):
            return super().name_get()
        default = dict(super().name_get())
        result = []
        for partner in self:
            label = partner._parish_certificate_label()
            result.append((partner.id, label or default.get(partner.id, '')))
        return result
