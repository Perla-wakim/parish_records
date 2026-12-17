import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Arabic letters, digits (both kinds), spaces and common punctuation
ARABIC = re.compile(r'[\u0621-\u065F\u0660-\u0669\u0670-\u06D3\u060C\u061B\u061F0-9\s.,:;()/\-]+')


class ParishArabicMixin(models.AbstractModel):
    _name = 'parish.arabic.mixin'
    _description = 'Arabic-only text'
    signature = fields.Image('التوقيع', max_width=200, max_height=200, required=True)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._check_arabic()
        return records

    def write(self, vals):
        result = super().write(vals)
        self._check_arabic()
        return result

    def _check_arabic(self):
        for rec in self:
            for name, field in rec._fields.items():
                if name in models.MAGIC_COLUMNS or name == 'display_name' or field.type not in ('char', 'text'):
                    continue
                value = rec[name]
                if not value:
                    continue
                if not value.strip() or not ARABIC.fullmatch(value):
                    raise ValidationError('الرجاء الكتابة باللغة العربية فقط في حقل: %s' % field.string)


class ParishBaptism(models.Model):
    _name = 'parish.baptism'
    _inherit = 'parish.arabic.mixin'
    _description = 'شهادة ولادة وعماد'

    parish = fields.Char('الرعية', required=True)
    issue_no = fields.Char('رقم الصادر', required=True)
    register = fields.Char('سجل', required=True)
    register_no = fields.Char('رقم', required=True)
    name = fields.Char('بالمناداة', required=True)
    baptism_name = fields.Char('بالعماد', required=True)
    father = fields.Char('الأب وشهرته', required=True)
    mother = fields.Char('الأم وشهرتها', required=True)
    godfather = fields.Char('العرّاب', required=True)
    godmother = fields.Char('العرّابة', required=True)
    birth_place = fields.Char('مكان الولادة', required=True)
    birth_date = fields.Date('تاريخ الولادة', required=True)
    baptism_place = fields.Char('مكان العماد والتثبيت', required=True)
    baptism_date = fields.Date('تاريخ العماد والتثبيت', required=True)
    priest = fields.Char('الكاهن المعمِّد', required=True)
    town = fields.Char('بلدة السجل', required=True)
    issue_place = fields.Char('حررت في', required=True)
    issue_date = fields.Date('تاريخ التحرير', required=True)


class ParishFreeStatus(models.Model):
    _name = 'parish.freestatus'
    _inherit = 'parish.arabic.mixin'
    _description = 'مطلق حال'

    parish = fields.Char('الرعية', required=True)
    issue_no = fields.Char('رقم الصادر', required=True)
    name = fields.Char('الاسم', required=True)
    father = fields.Char('ابن / ابنة', required=True)
    mother = fields.Char('والدته', required=True)
    church = fields.Char('من أبناء كنيسة', required=True)
    town = fields.Char('بلدة', required=True)
    birth_place = fields.Char('المولود في', required=True)
    birth_date = fields.Date('تاريخ الولادة', required=True)
    baptism_date = fields.Date('تاريخ العماد والتثبيت', required=True)
    priest = fields.Char('الكاهن المعمِّد', required=True)
    godfather = fields.Char('العرّاب', required=True)
    godmother = fields.Char('العرّابة', required=True)
    impediment = fields.Char('مانع من', required=True, default='لا يوجد')
    issue_place = fields.Char('حررت في', required=True)
    issue_date = fields.Date('تاريخ التحرير', required=True)
    needs_permit = fields.Boolean('إذن زواج لفتاة ذاهبة إلى كنيسة أخرى')
    daughter = fields.Char('نأذن بزواج ابنتنا')
    daughter_town = fields.Char('من بلدة (الفتاة)')
    young_man = fields.Char('على الشاب')
    man_town = fields.Char('من بلدة (الشاب)')

    @api.constrains('needs_permit', 'daughter', 'daughter_town', 'young_man', 'man_town')
    def _check_permit(self):
        for rec in self:
            if rec.needs_permit and not all((rec[n] or '').strip() for n in ['daughter', 'daughter_town', 'young_man', 'man_town']):
                raise ValidationError('يجب تعبئة جميع حقول إذن الزواج.')


class ParishMarriage(models.Model):
    _name = 'parish.marriage'
    _inherit = 'parish.arabic.mixin'
    _description = 'بيان إكليل'

    name = fields.Char('اسم الزوج وشهرته', required=True)
    groom_father = fields.Char('اسم والده', required=True)
    groom_mother = fields.Char('اسم والدته', required=True)
    groom_birth_place = fields.Char('مكان ولادته', required=True)
    groom_birth_date = fields.Date('تاريخ ولادته', required=True)
    best_man = fields.Char('اسم الإشبين', required=True)
    bride = fields.Char('اسم الزوجة وشهرتها', required=True)
    bride_father = fields.Char('اسم والدها', required=True)
    bride_mother = fields.Char('اسم والدتها', required=True)
    bride_birth_place = fields.Char('مكان ولادتها', required=True)
    bride_birth_date = fields.Date('تاريخ ولادتها', required=True)
    bride_sect = fields.Char('طائفتها', required=True)
    bridesmaid = fields.Char('اسم الإشبينة', required=True)
    place = fields.Char('مكان الإكليل', required=True)
    date = fields.Date('تاريخ الإكليل', required=True)
    priest = fields.Char('الكاهن المكلِّل', required=True)
    permit_no = fields.Char('رقم الإذن', required=True)
    permit_date = fields.Date('تاريخ الإذن', required=True)
    notes = fields.Text('ملاحظات', required=True, default='لا يوجد')


class ParishDeath(models.Model):
    _name = 'parish.death'
    _inherit = 'parish.arabic.mixin'
    _description = 'بيان وفاة'

    name = fields.Char('اسم المتوفى وشهرته', required=True)
    father = fields.Char('اسم والده', required=True)
    mother = fields.Char('اسم أمه', required=True)
    birth_place = fields.Char('مكان ميلاده', required=True)
    birth_date = fields.Date('تاريخ ميلاده', required=True)
    death_place = fields.Char('مكان وفاته', required=True)
    death_date = fields.Date('تاريخ وفاته', required=True)
    cause = fields.Char('سبب الوفاة', required=True)
    sacraments = fields.Char('قبوله الأسرار', required=True)
    funeral_place = fields.Char('مكان الجناز', required=True)
    funeral_date = fields.Date('تاريخ الجناز', required=True)
    burial_place = fields.Char('مكان الدفن', required=True)
    priest = fields.Char('الكاهن المجنِّز', required=True)
    notes = fields.Text('ملاحظات', required=True, default='لا يوجد')
