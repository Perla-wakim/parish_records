from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase


class TestParishRecords(TransactionCase):
    def _partner(self, name='نسخة', gender=False, family_name=False):
        vals = {'name': name}
        if gender:
            vals['gender'] = gender
        if family_name:
            vals['family_name'] = family_name
        return self.env['res.partner'].create(vals)

    def _city(self):
        """A city from the city list (the only location list left)."""
        region = self.env['parish.region'].create({'name': 'منطقة اختبار'})
        return self.env['parish.city'].create({'name': 'مدينة اختبار', 'region_id': region.id})

    def _values(self):
        deceased = self._partner('متوفى', gender='female')
        father = self._partner('أب', gender='male', family_name='عائلة')
        mother = self._partner('أم', gender='female')
        priest = self._partner('كاهن', gender='male')
        city = self._city()
        today = fields.Date.today()
        day = lambda n: fields.Date.to_string(today - timedelta(days=n))
        return {
            'name': deceased.id,
            'father': father.id,
            'mother': mother.id,
            'priest': priest.id,
            'birth_city_id': city.id,
            'birth_date': day(20),
            'death_city_id': city.id,
            'death_date': day(10),
            'funeral_city_id': city.id,
            'funeral_date': day(9),
            'burial_city_id': city.id,
            'cause': 'نص',
            'sacraments': 'نص',
            'notes': 'نص',
            'issue_date': day(8),
        }

    def test_arabic_only_on_typed_fields(self):
        record = self.env['parish.death'].create(self._values())
        with self.assertRaises(ValidationError):
            record.write({'cause': 'John'})
        # A name taken from a contact is a relation, so the Arabic rule does not apply.
        latin = self._partner('John Doe')
        record.write({'name': latin.id})
        self.assertEqual(record.name, latin)

    def test_contact_autofill_relations(self):
        father = self._partner('الأب', gender='male')
        mother = self._partner('الأم', gender='female')
        city = self._city()
        child = self._partner('الابن', gender='male')
        child.write({
            'father_id': father.id,
            'mother_id': mother.id,
            'birth_city_id': city.id,
            'birth_date': fields.Date.today() - timedelta(days=20),
        })
        rec = self.env['parish.death'].new({'name': child.id})
        rec._onchange_name_contact()
        self.assertEqual(rec.father, father)
        self.assertEqual(rec.mother, mother)
        self.assertEqual(rec.birth_city_id, city)

    def test_duplicate_name_across_different_contacts_blocked(self):
        vals = self._values()
        # same visible name/family as father but a different contact
        vals['mother'] = self._partner('أب', gender='female', family_name='عائلة').id
        with self.assertRaises(ValidationError):
            self.env['parish.death'].create(vals)

    def test_ar_name_helper_prefers_arabic(self):
        vals = self._values()
        rec = self.env['parish.death'].create(vals)
        self.assertTrue(rec.ar_name(rec.name, 'name_ar'))
        self.assertNotIn('John', rec.ar_name(rec.name, 'name_ar'))

    def test_ar_date_uses_arabic_numerals(self):
        vals = self._values()
        rec = self.env['parish.death'].create(vals)
        out = rec.ar_date(rec.issue_date)
        self.assertTrue(out)
        # Arabic-Indic digits are Unicode digits, so check ASCII digits specifically.
        self.assertFalse(any('0' <= ch <= '9' for ch in out))
        self.assertTrue(any('\u0660' <= ch <= '\u0669' for ch in out))

    def test_deceased_contact_shows_merhoum(self):
        father = self._partner('أب', gender='male')
        father.is_deceased = True
        self.assertTrue(father._parish_certificate_name().startswith('مرحوم'))
        self.assertTrue(father._parish_arabic_name().startswith('مرحوم'))
        vals = self._values()
        vals['father'] = father.id
        rec = self.env['parish.death'].create(vals)
        self.assertTrue(rec.ar_name(rec.father).startswith('مرحوم'))

    def test_register_and_sect_stay_on_contacts(self):
        contact = self._partner('شخص', gender='male')
        city = self._city()
        contact.write({'register_city_id': city.id, 'register_no': '١٢٣', 'sect': 'كاثوليكي'})
        self.assertEqual(contact.register_city_id, city)
        self.assertEqual(contact.register_no, '١٢٣')
        self.assertEqual(contact.sect, 'كاثوليكي')
        baptism = self.env['parish.baptism'].new({})
        baptism.name = contact
        baptism._onchange_name_contact()
        self.assertEqual(baptism.register_city_id, city)
        self.assertEqual(baptism.register_no, '١٢٣')
        bride = self._partner('عروس', gender='female')
        bride.sect = 'كاثوليكي'
        marriage = self.env['parish.marriage'].new({})
        marriage.bride = bride
        marriage._onchange_bride_contact()
        self.assertFalse(marriage.bride_sect)

    def test_issue_date_defaults_to_today(self):
        for model in ('parish.baptism', 'parish.freestatus', 'parish.marriage', 'parish.death'):
            record = self.env[model].new({})
            self.assertEqual(record.issue_date, fields.Date.today())

    def test_weekday_is_generated_from_issue_date(self):
        rec = self.env['parish.baptism'].new({'issue_date': '2026-12-18'})
        rec._compute_weekday()
        self.assertEqual(rec.weekday, 'الجمعة')
        self.assertTrue(self.env['parish.baptism']._fields['weekday'].readonly)

    def test_parish_header_text_is_writable(self):
        vals = self._values()
        vals['parish_text'] = 'رعية اختبار'
        record = self.env['parish.death'].create(vals)
        self.assertEqual(record.parish_text, 'رعية اختبار')
        for model in ('parish.baptism', 'parish.freestatus', 'parish.marriage', 'parish.death'):
            self.assertIn('parish_text', self.env[model]._fields)

    def test_autofill_overwrites_when_contact_changes(self):
        father1 = self._partner('الأب الأول', gender='male')
        father2 = self._partner('الأب الثاني', gender='male')
        child1 = self._partner('الابن الأول', gender='male')
        child2 = self._partner('الابن الثاني', gender='male')
        child1.father_id = father1
        child2.father_id = father2
        rec = self.env['parish.death'].new({})
        rec.name = child1
        rec._onchange_name_contact()
        self.assertEqual(rec.father, father1)
        rec.name = child2
        rec._onchange_name_contact()
        self.assertEqual(rec.father, father2)

    def test_sequences_are_readonly_and_unique(self):
        first = self.env['parish.death'].create(self._values())
        second = self.env['parish.death'].create(self._values())
        self.assertTrue(first.issue_no.startswith('DEA-'))
        self.assertNotEqual(first.issue_no, second.issue_no)
        self.assertTrue(self.env['parish.death']._fields['issue_no'].readonly)

    def test_date_order_and_no_future(self):
        vals = self._values()
        vals['funeral_date'] = vals['birth_date']
        with self.assertRaises(ValidationError):
            self.env['parish.death'].create(vals)

        vals = self._values()
        vals['issue_date'] = fields.Date.to_string(fields.Date.today() + timedelta(days=1))
        with self.assertRaises(ValidationError):
            self.env['parish.death'].create(vals)

    def test_people_must_be_contacts(self):
        vals = self._values()
        vals['name'] = self.env['parish.region'].create({'name': 'منطقة غريبة'})
        with self.assertRaises(ValueError):
            self.env['parish.death'].create(vals)

    def test_distinct_people(self):
        vals = self._values()
        vals['father'] = vals['name']
        with self.assertRaises(ValidationError):
            self.env['parish.death'].create(vals)

    def test_gender_roles(self):
        vals = self._values()
        vals['father'] = self._partner('أب آخر', gender='female').id
        with self.assertRaises(ValidationError):
            self.env['parish.death'].create(vals)

    def test_family_name_rule_removed(self):
        vals = self._values()
        man = self._partner('رجل', gender='male', family_name='أ')
        father = self._partner('أب', gender='male', family_name='ب')
        vals['name'] = man.id
        vals['father'] = father.id
        record = self.env['parish.death'].create(vals)
        self.assertEqual(record.name, man)

    def test_latin_name_suggestion_and_dropdown(self):
        company = self.env['res.partner'].create({'name': 'Some Company', 'is_company': True})
        partner = self.env['res.partner'].create({
            'name': 'John', 'family_name': 'Doe', 'parent_id': company.id,
        })
        self.assertEqual(partner._parish_arabic_name(), 'جون دو')
        shown = partner.with_context(parish_certificate_name=True).display_name
        self.assertEqual(shown, 'John Doe')
        partner.arabic_name = 'جون دو'
        self.assertEqual(partner._parish_arabic_name(), 'جون دو')

    def test_arabic_name_field_is_filled_and_editable(self):
        vals = self._values()
        record = self.env['parish.death'].create(vals)
        self.assertTrue(record.father_ar)
        record.write({'father_ar': 'اسم آخر'})
        self.assertEqual(record.father_ar, 'اسم آخر')
        with self.assertRaises(ValidationError):
            record.write({'father_ar': 'John'})

    def test_church_list_is_removed(self):
        self.assertNotIn('parish.parish', self.env)
        self.assertNotIn('parish.place', self.env)
        for model in ('parish.baptism', 'parish.freestatus', 'parish.marriage', 'parish.death', 'res.partner'):
            for name, field in self.env[model]._fields.items():
                self.assertNotEqual(
                    getattr(field, 'comodel_name', None), 'parish.parish', '%s.%s' % (model, name))
        menu = self.env['ir.ui.menu'].sudo().search([('name', '=', 'الكنائس')])
        self.assertFalse(menu)

    def test_church_is_typed_and_cities_are_kept(self):
        city = self._city()
        today = fields.Date.today()
        record = self.env['parish.freestatus'].create({
            'city_id': city.id,
            'birth_date': fields.Date.to_string(today - timedelta(days=30)),
            'baptism_date': fields.Date.to_string(today - timedelta(days=20)),
        })
        model_fields = self.env['parish.freestatus']._fields
        self.assertEqual(model_fields['church_text'].type, 'char')
        self.assertEqual(model_fields['parish_servant'].type, 'char')
        record.write({'church_text': 'كنيسة مار الياس', 'parish_servant': 'الخور جورج'})
        self.assertEqual(record.church_text, 'كنيسة مار الياس')
        self.assertEqual(record.parish_servant, 'الخور جورج')
        with self.assertRaises(ValidationError):
            record.write({'church_text': 'St. George'})
        for model in ('parish.baptism', 'parish.freestatus', 'parish.marriage', 'parish.death'):
            model_fields = self.env[model]._fields
            self.assertEqual(model_fields['parish_text'].type, 'char')
            self.assertEqual(model_fields['city_id'].comodel_name, 'parish.city')

    def test_missing_contact_data_gives_clear_error(self):
        city = self._city()
        child = self._partner('الابن', gender='male')  # no father/mother/birth data
        today = fields.Date.today()
        with self.assertRaises(ValidationError):
            self.env['parish.baptism'].create({
                'name': child.id,
                'baptism_name': 'بالعماد',
                'city_id': city.id,
                'baptism_date': fields.Date.to_string(today - timedelta(days=20)),
            })


    def test_certificate_saves_with_city_only(self):
        # A paper no longer needs a church from a list: the city is enough.
        city = self._city()
        father = self._partner('الأب', gender='male')
        mother = self._partner('الأم', gender='female')
        child = self._partner('الابن', gender='male')
        today = fields.Date.today()
        child.write({
            'father_id': father.id,
            'mother_id': mother.id,
            'birth_city_id': city.id,
            'birth_date': today - timedelta(days=30),
            'register_city_id': city.id,
            'register_no': '١٢٣',
        })
        record = self.env['parish.baptism'].create({
            'name': child.id,
            'baptism_name': 'بالعماد',
            'city_id': city.id,
            'baptism_date': fields.Date.to_string(today - timedelta(days=20)),
        })
        self.assertEqual(record.city_id, city)
        self.assertFalse(record.parish_text)
        # contact-derived fields are filled server-side (readonly in the form)
        self.assertEqual(record.father, father)
        self.assertEqual(record.mother, mother)
        self.assertEqual(record.birth_city_id, city)
        self.assertEqual(record.birth_date, today - timedelta(days=30))
        self.assertEqual(record.register_city_id, city)
        self.assertEqual(record.register_no, '١٢٣')
        record.write({'parish_text': 'رعية مار الياس'})
        self.assertEqual(record.parish_text, 'رعية مار الياس')

    def test_user_access(self):
        group = self.env.ref('parish_records.group_user')

        def user(login):
            return self.env['res.users'].create({
                'name': login,
                'login': login,
                'group_ids': [(6, 0, [group.id])],
            })

        first, second = user('first'), user('second')
        Death = self.env['parish.death']
        record = Death.with_user(first).create(self._values())
        self.assertFalse(Death.with_user(second).search([('id', '=', record.id)]))
        with self.assertRaises(AccessError):
            record.with_user(first).unlink()