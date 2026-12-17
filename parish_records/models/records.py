import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Arabic letters, digits (both kinds), spaces and common punctuation
ARABIC = re.compile(r'[\u0621-\u065F\u0660-\u0669\u0670-\u06D3\u060C\u061B\u061F0-9\s.,:;()/\-]+')


def _person(string, gender=None):
    """A person is always chosen from an existing contact (validation)."""
    domain = [('is_company', '=', False)]
    if gender:
        domain.append(('gender', '=', gender))
    return fields.Many2one('res.partner', string, domain=domain)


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


def _validate_people(record):
    """Gender, uniqueness and family-name rules for a certificate."""
    seen = {}
    for name, field in record._fields.items():
        if field.type != 'many2one' or field.comodel_name != 'res.partner':
            continue
        partner = record[name]
        if not partner:
            continue
        if partner.id in seen:
            raise ValidationError(
                'لا يمكن أن يكون %s هو نفسه %s في الشهادة'
                % (record._fields[seen[partner.id]].string, field.string)
            )
        seen[partner.id] = name

    for name, expected in (record._gender_map or {}).items():
        partner = record[name]
        if not partner:
            continue
        if not partner.gender:
            raise ValidationError('الرجاء تحديد الجنس في جهة الاتصال: %s' % partner.display_name)
        if partner.gender != expected:
            raise ValidationError(
                'يجب أن يكون %s %s'
                % (record._fields[name].string, 'ذكر' if expected == 'male' else 'أنثى')
            )

    for person_field, father_field in (record._family_pairs or []):
        person, father = record[person_field], record[father_field]
        if not person or not father:
            continue
        if person.gender != 'male':
            continue
        if not person.family_name or not father.family_name:
            raise ValidationError('الرجاء إدخال الاسم العائلي في جهة الاتصال قبل حفظ الشهادة.')
        if person.family_name.strip().casefold() != father.family_name.strip().casefold():
            raise ValidationError('يجب أن يتطابق الاسم العائلي للرجل مع اسم والده.')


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


class ParishPeopleMixin(models.AbstractModel):
    _name = 'parish.people.mixin'
    _description = 'People validation'
    _gender_map = {}
    _family_pairs = []

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            _validate_people(record)
        return records

    def write(self, vals):
        result = super().write(vals)
        for record in self:
            _validate_people(record)
        return result


class ParishCityMixin(models.AbstractModel):
    _name = 'parish.city.mixin'
    _description = 'الرعية تتبع المدينة المختارة'

    city_id = fields.Many2one('parish.city', 'المدينة', required=True)
    parish = fields.Many2one(
        'parish.parish', 'الرعية', required=True,
        domain="[('city_id', '=', city_id)]",
    )

    @api.onchange('city_id')
    def _onchange_city_id(self):
        if self.parish and self.parish.city_id != self.city_id:
            self.parish = False

    @api.constrains('city_id', 'parish')
    def _check_parish_city(self):
        for rec in self:
            if rec.parish and rec.parish.city_id != rec.city_id:
                raise ValidationError('الرعية يجب أن تتبع المدينة المختارة.')


class ParishRegion(models.Model):
    _name = 'parish.region'
    _inherit = 'parish.arabic.mixin'
    _description = 'منطقة'
    _order = 'name'

    name = fields.Char('المنطقة', required=True)
    city_ids = fields.One2many('parish.city', 'region_id', 'المدن')


class ParishCity(models.Model):
    _name = 'parish.city'
    _inherit = 'parish.arabic.mixin'
    _description = 'مدينة'
    _order = 'name'

    name = fields.Char('المدينة', required=True)
    region_id = fields.Many2one('parish.region', 'المنطقة', required=True)
    parish_ids = fields.One2many('parish.parish', 'city_id', 'الرعايا')


class ParishParish(models.Model):
    _name = 'parish.parish'
    _inherit = 'parish.arabic.mixin'
    _description = 'رعية'
    _order = 'name'

    name = fields.Char('الرعية', required=True)
    city_id = fields.Many2one('parish.city', 'المدينة', required=True)


class ParishPlace(models.Model):
    _name = 'parish.place'
    _inherit = 'parish.arabic.mixin'
    _description = 'مكان'
    _order = 'name'

    region_id = fields.Many2one('parish.region', 'المنطقة', required=True)
    city_id = fields.Many2one(
        'parish.city', 'المدينة', required=True,
        domain="[('region_id', '=', region_id)]",
    )
    parish_id = fields.Many2one(
        'parish.parish', 'الرعية', required=True,
        domain="[('city_id', '=', city_id)]",
    )
    name = fields.Char('الاسم', compute='_compute_name', store=True)

    @api.depends('region_id.name', 'city_id.name', 'parish_id.name')
    def _compute_name(self):
        for rec in self:
            rec.name = ' - '.join(filter(None, [
                rec.parish_id.name, rec.city_id.name, rec.region_id.name,
            ]))

    @api.onchange('region_id')
    def _onchange_region(self):
        self.city_id = False
        self.parish_id = False

    @api.onchange('city_id')
    def _onchange_city(self):
        self.parish_id = False

    @api.constrains('region_id', 'city_id', 'parish_id')
    def _check_hierarchy(self):
        for rec in self:
            if rec.city_id and rec.city_id.region_id != rec.region_id:
                raise ValidationError('المدينة يجب أن تتبع المنطقة المختارة.')
            if rec.parish_id and rec.parish_id.city_id != rec.city_id:
                raise ValidationError('الرعية يجب أن تتبع المدينة المختارة.')
            duplicate = self.search_count([
                ('region_id', '=', rec.region_id.id),
                ('city_id', '=', rec.city_id.id),
                ('parish_id', '=', rec.parish_id.id),
                ('id', '!=', rec.id),
            ])
            if duplicate:
                raise ValidationError('هذا المكان موجود مسبقاً.')


class ParishBaptism(models.Model):
    _name = 'parish.baptism'
    _inherit = [
        'parish.arabic.mixin', 'parish.signature.mixin',
        'parish.people.mixin', 'parish.city.mixin',
    ]
    _description = 'شهادة ولادة وعماد'
    _gender_map = {
        'father': 'male', 'mother': 'female',
        'godfather': 'male', 'godmother': 'female', 'priest': 'male',
    }

    issue_no = fields.Char(
        'رقم الصادر', required=True, readonly=True, copy=False,
        default=lambda self: self.env['ir.sequence'].sudo().next_by_code('parish.baptism'),
    )
    register = fields.Char('سجل', required=True)
    register_no = fields.Char('رقم', required=True)
    name = _person('بالمناداة')
    baptism_name = fields.Char('بالعماد', required=True)
    father = _person('الأب وشهرته', 'male')
    mother = _person('الأم وشهرتها', 'female')
    godfather = _person('العرّاب', 'male')
    godmother = _person('العرّابة', 'female')
    birth_place = _place('مكان الولادة')
    birth_date = _date('تاريخ الولادة')
    baptism_place = _place('مكان العماد والتثبيت')
    baptism_date = _date('تاريخ العماد والتثبيت')
    priest = _person('الكاهن المعمِّد', 'male')
    town = _place('بلدة السجل')
    issue_place = _place('حررت في')
    issue_date = _date('تاريخ التحرير')
    _family_pairs = [('name', 'father')]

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
    _inherit = [
        'parish.arabic.mixin', 'parish.signature.mixin',
        'parish.people.mixin', 'parish.city.mixin',
    ]
    _description = 'مطلق حال'
    _gender_map = {
        'father': 'male', 'mother': 'female',
        'godfather': 'male', 'godmother': 'female',
        'priest': 'male', 'daughter': 'female', 'young_man': 'male',
    }

    issue_no = fields.Char(
        'رقم الصادر', required=True, readonly=True, copy=False,
        default=lambda self: self.env['ir.sequence'].sudo().next_by_code('parish.freestatus'),
    )
    name = _person('الاسم')
    father = _person('ابن / ابنة', 'male')
    mother = _person('والدته', 'female')
    church = _place('من أبناء كنيسة')
    town = _place('بلدة')
    birth_place = _place('المولود في')
    birth_date = _date('تاريخ الولادة')
    baptism_date = _date('تاريخ العماد والتثبيت')
    priest = _person('الكاهن المعمِّد', 'male')
    godfather = _person('العرّاب', 'male')
    godmother = _person('العرّابة', 'female')
    impediment = fields.Char('مانع من', required=True, default='لا يوجد')
    issue_place = _place('حررت في')
    issue_date = _date('تاريخ التحرير')
    needs_permit = fields.Boolean('إذن زواج لفتاة ذاهبة إلى كنيسة أخرى')
    daughter = _person('نأذن بزواج ابنتنا', 'female')
    daughter_town = _place('من بلدة (الفتاة)')
    young_man = _person('على الشاب', 'male')
    man_town = _place('من بلدة (الشاب)')
    _family_pairs = [('name', 'father')]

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
    _inherit = ['parish.arabic.mixin', 'parish.signature.mixin', 'parish.people.mixin']
    _description = 'بيان إكليل'
    _gender_map = {
        'name': 'male', 'groom_father': 'male', 'groom_mother': 'female',
        'best_man': 'male', 'bride': 'female', 'bride_father': 'male',
        'bride_mother': 'female', 'bridesmaid': 'female', 'priest': 'male',
    }

    issue_no = fields.Char(
        'رقم الصادر', required=True, readonly=True, copy=False,
        default=lambda self: self.env['ir.sequence'].sudo().next_by_code('parish.marriage'),
    )
    name = _person('اسم الزوج وشهرته', 'male')
    groom_father = _person('اسم والده', 'male')
    groom_mother = _person('اسم والدته', 'female')
    groom_birth_place = _place('مكان ولادته')
    groom_birth_date = _date('تاريخ ولادته')
    best_man = _person('اسم الإشبين', 'male')
    bride = _person('اسم الزوجة وشهرتها', 'female')
    bride_father = _person('اسم والدها', 'male')
    bride_mother = _person('اسم والدتها', 'female')
    bride_birth_place = _place('مكان ولادتها')
    bride_birth_date = _date('تاريخ ولادتها')
    bride_sect = fields.Char('طائفتها', required=True)
    bridesmaid = _person('اسم الإشبينة', 'female')
    place = _place('مكان الإكليل')
    date = _date('تاريخ الإكليل')
    priest = _person('الكاهن المكلِّل', 'male')
    permit_no = fields.Char('رقم الإذن', required=True)
    permit_date = _date('تاريخ الإذن')
    notes = fields.Text('ملاحظات', required=True, default='لا يوجد')
    _family_pairs = [('name', 'groom_father')]

    @api.constrains('permit_date', 'date')
    def _check_dates(self):
        for rec in self:
            _check_date_order(rec, [('permit_date', 'date')])
            _check_not_future(rec)


class ParishDeath(models.Model):
    _name = 'parish.death'
    _inherit = ['parish.arabic.mixin', 'parish.signature.mixin', 'parish.people.mixin']
    _description = 'بيان وفاة'
    _gender_map = {
        'father': 'male', 'mother': 'female', 'priest': 'male',
    }

    issue_no = fields.Char(
        'رقم الصادر', required=True, readonly=True, copy=False,
        default=lambda self: self.env['ir.sequence'].sudo().next_by_code('parish.death'),
    )
    name = _person('اسم المتوفى وشهرته')
    father = _person('اسم والده', 'male')
    mother = _person('اسم أمه', 'female')
    birth_place = _place('مكان ميلاده')
    birth_date = _date('تاريخ ميلاده')
    death_place = _place('مكان وفاته')
    death_date = _date('تاريخ وفاته')
    cause = fields.Char('سبب الوفاة', required=True)
    sacraments = fields.Char('قبوله الأسرار', required=True)
    funeral_place = _place('مكان الجناز')
    funeral_date = _date('تاريخ الجناز')
    burial_place = _place('مكان الدفن')
    priest = _person('الكاهن المجنِّز', 'male')
    issue_date = _date('تاريخ التحرير')
    notes = fields.Text('ملاحظات', required=True, default='لا يوجد')
    _family_pairs = [('name', 'father')]

    @api.constrains('birth_date', 'death_date', 'funeral_date', 'issue_date')
    def _check_dates(self):
        for rec in self:
            _check_date_order(rec, [
                ('birth_date', 'death_date'),
                ('death_date', 'funeral_date'),
                ('funeral_date', 'issue_date'),
            ])
            _check_not_future(rec)
