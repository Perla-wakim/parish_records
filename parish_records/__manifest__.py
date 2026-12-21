{
    'name': 'سجلات الرعية',
    'version': '20.0.3.14.0',
    'author': 'Perla Wakim',
    'license': 'LGPL-3',
    'depends': ['base', 'web', 'contacts', 'mail'],
    'data': [
        'data/sequences.xml',
        'data/places.xml',
        'data/lang.xml',
        'security/groups.xml',
        'security/ir.access.csv',
        'views/res_partner_views.xml',
        'report/reports.xml',
        'views/views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'parish_records/static/src/scss/parish.scss',
            'parish_records/static/src/js/parish_list.js',
            'parish_records/static/src/xml/parish_list.xml',
        ],
    },
    'application': True,
}