import base64
import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import file_open

# Arabic letters, digits (both kinds), spaces and common punctuation
ARABIC = re.compile(r'[\u0621-\u065F\u0660-\u0669\u0670-\u06D3\u060C\u061B\u061F0-9\s.,:;()/\-]+')


def _person(string, gender=None):
    """A person is always chosen from an existing contact (validation).

    The dropdown lists every contact; the gender is only checked on save
    (see _validate_people and _gender_map).
    """
    return fields.Many2one(
        'res.partner', string, domain=[('is_company', '=', False)],
    )


def _fill_arabic(records, source):
    """Suggest the Arabic spelling of the chosen contact (still editable)."""
    for rec in records:
        partner = rec[source]
        rec[source + '_ar'] = partner._parish_arabic_name() if partner else False


def _autofill_from_contact(rec, person_field, mapping):
    """Keep the readonly relation fields in sync with the chosen contact."""
    person = rec[person_field]
    if not person:
        return
    for target, source in mapping.items():
        rec[target] = person[source]


_AR_DIGITS = str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩')


def _ar_date(value):
    """Date as Arabic-Indic numerals (DD/MM/YYYY) for printed certificates."""
    if not value:
        return ''
    if hasattr(value, 'strftime'):
        value = value.strftime('%d/%m/%Y')
    else:
        value = str(value)
        # handle ISO YYYY-MM-DD
        m = re.match(r'^(\d{4})-(\d{2})-(\d{2})$', value)
        if m:
            value = '%s/%s/%s' % (m.group(3), m.group(2), m.group(1))
    return value.translate(_AR_DIGITS)


def _norm_name(value):
    return ' '.join((value or '').strip().casefold().split())


def _place(string):
    """A place is always chosen from the editable Places list."""
    return fields.Many2one('parish.place', string)


def _location(string, city_field):
    """A church/parish filtered by the selected city field."""
    return fields.Many2one(
        'parish.parish', string,
        domain="[('city_id', '=', %s)]" % city_field,
    )


def _clear_place_if_city_changed(record, place_field, city_field):
    city, place = record[city_field], record[place_field]
    if city and place and place.city_id != city:
        record[place_field] = False


def _fill_city_from_place(record, place_field, city_field):
    place = record[place_field]
    if place:
        record[city_field] = place.city_id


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
    """Gender, uniqueness and duplicate-name rules for a certificate."""
    seen = {}
    names_seen = {}
    names_seen_field = {}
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
        # also guard against duplicated names entered as different contacts
        plain = _norm_name(partner._parish_plain_name())
        ar = _norm_name(partner._parish_base_arabic_name())
        for key in (plain, ar):
            if not key:
                continue
            if key in names_seen and names_seen[key] != partner.id:
                other = names_seen_field[key]
                raise ValidationError(
                    'لا يمكن أن يكون %s هو نفسه %s في الشهادة (اسم مكرر)'
                    % (record._fields[other].string, field.string)
                )
            names_seen[key] = partner.id
            names_seen_field[key] = name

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



def _validate_locations(record):
    """A church/parish must belong to the city shown on the same line."""
    for place_field, city_field in (getattr(record, '_location_map', None) or {}).items():
        place, city = record[place_field], record[city_field]
        if place and city and place.city_id != city:
            raise ValidationError(
                '%s يجب أن يتبع المدينة المختارة.'
                % record._fields[place_field].string
            )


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
                if not field.store or field.type not in ('char', 'text') or name in rec._arabic_skip_fields:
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

    _WEEKDAY_AR = {
        'monday': 'الاثنين', 'tuesday': 'الثلاثاء', 'wednesday': 'الأربعاء',
        'thursday': 'الخميس', 'friday': 'الجمعة', 'saturday': 'السبت', 'sunday': 'الأحد',
    }

    def ar_date(self, value):
        return _ar_date(value)

    def ar_digits(self, value):
        """Numbers written with Arabic-Indic digits (printed certificates)."""
        return str(value or '').translate(_AR_DIGITS)

    weekday = fields.Char('يوم الأسبوع', compute='_compute_weekday', store=True)

    @api.depends('issue_date')
    def _compute_weekday(self):
        for rec in self:
            rec.weekday = rec.ar_weekday(rec.issue_date) if rec.issue_date else False

    def ar_weekday(self, value=None, selected=None):
        """Arabic day name: the chosen one, otherwise taken from the date."""
        if selected:
            return self._WEEKDAY_AR.get(selected, '')
        if value:
            if isinstance(value, str):
                value = fields.Date.from_string(value)
            days = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
            return self._WEEKDAY_AR[days[value.weekday()]]
        return ''

    def crest_src(self):
        """The diocese crest embedded in the PDF (no external image request)."""
        with file_open('parish_records/static/description/crest.png', 'rb') as handle:
            return 'data:image/png;base64,' + base64.b64encode(handle.read()).decode()

    def ar_name(self, partner, ar_field=None):
        """Arabic-only person name for printed certificates."""
        self.ensure_one()
        deceased = bool(partner and partner.is_deceased)
        if ar_field:
            val = (self[ar_field] or '').strip()
            if val:
                if deceased and not val.startswith('مرحوم'):
                    return 'مرحوم ' + val
                return val
        if not partner:
            return ''
        return partner._parish_arabic_name() or ''

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            _validate_people(record)
            _validate_locations(record)
        return records

    def write(self, vals):
        result = super().write(vals)
        for record in self:
            _validate_people(record)
            _validate_locations(record)
        return result


class ParishHeaderMixin(models.AbstractModel):
    _name = 'parish.header.mixin'
    _description = 'Writable parish name in the document header'
    parish_text = fields.Char('رعية')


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

    @api.onchange('parish')
    def _onchange_parish(self):
        if self.parish:
            self.city_id = self.parish.city_id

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
        'parish.people.mixin', 'parish.city.mixin', 'parish.header.mixin',
        'mail.thread', 'mail.activity.mixin',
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
    register_city_id = fields.Many2one('parish.city', 'سجل')
    register_no = fields.Char('رقم')
    name = _person('بالمناداة')
    name_ar = fields.Char('بالمناداة (بالعربية)', compute='_compute_name_ar', store=True, readonly=False)

    @api.depends('name')
    def _compute_name_ar(self):
        _fill_arabic(self, 'name')

    baptism_name = fields.Char('بالعماد', required=True)
    father = _person('الأب وشهرته', 'male')
    father_ar = fields.Char('الأب وشهرته (بالعربية)', compute='_compute_father_ar', store=True, readonly=False)

    @api.depends('father')
    def _compute_father_ar(self):
        _fill_arabic(self, 'father')

    mother = _person('الأم وشهرتها', 'female')
    mother_ar = fields.Char('الأم وشهرتها (بالعربية)', compute='_compute_mother_ar', store=True, readonly=False)

    @api.depends('mother')
    def _compute_mother_ar(self):
        _fill_arabic(self, 'mother')

    godfather = _person('العرّاب', 'male')
    godfather_ar = fields.Char('العرّاب (بالعربية)', compute='_compute_godfather_ar', store=True, readonly=False)

    @api.depends('godfather')
    def _compute_godfather_ar(self):
        _fill_arabic(self, 'godfather')

    godmother = _person('العرّابة', 'female')
    godmother_ar = fields.Char('العرّابة (بالعربية)', compute='_compute_godmother_ar', store=True, readonly=False)

    @api.depends('godmother')
    def _compute_godmother_ar(self):
        _fill_arabic(self, 'godmother')

    birth_city_id = fields.Many2one('parish.city', 'مدينة الولادة')
    birth_place = _location('مكان الولادة', 'birth_city_id')
    birth_date = _date('تاريخ الولادة')
    baptism_city_id = fields.Many2one('parish.city', 'مدينة العماد')
    baptism_place = _location('مكان العماد والتثبيت', 'baptism_city_id')
    baptism_date = _date('تاريخ العماد والتثبيت')
    priest = _person('الكاهن المعمِّد', 'male')
    priest_ar = fields.Char('الكاهن المعمِّد (بالعربية)', compute='_compute_priest_ar', store=True, readonly=False)

    @api.depends('priest')
    def _compute_priest_ar(self):
        _fill_arabic(self, 'priest')

    town_city_id = fields.Many2one('parish.city', 'مدينة السجل')
    town = _location('بلدة السجل', 'town_city_id')
    issue_city_id = fields.Many2one('parish.city', 'مدينة التحرير')
    issue_place = _location('حررت في', 'issue_city_id')
    issue_date = fields.Date('تاريخ التحرير', required=True, default=fields.Date.today)

    _location_map = {
        'parish': 'city_id', 'birth_place': 'birth_city_id',
        'baptism_place': 'baptism_city_id', 'town': 'town_city_id',
        'issue_place': 'issue_city_id',
    }

    @api.onchange('name')
    def _onchange_name_contact(self):
        _autofill_from_contact(self, 'name', {
            'father': 'father_id',
            'mother': 'mother_id',
            'birth_city_id': 'birth_city_id',
            'birth_place': 'birth_place',
            'birth_date': 'birth_date',
            'register_city_id': 'register_city_id',
            'register_no': 'register_no',
        })

    @api.onchange('birth_city_id')
    def _onchange_birth_city_id(self):
        _clear_place_if_city_changed(self, 'birth_place', 'birth_city_id')

    @api.onchange('birth_place')
    def _onchange_birth_place(self):
        _fill_city_from_place(self, 'birth_place', 'birth_city_id')

    @api.onchange('baptism_city_id')
    def _onchange_baptism_city_id(self):
        _clear_place_if_city_changed(self, 'baptism_place', 'baptism_city_id')

    @api.onchange('baptism_place')
    def _onchange_baptism_place(self):
        _fill_city_from_place(self, 'baptism_place', 'baptism_city_id')

    @api.onchange('town_city_id')
    def _onchange_town_city_id(self):
        _clear_place_if_city_changed(self, 'town', 'town_city_id')

    @api.onchange('town')
    def _onchange_town(self):
        _fill_city_from_place(self, 'town', 'town_city_id')

    @api.onchange('issue_city_id')
    def _onchange_issue_city_id(self):
        _clear_place_if_city_changed(self, 'issue_place', 'issue_city_id')

    @api.onchange('issue_place')
    def _onchange_issue_place(self):
        _fill_city_from_place(self, 'issue_place', 'issue_city_id')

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
        'parish.people.mixin', 'parish.city.mixin', 'parish.header.mixin',
        'mail.thread', 'mail.activity.mixin',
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
    name_ar = fields.Char('الاسم (بالعربية)', compute='_compute_name_ar', store=True, readonly=False)

    @api.depends('name')
    def _compute_name_ar(self):
        _fill_arabic(self, 'name')

    father = _person('ابن / ابنة', 'male')
    father_ar = fields.Char('ابن / ابنة (بالعربية)', compute='_compute_father_ar', store=True, readonly=False)

    @api.depends('father')
    def _compute_father_ar(self):
        _fill_arabic(self, 'father')

    mother = _person('والدته', 'female')
    mother_ar = fields.Char('والدته (بالعربية)', compute='_compute_mother_ar', store=True, readonly=False)

    @api.depends('mother')
    def _compute_mother_ar(self):
        _fill_arabic(self, 'mother')

    church_city_id = fields.Many2one('parish.city', 'مدينة الكنيسة')
    church = _location('من أبناء كنيسة', 'church_city_id')
    town_city_id = fields.Many2one('parish.city', 'مدينة البلدة')
    town = _location('بلدة', 'town_city_id')
    birth_city_id = fields.Many2one('parish.city', 'مدينة المولود')
    birth_place = _location('المولود في', 'birth_city_id')
    birth_date = _date('تاريخ الولادة')
    baptism_date = _date('تاريخ العماد والتثبيت')
    priest = _person('الكاهن المعمِّد', 'male')
    priest_ar = fields.Char('الكاهن المعمِّد (بالعربية)', compute='_compute_priest_ar', store=True, readonly=False)

    @api.depends('priest')
    def _compute_priest_ar(self):
        _fill_arabic(self, 'priest')

    godfather = _person('العرّاب', 'male')
    godfather_ar = fields.Char('العرّاب (بالعربية)', compute='_compute_godfather_ar', store=True, readonly=False)

    @api.depends('godfather')
    def _compute_godfather_ar(self):
        _fill_arabic(self, 'godfather')

    godmother = _person('العرّابة', 'female')
    godmother_ar = fields.Char('العرّابة (بالعربية)', compute='_compute_godmother_ar', store=True, readonly=False)

    @api.depends('godmother')
    def _compute_godmother_ar(self):
        _fill_arabic(self, 'godmother')

    impediment = fields.Char('مانع من', required=True, default='لا يوجد')
    issue_city_id = fields.Many2one('parish.city', 'مدينة التحرير')
    issue_place = _location('حررت في', 'issue_city_id')
    issue_date = fields.Date('تاريخ التحرير', required=True, default=fields.Date.today)
    needs_permit = fields.Boolean('إذن زواج لفتاة ذاهبة إلى كنيسة أخرى')
    daughter = _person('نأذن بزواج ابنتنا', 'female')
    daughter_ar = fields.Char('نأذن بزواج ابنتنا (بالعربية)', compute='_compute_daughter_ar', store=True, readonly=False)

    @api.depends('daughter')
    def _compute_daughter_ar(self):
        _fill_arabic(self, 'daughter')

    daughter_town_city_id = fields.Many2one('parish.city', 'مدينة الفتاة')
    daughter_town = _location('من بلدة (الفتاة)', 'daughter_town_city_id')
    young_man = _person('على الشاب', 'male')
    young_man_ar = fields.Char('على الشاب (بالعربية)', compute='_compute_young_man_ar', store=True, readonly=False)

    @api.depends('young_man')
    def _compute_young_man_ar(self):
        _fill_arabic(self, 'young_man')

    man_town_city_id = fields.Many2one('parish.city', 'مدينة الشاب')
    man_town = _location('من بلدة (الشاب)', 'man_town_city_id')

    _location_map = {
        'parish': 'city_id', 'church': 'church_city_id',
        'town': 'town_city_id', 'birth_place': 'birth_city_id',
        'issue_place': 'issue_city_id',
        'daughter_town': 'daughter_town_city_id',
        'man_town': 'man_town_city_id',
    }

    @api.onchange('church_city_id')
    def _onchange_church_city_id(self):
        _clear_place_if_city_changed(self, 'church', 'church_city_id')

    @api.onchange('church')
    def _onchange_church(self):
        _fill_city_from_place(self, 'church', 'church_city_id')

    @api.onchange('town_city_id')
    def _onchange_town_city_id(self):
        _clear_place_if_city_changed(self, 'town', 'town_city_id')

    @api.onchange('town')
    def _onchange_town(self):
        _fill_city_from_place(self, 'town', 'town_city_id')

    @api.onchange('name')
    def _onchange_name_contact(self):
        _autofill_from_contact(self, 'name', {
            'father': 'father_id',
            'mother': 'mother_id',
            'birth_city_id': 'birth_city_id',
            'birth_place': 'birth_place',
            'birth_date': 'birth_date',
        })

    @api.onchange('daughter')
    def _onchange_daughter_contact(self):
        _autofill_from_contact(self, 'daughter', {
            'birth_city_id': 'birth_city_id',
            'birth_place': 'birth_place',
            'birth_date': 'birth_date',
        })

    @api.onchange('birth_city_id')
    def _onchange_birth_city_id(self):
        _clear_place_if_city_changed(self, 'birth_place', 'birth_city_id')

    @api.onchange('birth_place')
    def _onchange_birth_place(self):
        _fill_city_from_place(self, 'birth_place', 'birth_city_id')

    @api.onchange('issue_city_id')
    def _onchange_issue_city_id(self):
        _clear_place_if_city_changed(self, 'issue_place', 'issue_city_id')

    @api.onchange('issue_place')
    def _onchange_issue_place(self):
        _fill_city_from_place(self, 'issue_place', 'issue_city_id')

    @api.onchange('daughter_town_city_id')
    def _onchange_daughter_town_city_id(self):
        _clear_place_if_city_changed(self, 'daughter_town', 'daughter_town_city_id')

    @api.onchange('daughter_town')
    def _onchange_daughter_town(self):
        _fill_city_from_place(self, 'daughter_town', 'daughter_town_city_id')

    @api.onchange('man_town_city_id')
    def _onchange_man_town_city_id(self):
        _clear_place_if_city_changed(self, 'man_town', 'man_town_city_id')

    @api.onchange('man_town')
    def _onchange_man_town(self):
        _fill_city_from_place(self, 'man_town', 'man_town_city_id')

    @api.constrains('needs_permit', 'daughter', 'daughter_town_city_id', 'young_man', 'man_town_city_id')
    def _check_permit(self):
        for rec in self:
            if rec.needs_permit and not all(
                (rec[n] for n in ['daughter', 'daughter_town_city_id', 'young_man', 'man_town_city_id'])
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
    _inherit = [
        'parish.arabic.mixin', 'parish.signature.mixin', 'parish.people.mixin',
        'parish.header.mixin', 'mail.thread', 'mail.activity.mixin',
    ]
    city_id = fields.Many2one('parish.city', 'المدينة')
    parish = fields.Many2one(
        'parish.parish', 'الرعية', domain="[('city_id', '=', city_id)]",
    )

    @api.onchange('city_id')
    def _onchange_city_id(self):
        if self.parish and self.parish.city_id != self.city_id:
            self.parish = False

    @api.onchange('parish')
    def _onchange_parish(self):
        if self.parish:
            self.city_id = self.parish.city_id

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
    name_ar = fields.Char('اسم الزوج وشهرته (بالعربية)', compute='_compute_name_ar', store=True, readonly=False)

    @api.depends('name')
    def _compute_name_ar(self):
        _fill_arabic(self, 'name')

    groom_father = _person('اسم والده', 'male')
    groom_father_ar = fields.Char('اسم والده (بالعربية)', compute='_compute_groom_father_ar', store=True, readonly=False)

    @api.depends('groom_father')
    def _compute_groom_father_ar(self):
        _fill_arabic(self, 'groom_father')

    groom_mother = _person('اسم والدته', 'female')
    groom_mother_ar = fields.Char('اسم والدته (بالعربية)', compute='_compute_groom_mother_ar', store=True, readonly=False)

    @api.depends('groom_mother')
    def _compute_groom_mother_ar(self):
        _fill_arabic(self, 'groom_mother')

    groom_birth_city_id = fields.Many2one('parish.city', 'مدينة ولادته')
    groom_birth_place = _location('مكان ولادته', 'groom_birth_city_id')
    groom_birth_date = _date('تاريخ ولادته')
    best_man = _person('اسم الإشبين', 'male')
    best_man_ar = fields.Char('اسم الإشبين (بالعربية)', compute='_compute_best_man_ar', store=True, readonly=False)

    @api.depends('best_man')
    def _compute_best_man_ar(self):
        _fill_arabic(self, 'best_man')

    bride = _person('اسم الزوجة وشهرتها', 'female')
    bride_ar = fields.Char('اسم الزوجة وشهرتها (بالعربية)', compute='_compute_bride_ar', store=True, readonly=False)

    @api.depends('bride')
    def _compute_bride_ar(self):
        _fill_arabic(self, 'bride')

    bride_father = _person('اسم والدها', 'male')
    bride_father_ar = fields.Char('اسم والدها (بالعربية)', compute='_compute_bride_father_ar', store=True, readonly=False)

    @api.depends('bride_father')
    def _compute_bride_father_ar(self):
        _fill_arabic(self, 'bride_father')

    bride_mother = _person('اسم والدتها', 'female')
    bride_mother_ar = fields.Char('اسم والدتها (بالعربية)', compute='_compute_bride_mother_ar', store=True, readonly=False)

    @api.depends('bride_mother')
    def _compute_bride_mother_ar(self):
        _fill_arabic(self, 'bride_mother')

    bride_birth_city_id = fields.Many2one('parish.city', 'مدينة ولادتها')
    bride_birth_place = _location('مكان ولادتها', 'bride_birth_city_id')
    bride_birth_date = _date('تاريخ ولادتها')
    bride_sect = fields.Char('طائفتها')
    bridesmaid = _person('اسم الإشبينة', 'female')
    bridesmaid_ar = fields.Char('اسم الإشبينة (بالعربية)', compute='_compute_bridesmaid_ar', store=True, readonly=False)

    @api.depends('bridesmaid')
    def _compute_bridesmaid_ar(self):
        _fill_arabic(self, 'bridesmaid')

    place_city_id = fields.Many2one('parish.city', 'مدينة الإكليل')
    place = _location('مكان الإكليل', 'place_city_id')
    date = _date('تاريخ الإكليل')
    issue_date = fields.Date('تاريخ التحرير', default=fields.Date.today)
    priest = _person('الكاهن المكلِّل', 'male')
    priest_ar = fields.Char('الكاهن المكلِّل (بالعربية)', compute='_compute_priest_ar', store=True, readonly=False)

    @api.depends('priest')
    def _compute_priest_ar(self):
        _fill_arabic(self, 'priest')

    permit_no = fields.Char('رقم الإذن', required=True)
    permit_date = _date('تاريخ الإذن')
    notes = fields.Text('ملاحظات', required=True, default='لا يوجد')

    _location_map = {
        'groom_birth_place': 'groom_birth_city_id',
        'bride_birth_place': 'bride_birth_city_id',
        'place': 'place_city_id',
    }

    @api.onchange('name')
    def _onchange_groom_contact(self):
        _autofill_from_contact(self, 'name', {
            'groom_father': 'father_id',
            'groom_mother': 'mother_id',
            'groom_birth_city_id': 'birth_city_id',
            'groom_birth_place': 'birth_place',
            'groom_birth_date': 'birth_date',
        })

    @api.onchange('bride')
    def _onchange_bride_contact(self):
        _autofill_from_contact(self, 'bride', {
            'bride_father': 'father_id',
            'bride_mother': 'mother_id',
            'bride_birth_city_id': 'birth_city_id',
            'bride_birth_place': 'birth_place',
            'bride_birth_date': 'birth_date',
        })

    @api.onchange('groom_birth_city_id')
    def _onchange_groom_birth_city_id(self):
        _clear_place_if_city_changed(self, 'groom_birth_place', 'groom_birth_city_id')

    @api.onchange('groom_birth_place')
    def _onchange_groom_birth_place(self):
        _fill_city_from_place(self, 'groom_birth_place', 'groom_birth_city_id')

    @api.onchange('bride_birth_city_id')
    def _onchange_bride_birth_city_id(self):
        _clear_place_if_city_changed(self, 'bride_birth_place', 'bride_birth_city_id')

    @api.onchange('bride_birth_place')
    def _onchange_bride_birth_place(self):
        _fill_city_from_place(self, 'bride_birth_place', 'bride_birth_city_id')

    @api.onchange('place_city_id')
    def _onchange_place_city_id(self):
        _clear_place_if_city_changed(self, 'place', 'place_city_id')

    @api.onchange('place')
    def _onchange_place(self):
        _fill_city_from_place(self, 'place', 'place_city_id')

    @api.constrains('permit_date', 'date')
    def _check_dates(self):
        for rec in self:
            _check_date_order(rec, [('permit_date', 'date')])
            _check_not_future(rec)


class ParishDeath(models.Model):
    _name = 'parish.death'
    _inherit = [
        'parish.arabic.mixin', 'parish.signature.mixin', 'parish.people.mixin',
        'parish.header.mixin', 'mail.thread', 'mail.activity.mixin',
    ]
    city_id = fields.Many2one('parish.city', 'المدينة')
    parish = fields.Many2one(
        'parish.parish', 'الرعية', domain="[('city_id', '=', city_id)]",
    )

    @api.onchange('city_id')
    def _onchange_city_id(self):
        if self.parish and self.parish.city_id != self.city_id:
            self.parish = False

    @api.onchange('parish')
    def _onchange_parish(self):
        if self.parish:
            self.city_id = self.parish.city_id

    _description = 'بيان وفاة'
    _gender_map = {
        'father': 'male', 'mother': 'female', 'priest': 'male',
    }

    issue_no = fields.Char(
        'رقم الصادر', required=True, readonly=True, copy=False,
        default=lambda self: self.env['ir.sequence'].sudo().next_by_code('parish.death'),
    )
    name = _person('اسم المتوفى وشهرته')
    name_ar = fields.Char('اسم المتوفى وشهرته (بالعربية)', compute='_compute_name_ar', store=True, readonly=False)

    @api.depends('name')
    def _compute_name_ar(self):
        _fill_arabic(self, 'name')

    father = _person('اسم والده', 'male')
    father_ar = fields.Char('اسم والده (بالعربية)', compute='_compute_father_ar', store=True, readonly=False)

    @api.depends('father')
    def _compute_father_ar(self):
        _fill_arabic(self, 'father')

    mother = _person('اسم أمه', 'female')
    mother_ar = fields.Char('اسم أمه (بالعربية)', compute='_compute_mother_ar', store=True, readonly=False)

    @api.depends('mother')
    def _compute_mother_ar(self):
        _fill_arabic(self, 'mother')

    birth_city_id = fields.Many2one('parish.city', 'مدينة ميلاده')
    birth_place = _location('مكان ميلاده', 'birth_city_id')
    birth_date = _date('تاريخ ميلاده')
    death_city_id = fields.Many2one('parish.city', 'مدينة وفاته')
    death_place = _location('مكان وفاته', 'death_city_id')
    death_date = _date('تاريخ وفاته')
    cause = fields.Char('سبب الوفاة', required=True)
    sacraments = fields.Char('قبوله الأسرار', required=True)
    funeral_city_id = fields.Many2one('parish.city', 'مدينة الجناز')
    funeral_place = _location('مكان الجناز', 'funeral_city_id')
    funeral_date = _date('تاريخ الجناز')
    burial_city_id = fields.Many2one('parish.city', 'مدينة الدفن')
    burial_place = _location('مكان الدفن', 'burial_city_id')
    priest = _person('الكاهن المجنِّز', 'male')
    priest_ar = fields.Char('الكاهن المجنِّز (بالعربية)', compute='_compute_priest_ar', store=True, readonly=False)

    @api.depends('priest')
    def _compute_priest_ar(self):
        _fill_arabic(self, 'priest')

    issue_date = fields.Date('تاريخ التحرير', required=True, default=fields.Date.today)
    notes = fields.Text('ملاحظات', required=True, default='لا يوجد')

    _location_map = {
        'birth_place': 'birth_city_id', 'death_place': 'death_city_id',
        'funeral_place': 'funeral_city_id', 'burial_place': 'burial_city_id',
    }

    @api.onchange('name')
    def _onchange_name_contact(self):
        _autofill_from_contact(self, 'name', {
            'father': 'father_id',
            'mother': 'mother_id',
            'birth_city_id': 'birth_city_id',
            'birth_place': 'birth_place',
            'birth_date': 'birth_date',
        })

    @api.onchange('birth_city_id')
    def _onchange_birth_city_id(self):
        _clear_place_if_city_changed(self, 'birth_place', 'birth_city_id')

    @api.onchange('birth_place')
    def _onchange_birth_place(self):
        _fill_city_from_place(self, 'birth_place', 'birth_city_id')

    @api.onchange('death_city_id')
    def _onchange_death_city_id(self):
        _clear_place_if_city_changed(self, 'death_place', 'death_city_id')

    @api.onchange('death_place')
    def _onchange_death_place(self):
        _fill_city_from_place(self, 'death_place', 'death_city_id')

    @api.onchange('funeral_city_id')
    def _onchange_funeral_city_id(self):
        _clear_place_if_city_changed(self, 'funeral_place', 'funeral_city_id')

    @api.onchange('funeral_place')
    def _onchange_funeral_place(self):
        _fill_city_from_place(self, 'funeral_place', 'funeral_city_id')

    @api.onchange('burial_city_id')
    def _onchange_burial_city_id(self):
        _clear_place_if_city_changed(self, 'burial_place', 'burial_city_id')

    @api.onchange('burial_place')
    def _onchange_burial_place(self):
        _fill_city_from_place(self, 'burial_place', 'burial_city_id')

    @api.constrains('birth_date', 'death_date', 'funeral_date', 'issue_date')
    def _check_dates(self):
        for rec in self:
            _check_date_order(rec, [
                ('birth_date', 'death_date'),
                ('death_date', 'funeral_date'),
                ('funeral_date', 'issue_date'),
            ])
            _check_not_future(rec)
