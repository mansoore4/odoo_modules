# -*- coding: utf-8 -*-
import json
import logging
import requests
import threading

from odoo import models, fields, api

_logger = logging.getLogger(__name__)


class HcpPartnerDevice(models.Model):
    """Expo push tokens for Partner App devices (Company + Worker roles)."""
    _name = 'hcp.partner.device'
    _description = 'HCP Partner App Device'
    _rec_name = 'expo_push_token'

    company_id = fields.Many2one('res.partner', string='Company', ondelete='cascade')
    odoo_company_id = fields.Many2one(
        'res.company', string='Operating Company', required=True, index=True,
        default=lambda self: self.env.company,
    )
    worker_id  = fields.Many2one('hcp.worker', string='Worker', ondelete='cascade')
    role       = fields.Selection([('company', 'Company'), ('worker', 'Worker')],
                                   required=True)
    expo_push_token = fields.Char(string='Expo Push Token', required=True, index=True)
    platform        = fields.Selection([('ios', 'iOS'), ('android', 'Android')],
                                        required=True)
    updated_at      = fields.Datetime(default=fields.Datetime.now)

    _sql_constraints = [
        ('token_unique', 'UNIQUE(expo_push_token)', 'Expo push token must be unique.'),
    ]

    def send_push(self, payload):
        """
        Send Expo push notification to this device.
        Uses Expo Push API (FCM v1 under the hood via Expo).
        Fire-and-forget in background thread.
        """
        token = self.expo_push_token
        if not token:
            return

        message = {
            'to': token,
            'title': payload.get('title', 'Home Care Plus'),
            'body': payload.get('body', ''),
            'data': payload.get('data', {}),
            'sound': 'default',
        }

        def _fire():
            try:
                resp = requests.post(
                    'https://exp.host/--/api/v2/push/send',
                    json=message,
                    headers={'Content-Type': 'application/json'},
                    timeout=10,
                )
                _logger.info('[Expo Push] → %s status=%s', token[:20], resp.status_code)
            except Exception as e:
                _logger.error('[Expo Push] Failed for %s: %s', token[:20], e)

        threading.Thread(target=_fire, daemon=True).start()


class HcpPartnerNotification(models.Model):
    """Notification records for the Partner App (role-scoped)."""
    _name = 'hcp.partner.notification'
    _description = 'HCP Partner Notification'
    _order = 'create_date desc'

    company_id = fields.Many2one('res.partner', string='Company', ondelete='cascade')
    odoo_company_id = fields.Many2one(
        'res.company', string='Operating Company', required=True, index=True,
        default=lambda self: self.env.company,
    )
    worker_id  = fields.Many2one('hcp.worker', string='Worker', ondelete='cascade')
    role       = fields.Selection([('company', 'Company'), ('worker', 'Worker')],
                                   required=True)

    notif_type = fields.Selection([
        ('new_request',          'New Request'),
        ('service_accepted',     'Service Accepted'),
        ('service_cancelled',    'Service Cancelled'),
        ('service_rescheduled',  'Service Rescheduled'),
        ('payment_credited',     'Payment Credited'),
        ('general',              'General'),
    ], string='Type', default='general', required=True)

    title   = fields.Char(required=True)
    message = fields.Text(required=True)
    is_read = fields.Boolean(default=False, index=True)
    data    = fields.Text(help='JSON extra data e.g. {"bookingId": "HC-240601"}')

    def to_dict(self):
        self.ensure_one()
        extra = {}
        try:
            extra = json.loads(self.data) if self.data else {}
        except Exception:
            pass
        return {
            'id': str(self.id),
            'type': self.notif_type,
            'title': self.title,
            'message': self.message,
            'timestamp': self.create_date.isoformat() if self.create_date else None,
            'isRead': self.is_read,
            'data': extra,
        }

    @api.model
    def create_for_worker(self, worker_id, notif_type, title, message, data=None):
        # Partner-API routes use auth='none', so env.uid is None and
        # odoo_company_id's default (self.env.company) resolves to nothing —
        # bind to the admin user so the required field gets a real value.
        # Wrapped so a notification failure can never roll back the caller's
        # lifecycle transition (same hardening as booking._create_invoice()).
        try:
            admin = self.env.ref('base.user_admin')
            return self.with_user(admin).create({
                'worker_id': worker_id,
                'role': 'worker',
                'notif_type': notif_type,
                'title': title,
                'message': message,
                'data': json.dumps(data) if data else False,
            })
        except Exception as e:
            _logger.error(
                '[HCP Notification] Failed to create worker notification '
                '(worker_id=%s, type=%s): %s', worker_id, notif_type, e
            )
            return self.browse()

    @api.model
    def create_for_company(self, company_id, notif_type, title, message, data=None):
        try:
            admin = self.env.ref('base.user_admin')
            return self.with_user(admin).create({
                'company_id': company_id,
                'role': 'company',
                'notif_type': notif_type,
                'title': title,
                'message': message,
                'data': json.dumps(data) if data else False,
            })
        except Exception as e:
            _logger.error(
                '[HCP Notification] Failed to create company notification '
                '(company_id=%s, type=%s): %s', company_id, notif_type, e
            )
            return self.browse()
