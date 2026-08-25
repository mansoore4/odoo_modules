# -*- coding: utf-8 -*-
{
    'name': 'Home Care Plus — Partner App',
    'version': '19.0.8.0.6',
    'summary': 'Partner App direct Odoo integration — Company & Worker roles',
    'author': 'Home Care Plus',
    'category': 'Services',
    'license': 'LGPL-3',
    'depends': [
        'hcp_v3',       # reuses hcp.booking, hcp.category, hcp.technician
        'base',
        'mail',
        'hr',
        'account',
        'web',
    ],
    'data': [
        'security/hcp_partner_security.xml',
        'security/ir.model.access.csv',
        'data/hcp_partner_sequence.xml',
        'data/hcp_company_mail_templates.xml',
        'views/hcp_company_views.xml',
        'views/hcp_worker_views.xml',
        'views/hcp_dispatch_views.xml',
        'views/hcp_settlement_views.xml',
        'views/hcp_work_history_views.xml',
        'views/hcp_partner_menu.xml',
    ],
    'external_dependencies': {
        # Verifies Firebase Phone-Auth ID tokens on password reset — see
        # controllers/firebase_auth.py. Requires `pip install firebase-admin`
        # and hcp.firebase_service_account_json set in System Parameters.
        'python': ['firebase_admin'],
    },
    'installable': True,
    'application': False,
    'auto_install': False,
}
