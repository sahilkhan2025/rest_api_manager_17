{
    'name': 'REST API Manager',
    'version': '16.0.1.0.0',
    'category': 'Technical',
    'summary': 'Dynamic REST API framework with API Explorer, token authentication, and rate limiting',
    'description': """
            REST API Manager for Odoo 16

            Provides a secure and flexible REST API layer for all Odoo models.

            Main Features:
            --------------
            - Dynamic REST API (GET, POST, PUT, DELETE)
            - API Explorer CURL command generation
            - Token-based authentication
            - Configurable rate limiting
            - Pagination and filtering support
            - Safe field fetching to avoid compute issues
            - Model access protection
            """,
    'author': 'Techinfini Solutions Pvt. Ltd.',
    "maintainer": "Techinfini Solutions Pvt. Ltd.",
    "company" : "Techinfini Solutions Pvt. Ltd.",
    "contributor": "Nitin Upmanyu, Mayur Kukreja",
    'website': 'https://techinfini.in/lp/odoo-erp-development',
    "support": "https://www.techinfini.in/contact/",
    'depends': ['base','web','mail',],
    'data': [
        'security/ir.model.access.csv',
        'views/menu_views.xml',
        'views/api_token.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'rest_api_manager/static/src/js/template_view.js',
            'rest_api_manager/static/src/xml/template_view.xml',
            'rest_api_manager/static/src/scss/template_view.scss',
        ],
    },

    "license": "OPL-1",
    "installable": True,
    "application": False,
    "auto_install": False,
    'images': ['static/description/rest_api_gif.gif'],
}