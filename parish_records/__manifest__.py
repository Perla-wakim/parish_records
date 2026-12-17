{
    'name': 'سجلات الرعية',
    'version': '20.0.1.5.0',
    'author': 'Perla Wakim',
    'license': 'LGPL-3',
    'depends': ['base', 'web'],
    'data': [
        'security/groups.xml',
        'security/ir.access.csv',
        'views/views.xml',
        'report/reports.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'parish_records/static/src/scss/parish.scss',
            'parish_records/static/src/js/signature.js',
        ],
    },
    'application': True,
}