from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase


class TestParishRecords(TransactionCase):
    def _partner(self, name='نسخة'):
        return self.env['res.partner'].create({'name': name})

    def _place(self, name='مكان'):
        return self.env['parish.place'].create({'name': name})

    def _values(self):
        person = self._partner()
        place = self._place()
        today = fields.Date.today()
        day = lambda n: fields.Date.to_string(today - timedelta(days=n))
        return {
            'name': person.id,
            'father': person.id,
            'mother': person.id,
            'priest': person.id,
            'birth_place': place.id,
            'birth_date': day(20),
            'death_place': place.id,
            'death_date': day(10),
            'funeral_place': place.id,
            'funeral_date': day(9),
            'burial_place': place.id,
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
        vals['name'] = self._place('مكان آخر')
        with self.assertRaises(ValueError):
            self.env['parish.death'].create(vals)

    def test_user_access(self):
        group = self.env.ref('parish_records.group_user')

        def user(login):
            return self.env['res.users'].create({
                'name': login,
                'login': login,
                'groups_id': [(6, 0, [group.id])],
            })

        first, second = user('first'), user('second')
        Death = self.env['parish.death']
        record = Death.with_user(first).create(self._values())
        self.assertFalse(Death.with_user(second).search([('id', '=', record.id)]))
        with self.assertRaises(AccessError):
            record.with_user(first).unlink()
