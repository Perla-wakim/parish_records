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
    """Keep the readonly relation fields in sync with the chosen contact.

    Returns an onchange warning when the contact is missing some of the data,
    so the user knows what to complete in Contacts.
    """
    person = rec[person_field]
    if not person:
        return None
    missing = []
    for target, source in mapping.items():
        rec[target] = person[source]
        if not person[source]:
            missing.append(person._fields[source].string)
    if missing:
        return {'warning': {
            'title': 'بيانات ناقصة في جهة الاتصال',
            'message': 'الرجاء إكمال هذه البيانات في جهة الاتصال "%s" ثم اختيارها من جديد: %s'
                       % (person.display_name, '، '.join(missing)),
        }}
    return None


def _sync_from_contact(rec, person_field, mapping):
    """Server-side copy of contact data (safety net).

    The form uses readonly+force_save for these fields, but if the web client
    does not submit a readonly value (or the onchange was interrupted), the
    database would reject the save with a raw "Missing required field" error.
    Filling on the server keeps the saved record consistent with the contact.
    """
    person = rec[person_field]
    if not person:
        return
    for target, source in mapping.items():
        if not rec[target] and person[source]:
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


_AR_DIACRITICS_RE = re.compile(r'[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]')
_DECEASED_PREFIX_RE = re.compile(r'^\u0645\u0631\u062D\u0648\u0645[\u0629\u0647]?\s+')


def _norm_arabic_person_name(value):
    """Normalize an Arabic personal name for identity comparison.

    Normalizes spacing/case, removes diacritics/tatweel, and unifies common
    alef/ya/ta-marbuta variants so the same name written with minor variants
    is treated as the same person.
    """
    if not value:
        return ''
    text = ' '.join(str(value).strip().split()).casefold()
    text = _AR_DIACRITICS_RE.sub('', text)
    # "مرحوم / مرحومة" is added on printouts for deceased people; it is not part of the name.
    text = _DECEASED_PREFIX_RE.sub('', text)
    # Alef variants -> bare alef
    text = text.translate(str.maketrans({
        '\u0622': '\u0627',  # ALEF WITH MADDA ABOVE
        '\u0623': '\u0627',  # ALEF WITH HAMZA ABOVE
        '\u0625': '\u0627',  # ALEF WITH HAMZA BELOW
        '\u0671': '\u0627',  # ALEF WASLA
        '\u0649': '\u064A',  # ALEF MAKSURA -> YEH
        '\u0629': '\u0647',  # TEH MARBUTA -> HEH
        '\u0624': '\u0648',  # WAW WITH HAMZA ABOVE
        '\u0626': '\u064A',  # YEH WITH HAMZA ABOVE
    }))
    return ' '.join(text.split())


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


def _person_full_arabic_name(partner):
    """Full Arabic name (given + surname) for identity comparisons."""
    if not partner:
        return ''
    # Prefer explicit Arabic name; fallback to transliterated first+family name.
    return (partner.arabic_name or '').strip() or partner._parish_base_arabic_name()


# child field -> parent fields (the child must not be the same person as any of them)
_PARENT_CHECKS = {
    'name': ('father', 'mother', 'groom_father', 'groom_mother'),
    'bride': ('bride_father', 'bride_mother'),
}


def _normalized_full_name(record, person_field):
    """Normalized Arabic full name of a person field of a certificate.

    The Arabic text that is printed (``<field>_ar``) is used first, so a person
    typed without a linked contact is still compared; otherwise the contact's
    Arabic full name is used.
    """
    text_field = person_field + '_ar'
    text = record[text_field] if text_field in record._fields else ''
    return _norm_arabic_person_name(text or _person_full_arabic_name(record[person_field]))


def _check_not_own_parent(record):
    """Reject a record where the child is their own father or mother.

    Linked contacts are compared by ID. When a person is not linked (or the
    contacts differ) the normalized Arabic full names are compared instead.
    """
    for child_field, parent_fields in _PARENT_CHECKS.items():
        if child_field not in record._fields:
            continue
        child = record[child_field]
        child_name = _normalized_full_name(record, child_field)
        for parent_field in parent_fields:
            if parent_field not in record._fields:
                continue
            parent = record[parent_field]
            if child and parent and child.id == parent.id:
                same = True
            else:
                parent_name = _normalized_full_name(record, parent_field)
                same = bool(child_name and parent_name and child_name == parent_name)
            if same:
                if 'mother' in parent_field:
                    raise ValidationError(
                        'لا يمكن أن يكون الشخص أمّاً لنفسه.\n'
                        'A person cannot be their own mother.'
                    )
                raise ValidationError(
                    'لا يمكن أن يكون الشخص أباً لنفسه.\n'
                    'A person cannot be their own father.'
                )


def _validate_people(record):
    """Gender, uniqueness and duplicate-name rules for a certificate."""
    _check_not_own_parent(record)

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
    signature = fields.Image('التوقيع', max_width=200, max_height=200, exportable=False)


class ParishPeopleMixin(models.AbstractModel):
    _name = 'parish.people.mixin'
    _description = 'People validation'
    _gender_map = {}
    # person_field -> {target field on certificate: source field on contact}
    _contact_sync_map = {}
    _contact_required_fields = ()

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        res = super().fields_get(allfields=allfields, attributes=attributes)
        # Mail/chatter technical fields are noisy/bulky in exports and can make
        # "export all fields" fail or produce unusable spreadsheets.
        non_exportable = {
            'message_ids', 'message_follower_ids', 'activity_ids',
            'message_partner_ids', 'message_attachment_count',
            'message_has_error', 'message_has_error_counter',
            'message_has_sms_error', 'message_is_follower',
            'message_main_attachment_id', 'message_needaction',
            'message_needaction_counter', 'message_unread',
            'message_unread_counter', 'website_message_ids',
            'activity_exception_decoration', 'activity_exception_icon',
            'activity_state', 'activity_summary', 'activity_type_icon',
            'activity_type_id', 'activity_user_id', 'activity_date_deadline',
            'has_message', 'rating_ids',
        }
        for name in non_exportable:
            if name in res:
                res[name]['exportable'] = False
        return res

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

    def _contact_missing_message(self, field_name):
        field = self._fields[field_name]
        return (
            'الرجاء تعبئة حقل "%s". إذا كان هذا الحقل يُعبأ تلقائياً من جهة الاتصال، '
            'فتأكد أن جهة الاتصال تحتوي على هذه المعلومة ثم اخترها من جديد.'
            % field.string
        )

    def _normalize_person_id(self, value):
        """Return a res.partner id from an RPC/model value, or False.

        Tests and some callers may pass a recordset. Normalizing avoids low-level
        database errors (e.g. psycopg2 can't adapt a record object) and lets Odoo
        perform its normal relation validation.
        """
        if not value:
            return False
        if isinstance(value, models.BaseModel):
            if value._name != 'res.partner' or not value:
                return False
            return value.id
        if isinstance(value, int):
            return value
        # web client / RPC sometimes sends (id, name)
        if isinstance(value, (list, tuple)) and value and isinstance(value[0], int):
            return value[0]
        return False

    def _sync_contact_fields(self):
        for rec in self:
            for person_field, mapping in self._contact_sync_map.items():
                _sync_from_contact(rec, person_field, mapping)
        required = getattr(self, '_contact_required_fields', ())
        for rec in self:
            for name in required:
                if rec[name]:
                    continue
                # Only block when this field is expected from a selected contact
                # (or is itself required on the model). This keeps saves working
                # when no contact was selected, while still giving a clear error
                # for incomplete selected contact data.
                person_selected = any(
                    rec[person_field]
                    for person_field, mapping in rec._contact_sync_map.items()
                    if name in mapping
                )
                field = rec._fields.get(name)
                if person_selected or (field and field.required):
                    raise ValidationError(self._contact_missing_message(name))

    def _prefill_contact_vals(self, vals):
        """Fill missing contact-derived values before DB insert/update.

        Readonly fields are shown on the form but the web client may not send
        them back in every RPC payload. Copying the values server-side prevents
        raw database 'Missing required field' errors and keeps the record in
        sync with the selected contact.
        """
        vals = dict(vals)
        for person_field, mapping in self._contact_sync_map.items():
            person_id = self._normalize_person_id(vals.get(person_field))
            if not person_id:
                continue
            missing = [source for target, source in mapping.items() if not vals.get(target)]
            if not missing:
                continue
            person = self.env['res.partner'].browse(person_id).exists()
            if not person:
                continue
            for target, source in mapping.items():
                if vals.get(target):
                    continue
                value = person[source]
                if value:
                    vals[target] = value.id if isinstance(value, models.BaseModel) else value
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for vals in vals_list:
            vals = self._prefill_contact_vals(dict(vals))
            # Guarantee DB-required contact-derived values are present before INSERT.
            for person_field, mapping in self._contact_sync_map.items():
                person_id = self._normalize_person_id(vals.get(person_field))
                if not person_id:
                    continue
                person = self.env['res.partner'].browse(person_id).exists()
                if not person:
                    continue
                for target, source in mapping.items():
                    if vals.get(target):
                        continue
                    value = person[source]
                    if value:
                        vals[target] = value.id if isinstance(value, models.BaseModel) else value
                    elif target in getattr(self, '_contact_required_fields', ()):
                        raise ValidationError(self._contact_missing_message(target))
            # Final guard: never let a DB NOT NULL produce a raw ORM error.
            # Only enforce contact-derived required fields when the related
            # contact was actually selected; otherwise keep the record creatable
            # (e.g. certificates typed without selecting a contact).
            for name in getattr(self, '_contact_required_fields', ()):
                if vals.get(name):
                    continue
                field = self._fields.get(name)
                selected = any(
                    self._normalize_person_id(vals.get(person_field))
                    for person_field, mapping in self._contact_sync_map.items()
                    if name in mapping
                )
                if selected or (field and field.required and not any(name in mapping for mapping in self._contact_sync_map.values())):
                    raise ValidationError(self._contact_missing_message(name))
            prepared.append(vals)
        records = super().create(prepared)
        # Final sync in case anything was still missing (uses stored contact).
        if not self.env.context.get('_parish_skip_contact_sync'):
            for rec in records:
                updates = {}
                for person_field, mapping in rec._contact_sync_map.items():
                    person = rec[person_field]
                    if not person:
                        continue
                    for target, source in mapping.items():
                        value = person[source]
                        if value and not rec[target]:
                            updates[target] = value
                if updates:
                    rec.with_context(_parish_skip_contact_sync=True).write(updates)
            records._sync_contact_fields()
        for record in records:
            _validate_people(record)
        return records

    def write(self, vals):
        vals = dict(vals)
        if any(field in vals for field in self._contact_sync_map):
            vals = self._prefill_contact_vals(vals)
        result = super().write(vals)
        if not self.env.context.get('_parish_skip_contact_sync'):
            for rec in self:
                updates = {}
                for person_field, mapping in rec._contact_sync_map.items():
                    person = rec[person_field]
                    if not person:
                        continue
                    for target, source in mapping.items():
                        value = person[source]
                        if value and not rec[target]:
                            updates[target] = value
                if updates:
                    rec.with_context(_parish_skip_contact_sync=True).write(updates)
            self._sync_contact_fields()
        for record in self:
            _validate_people(record)
        return result

    def image_src(self, filename):
        """A picture from static/description embedded in the PDF."""
        with file_open('parish_records/static/description/' + filename, 'rb') as handle:
            return 'data:image/png;base64,' + base64.b64encode(handle.read()).decode()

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


class ParishHeaderMixin(models.AbstractModel):
    _name = 'parish.header.mixin'
    _description = 'Typed parish (church) name in the document header'
    parish_text = fields.Char('رعية')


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


class ParishBaptism(models.Model):
    _name = 'parish.baptism'
    _inherit = [
        'parish.arabic.mixin', 'parish.signature.mixin',
        'parish.people.mixin', 'parish.header.mixin',
        'mail.thread', 'mail.activity.mixin',
    ]
    _description = 'شهادة ولادة وعماد'
    has_duplicate = fields.Boolean(compute='_compute_has_duplicate', compute_sudo=True)

    @api.depends('name')
    def _compute_has_duplicate(self):
        """Another record of this kind already exists for the same person."""
        for rec in self:
            rec.has_duplicate = bool(rec.name) and bool(self.search_count(
                [('name', '=', rec.name.id), ('id', '!=', rec._origin.id)], limit=1))

    _gender_map = {
        'father': 'male', 'mother': 'female',
        'godfather': 'male', 'godmother': 'female', 'priest': 'male',
    }
    _contact_sync_map = {
        'name': {
            'father': 'father_id',
            'mother': 'mother_id',
            'birth_city_id': 'birth_city_id',
            'birth_date': 'birth_date',
            'register_city_id': 'register_city_id',
            'register_no': 'register_no',
        },
    }
    _contact_required_fields = ('father', 'mother', 'birth_city_id', 'birth_date', 'register_city_id', 'register_no')

    # The city is picked from the city list; the parish (church) name next to
    # it in the header is typed by the user (parish_text, see the header mixin).
    city_id = fields.Many2one('parish.city', 'المدينة', required=True)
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
    birth_date = _date('تاريخ الولادة')
    baptism_city_id = fields.Many2one('parish.city', 'مدينة العماد')
    baptism_date = _date('تاريخ العماد والتثبيت')
    priest = _person('الكاهن المعمِّد', 'male')
    priest_ar = fields.Char('الكاهن المعمِّد (بالعربية)', compute='_compute_priest_ar', store=True, readonly=False)

    @api.depends('priest')
    def _compute_priest_ar(self):
        _fill_arabic(self, 'priest')

    town_city_id = fields.Many2one('parish.city', 'مدينة السجل')
    issue_city_id = fields.Many2one('parish.city', 'مدينة التحرير')
    issue_date = fields.Date('تاريخ التحرير', required=True, default=fields.Date.today)

    @api.onchange('name')
    def _onchange_name_contact(self):
        return _autofill_from_contact(self, 'name', self._contact_sync_map.get('name', {}))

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
        'parish.people.mixin', 'parish.header.mixin',
        'mail.thread', 'mail.activity.mixin',
    ]
    _description = 'مطلق حال'
    _gender_map = {
        'father': 'male', 'mother': 'female',
        'godfather': 'male', 'godmother': 'female',
        'priest': 'male', 'daughter': 'female', 'young_man': 'male',
    }
    _contact_sync_map = {
        'name': {
            'father': 'father_id',
            'mother': 'mother_id',
            'birth_city_id': 'birth_city_id',
            'birth_date': 'birth_date',
        },
    }
    _contact_required_fields = ('father', 'mother', 'birth_city_id', 'birth_date')

    # The city is picked from the city list; the parish (church) name next to
    # it in the header is typed by the user (parish_text, see the header mixin).
    city_id = fields.Many2one('parish.city', 'المدينة', required=True)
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
    # The church is typed, not picked from a list.
    church_text = fields.Char('كنيسة')
    town_city_id = fields.Many2one('parish.city', 'مدينة البلدة')
    birth_city_id = fields.Many2one('parish.city', 'مدينة المولود')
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
    parish_servant = fields.Char('خادم رعية')
    issue_city_id = fields.Many2one('parish.city', 'مدينة التحرير')
    issue_date = fields.Date('تاريخ التحرير', required=True, default=fields.Date.today)
    needs_permit = fields.Boolean('إذن زواج لفتاة ذاهبة إلى كنيسة أخرى')
    daughter = _person('نأذن بزواج ابنتنا', 'female')
    daughter_ar = fields.Char('نأذن بزواج ابنتنا (بالعربية)', compute='_compute_daughter_ar', store=True, readonly=False)

    @api.depends('daughter')
    def _compute_daughter_ar(self):
        _fill_arabic(self, 'daughter')

    daughter_town_city_id = fields.Many2one('parish.city', 'مدينة الفتاة')
    young_man = _person('على الشاب', 'male')
    young_man_ar = fields.Char('على الشاب (بالعربية)', compute='_compute_young_man_ar', store=True, readonly=False)

    @api.depends('young_man')
    def _compute_young_man_ar(self):
        _fill_arabic(self, 'young_man')

    man_town_city_id = fields.Many2one('parish.city', 'مدينة الشاب')

    @api.onchange('name')
    def _onchange_name_contact(self):
        return _autofill_from_contact(self, 'name', self._contact_sync_map.get('name', {}))

    @api.onchange('daughter')
    def _onchange_daughter_contact(self):
        return _autofill_from_contact(self, 'daughter', {
            'birth_city_id': 'birth_city_id',
            'birth_date': 'birth_date',
        })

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
    # The city is picked from the city list; the parish (church) name next to
    # it in the header is typed by the user (parish_text, see the header mixin).
    city_id = fields.Many2one('parish.city', 'المدينة')
    _description = 'بيان إكليل'
    _gender_map = {
        'name': 'male', 'groom_father': 'male', 'groom_mother': 'female',
        'best_man': 'male', 'bride': 'female', 'bride_father': 'male',
        'bride_mother': 'female', 'bridesmaid': 'female', 'priest': 'male',
    }
    _contact_sync_map = {
        'name': {
            'groom_father': 'father_id',
            'groom_mother': 'mother_id',
            'groom_birth_city_id': 'birth_city_id',
            'groom_birth_date': 'birth_date',
        },
        'bride': {
            'bride_father': 'father_id',
            'bride_mother': 'mother_id',
            'bride_birth_city_id': 'birth_city_id',
            'bride_birth_date': 'birth_date',
        },
    }
    _contact_required_fields = (
        'groom_father', 'groom_mother', 'groom_birth_city_id', 'groom_birth_date',
        'bride_father', 'bride_mother', 'bride_birth_city_id', 'bride_birth_date',
    )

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
    bride_birth_date = _date('تاريخ ولادتها')
    bride_sect = fields.Char('طائفتها')
    bridesmaid = _person('اسم الإشبينة', 'female')
    bridesmaid_ar = fields.Char('اسم الإشبينة (بالعربية)', compute='_compute_bridesmaid_ar', store=True, readonly=False)

    @api.depends('bridesmaid')
    def _compute_bridesmaid_ar(self):
        _fill_arabic(self, 'bridesmaid')

    place_city_id = fields.Many2one('parish.city', 'مدينة الإكليل')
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

    @api.onchange('name')
    def _onchange_groom_contact(self):
        return _autofill_from_contact(self, 'name', self._contact_sync_map.get('name', {}))

    @api.onchange('bride')
    def _onchange_bride_contact(self):
        return _autofill_from_contact(self, 'bride', self._contact_sync_map.get('bride', {}))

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
    # The city is picked from the city list; the parish (church) name next to
    # it in the header is typed by the user (parish_text, see the header mixin).
    city_id = fields.Many2one('parish.city', 'المدينة')
    _description = 'بيان وفاة'
    has_duplicate = fields.Boolean(compute='_compute_has_duplicate', compute_sudo=True)

    @api.depends('name')
    def _compute_has_duplicate(self):
        """Another record of this kind already exists for the same person."""
        for rec in self:
            rec.has_duplicate = bool(rec.name) and bool(self.search_count(
                [('name', '=', rec.name.id), ('id', '!=', rec._origin.id)], limit=1))

    _gender_map = {
        'father': 'male', 'mother': 'female', 'priest': 'male',
    }
    _contact_sync_map = {
        'name': {
            'father': 'father_id',
            'mother': 'mother_id',
            'birth_city_id': 'birth_city_id',
            'birth_date': 'birth_date',
        },
    }
    _contact_required_fields = ('father', 'mother', 'birth_city_id', 'birth_date')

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
    birth_date = _date('تاريخ ميلاده')
    death_city_id = fields.Many2one('parish.city', 'مدينة وفاته')
    death_date = _date('تاريخ وفاته')
    cause = fields.Char('سبب الوفاة', required=True)
    sacraments = fields.Char('قبوله الأسرار', required=True)
    funeral_city_id = fields.Many2one('parish.city', 'مدينة الجناز')
    funeral_date = _date('تاريخ الجناز')
    burial_city_id = fields.Many2one('parish.city', 'مدينة الدفن')
    burial_place = fields.Char('مكان الدفن')
    priest = _person('الكاهن المجنِّز', 'male')
    priest_ar = fields.Char('الكاهن المجنِّز (بالعربية)', compute='_compute_priest_ar', store=True, readonly=False)

    @api.depends('priest')
    def _compute_priest_ar(self):
        _fill_arabic(self, 'priest')

    issue_date = fields.Date('تاريخ التحرير', required=True, default=fields.Date.today)
    notes = fields.Text('ملاحظات', required=True, default='لا يوجد')

    @api.onchange('name')
    def _onchange_name_contact(self):
        return _autofill_from_contact(self, 'name', self._contact_sync_map.get('name', {}))

    @api.constrains('birth_date', 'death_date', 'funeral_date', 'issue_date')
    def _check_dates(self):
        for rec in self:
            _check_date_order(rec, [
                ('birth_date', 'death_date'),
                ('death_date', 'funeral_date'),
                ('funeral_date', 'issue_date'),
            ])
            _check_not_future(rec)