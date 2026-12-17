import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

ARABIC = re.compile(r'[\u0621-\u065F\u0660-\u0669\u0670-\u06D3\u060C\u061B\u061F0-9\s.,:;()/\-]+')


class ResPartner(models.Model):
    _inherit = 'res.partner'

    gender = fields.Selection([
        ('male', 'ذكر'),
        ('female', 'أنثى'),
    ], string='الجنس')
    family_name = fields.Char('الاسم العائلي')

    @api.constrains('family_name')
    def _check_family_name_arabic(self):
        for rec in self:
            if rec.family_name and (
                not rec.family_name.strip() or not ARABIC.fullmatch(rec.family_name.strip())
            ):
                raise ValidationError('الرجاء الكتابة باللغة العربية فقط في حقل: الاسم العائلي')
