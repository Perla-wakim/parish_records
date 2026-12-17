import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Arabic letters, digits (both kinds), spaces and common punctuation
ARABIC = re.compile(r'[\u0621-\u065F\u0660-\u0669\u0670-\u06D3\u060C\u061B\u061F0-9\s.,:;()/\-]+')


def _person(string):
    """A person is always chosen from an existing contact (validation)."""
    return fields.Many2one(
        'res.partner', string,
        domain="[('is_company', '=', False)]",
    )


def _place(string):
    """A place is always chosen from the editable Places list."""
    return fields.Many2one('parish.place', string)


def _date(string, required=True):
    return fields.Date(string, required=required)


def _check_date_order(record, pairs):
    """pairs: list of (earlier_field, later_field)."""
    for earlier, later in pairs:
        first, second = record[earlier], record[later]
        if first and second and first > second:
            raise ValidationError(
                'يجب أن يكون %s قبل أو مساوياً لـ %s'
                % (record._fields[earlier].string, record._fields[later].string)
            )


def _check_not_future(record):
    today = fields.Date.today()
    for name, field in record._fields.items():
        if field.type == 'date' and record[name] and record[name] > today:
            raise ValidationError('لا يمكن إدخال تاريخ في المستقبل في حقل: %s' % field.string)


class ParishArabicMixin(models.AbstractModel):
    _name = 'parish.arabic.mixin'
    _description = 'Arabic-only text'
    # Generated document numbers are Latin by design (e.g. BAP-2026-001).
    _arabic_skip_fields = ('issue_no',)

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
                if name in models.MAGIC_COLUMNS or name == 'display_name':
                    continue
                if field.type not in ('char', 'text') or name in rec._arabic_skip_fields:
                    continue
                value = rec[name]
                if not value:
                    continue
                if not value.strip() or not ARABIC.fullmatch(value):
                    raise ValidationError('الرجاء الكتابة باللغة العربية فقط في حقل: %s' % field.string)


class ParishSignatureMixin(models.AbstractModel):
    _name = 'parish.signature.mixin'
    _description = 'Signature storage (no digital drawing)'
    # Kept for compatibility / attachments. It is not drawn or required any more;
    # the certificate form and printout show an empty line for a handwritten signature.
    signature = fields.Image('التوقيع', max_width=200, max_height=200)


class ParishPlace(models.Model):
    _name = 'parish.place'
    _inherit = 'parish.arabic.mixin'
    _description = 'مكان'
    _order = 'name'

    name = fields.Char('الاسم', required=True)
    kind = fields.Selection([
        ('town', 'بلدة'),
        ('parish', 'رعية'),
        ('church', 'كنيسة'),
        ('other', 'أخرى'),
    ], 'النوع', default='town')


class ParishBaptism(models.Model):
    _name = 'parish.baptism'
    _inherit = ['parish.arabic.mixin', 'parish.signature.mixin']
    _description = 'شهادة ولادة وعماد'

    issue_no = fields.Char(
        'رقم الصادر', required=True, readonly=True, copy=False,
        default=lambda self: self.env['ir.sequence'].sudo().next_by_code('parish.baptism'),
    )
    parish = _place('الرعية')
    register = fields.Char('سجل', required=True)
    register_no = fields.Char('رقم', required=True)
    name = _person('بالمناداة')
    baptism_name = fields.Char('بالعماد', required=True)
    father = _person('الأب وشهرته')
    mother = _person('الأم وشهرتها')
    godfather = _person('العرّاب')
    godmother = _person('العرّابة')
    birth_place = _place('مكان الولادة')
    birth_date = _date('تاريخ الولادة')
    baptism_place = _place('مكان العماد والتثبيت')
    baptism_date = _date('تاريخ العماد والتثبيت')
    priest = _person('الكاهن المعمِّد')
    town = _place('بلدة السجل')
    issue_place = _place('حررت في')
    issue_date = _date('تاريخ التحرير')

    @api.constrains('birth_date', 'baptism_date', 'issue_date')
    def _check_dates(self):
        for rec in self:
            _check_date_order(rec, [
                ('birth_date', 'baptism_date'),
                ('baptism_date', 'issue_date'),
            ])
            _check_not_future(rec)


class ParishFreeStatus(models.Model):
    _name = 'parish.freestatus'
    _inherit = ['parish.arabic.mixin', 'parish.signature.mixin']
    _description = 'مطلق حال'

    issue_no = fields.Char(
        'رقم الصادر', required=True, readonly=True, copy=False,
        default=lambda self: self.env['ir.sequence'].sudo().next_by_code('parish.freestatus'),
    )
    parish = _place('الرعية')
    name = _person('الاسم')
    father = _person('ابن / ابنة')
    mother = _person('والدته')
    church = _place('من أبناء كنيسة')
    town = _place('بلدة')
    birth_place = _place('المولود في')
    birth_date = _date('تاريخ الولادة')
    baptism_date = _date('تاريخ العماد والتثبيت')
    priest = _person('الكاهن المعمِّد')
    godfather = _person('العرّاب')
    godmother = _person('العرّابة')
    impediment = fields.Char('مانع من', required=True, default='لا يوجد')
    issue_place = _place('حررت في')
    issue_date = _date('تاريخ التحرير')
    needs_permit = fields.Boolean('إذن زواج لفتاة ذاهبة إلى كنيسة أخرى')
    daughter = _person('نأذن بزواج ابنتنا')
    daughter_town = _place('من بلدة (الفتاة)')
    young_man = _person('على الشاب')
    man_town = _place('من بلدة (الشاب)')

    @api.constrains('needs_permit', 'daughter', 'daughter_town', 'young_man', 'man_town')
    def _check_permit(self):
        for rec in self:
            if rec.needs_permit and not all(
                (rec[n] for n in ['daughter', 'daughter_town', 'young_man', 'man_town'])
            ):
                raise ValidationError('يجب تعبئة جميع حقول إذن الزواج.')

    @api.constrains('birth_date', 'baptism_date', 'issue_date')
    def _check_dates(self):
        for rec in self:
            _check_date_order(rec, [
                ('birth_date', 'baptism_date'),
                ('baptism_date', 'issue_date'),
            ])
            _check_not_future(rec)


class ParishMarriage(models.Model):
    _name = 'parish.marriage'
    _inherit = ['parish.arabic.mixin', 'parish.signature.mixin']
    _description = 'بيان إكليل'

    issue_no = fields.Char(
        'رقم الصادر', required=True, readonly=True, copy=False,
        default=lambda self: self.env['ir.sequence'].sudo().next_by_code('parish.marriage'),
    )
    name = _person('اسم الزوج وشهرته')
    groom_father = _person('اسم والده')
    groom_mother = _person('اسم والدته')
    groom_birth_place = _place('مكان ولادته')
    groom_birth_date = _date('تاريخ ولادته')
    best_man = _person('اسم الإشبين')
    bride = _person('اسم الزوجة وشهرتها')
    bride_father = _person('اسم والدها')
    bride_mother = _person('اسم والدتها')
    bride_birth_place = _place('مكان ولادتها')
    bride_birth_date = _date('تاريخ ولادتها')
    bride_sect = fields.Char('طائفتها', required=True)
    bridesmaid = _person('اسم الإشبينة')
    place = _place('مكان الإكليل')
    date = _date('تاريخ الإكليل')
    priest = _person('الكاهن المكلِّل')
    permit_no = fields.Char('رقم الإذن', required=True)
    permit_date = _date('تاريخ الإذن')
    notes = fields.Text('ملاحظات', required=True, default='لا يوجد')

    @api.constrains('permit_date', 'date')
    def _check_dates(self):
        for rec in self:
            _check_date_order(rec, [('permit_date', 'date')])
            _check_not_future(rec)


class ParishDeath(models.Model):
    _name = 'parish.death'
    _inherit = ['parish.arabic.mixin', 'parish.signature.mixin']
    _description = 'بيان وفاة'

    issue_no = fields.Char(
        'رقم الصادر', required=True, readonly=True, copy=False,
        default=lambda self: self.env['ir.sequence'].sudo().next_by_code('parish.death'),
    )
    name = _person('اسم المتوفى وشهرته')
    father = _person('اسم والده')
    mother = _person('اسم أمه')
    birth_place = _place('مكان ميلاده')
    birth_date = _date('تاريخ ميلاده')
    death_place = _place('مكان وفاته')
    death_date = _date('تاريخ وفاته')
    cause = fields.Char('سبب الوفاة', required=True)
    sacraments = fields.Char('قبوله الأسرار', required=True)
    funeral_place = _place('مكان الجناز')
    funeral_date = _date('تاريخ الجناز')
    burial_place = _place('مكان الدفن')
    priest = _person('الكاهن المجنِّز')
    issue_date = _date('تاريخ التحرير')
    notes = fields.Text('ملاحظات', required=True, default='لا يوجد')

    @api.constrains('birth_date', 'death_date', 'funeral_date', 'issue_date')
    def _check_dates(self):
        for rec in self:
            _check_date_order(rec, [
                ('birth_date', 'death_date'),
                ('death_date', 'funeral_date'),
                ('funeral_date', 'issue_date'),
            ])
            _check_not_future(rec)
