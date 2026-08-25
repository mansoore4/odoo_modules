{
    'name': 'Internal Stock Transfer Approval',
    'version': '19.0.1.1.0',
    'summary': 'Internal warehouse transfer approval workflow',
    'category': 'Inventory/Inventory',
    'author': 'AGM Info Solutions',
    'depends': ['stock', 'mail'],
    'data': [
        'security/ir.model.access.csv',
        'wizard/stock_picking_reject_wizard_views.xml',
        'views/transfer_approval_config_views.xml',
        'views/stock_picking_views.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}