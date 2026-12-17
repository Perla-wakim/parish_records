{
    'name': 'سجلات الرعية',
    'version': '20.0.2.0.0',
    'author': 'Perla Wakim',
    'license': 'LGPL-3',
    'depends': ['base', 'web', 'contacts'],
    'data': [
        'data/sequences.xml',
        'security/groups.xml',
        'security/ir.access.csv',
        'views/views.xml',
        'report/reports.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'parish_records/static/src/scss/parish.scss',
        ],
    },
    'application': True,
}
