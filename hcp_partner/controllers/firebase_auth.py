# -*- coding: utf-8 -*-
"""
firebase_auth.py
-----------------
Server-side verification of Firebase Phone-Auth ID tokens
(project home-care-plus-cb170), used by password_reset() to confirm the
caller actually owns the phone number on the account before letting them
set a new password. Mirrors the pattern already used by the customer-app
Node backend (admin.auth().verifyIdToken).

Requires the `firebase-admin` pip package on the Odoo server, and a
service-account JSON stored in the `hcp.firebase_service_account_json`
system parameter (Settings → Technical → System Parameters).
"""
import logging

from odoo.http import request

_logger = logging.getLogger(__name__)

_firebase_app = None


def _get_firebase_app():
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    import json as _json
    import firebase_admin
    from firebase_admin import credentials

    sa_json = request.env['ir.config_parameter'].sudo().get_param(
        'hcp.firebase_service_account_json', ''
    )
    if not sa_json:
        raise RuntimeError(
            'Firebase service account not configured — set '
            'hcp.firebase_service_account_json in System Parameters.'
        )

    cred = credentials.Certificate(_json.loads(sa_json))
    _firebase_app = firebase_admin.initialize_app(cred)
    return _firebase_app


def verify_firebase_token(id_token):
    """
    Verify a Firebase Phone-Auth ID token and return its decoded claims
    (includes 'phone_number'). Raises on missing/invalid/expired token,
    or if firebase_admin / the service account isn't configured.
    """
    from firebase_admin import auth as firebase_auth_sdk

    _get_firebase_app()
    return firebase_auth_sdk.verify_id_token(id_token)
