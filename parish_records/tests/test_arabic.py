from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase


class TestArabic(TransactionCase):
    def test_arabic_only(self):
        Death = self.env['parish.death']
        vals = {n: 'نص' for n, f in Death._fields.items() if f.required and f.type in ('char', 'text')}
        vals.update({n: '2026-01-01' for n, f in Death._fields.items() if f.required and f.type == 'date'})
        record = Death.create(vals)
        with self.assertRaises(ValidationError):
            record.write({'name': 'John'})

    def test_user_access(self):
        def user(login):
            return self.env['res.users'].create({'name': login, 'login': login, 'group_ids': [(6, 0, [self.env.ref('parish_records.group_user').id])]})
        first, second = user('first'), user('second')
        Death = self.env['parish.death']
        vals = {n: 'نص' for n, f in Death._fields.items() if f.required and f.type in ('char', 'text')}
        vals.update({n: '2026-01-01' for n, f in Death._fields.items() if f.required and f.type == 'date'})
        record = Death.with_user(first).create(vals)
        self.assertFalse(Death.with_user(second).search([('id', '=', record.id)]))
        with self.assertRaises(AccessError):
            record.with_user(first).unlink()
