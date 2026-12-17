from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase

PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='


class TestArabic(TransactionCase):
    def _values(self):
        fields_ = self.env['parish.death']._fields.items()
        vals = {n: 'نص' for n, f in fields_ if f.required and f.type in ('char', 'text')}
        vals.update({n: '2026-01-01' for n, f in fields_ if f.required and f.type == 'date'})
        vals['signature'] = PNG
        return vals

    def test_arabic_only(self):
        record = self.env['parish.death'].create(self._values())
        with self.assertRaises(ValidationError):
            record.write({'name': 'John'})

    def test_user_access(self):
        def user(login):
            group = self.env.ref('parish_records.group_user')
            return self.env['res.users'].create({'name': login, 'login': login, 'group_ids': [(6, 0, [group.id])]})

        first, second = user('first'), user('second')
        Death = self.env['parish.death']
        record = Death.with_user(first).create(self._values())
        self.assertFalse(Death.with_user(second).search([('id', '=', record.id)]))
        with self.assertRaises(AccessError):
            record.with_user(first).unlink()