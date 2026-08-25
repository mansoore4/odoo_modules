# -*- coding: utf-8 -*-
"""
partner_company.py
------------------
GET  /api/partner/company/profile
GET  /api/partner/company/dashboard
GET  /api/partner/company/financials
GET  /api/partner/company/workers
POST /api/partner/company/workers
GET  /api/partner/company/workers/<id>
PATCH /api/partner/company/workers/<id>/status
GET  /api/partner/company/settlements
PATCH /api/partner/company/documents
"""
from odoo import http
from odoo.http import request
from .partner_base import ok, err, body, json_resp, require_company, relink_attachment
from .partner_worker import _resolve_category_ids
import logging

_logger = logging.getLogger(__name__)


class HcpPartnerCompanyController(http.Controller):

    # ── GET /api/partner/company/profile ──────────────────────────────────────
    @http.route('/api/partner/company/profile', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_company
    def get_profile(self, **kw):
        company = request.env['res.partner'].sudo().browse(request.partner_id)
        if not company.exists():
            return json_resp(err('Company not found', 404), status=404)
        return json_resp(ok({'company': company.to_partner_dict()}))

    # ── GET /api/partner/company/dashboard ────────────────────────────────────
    @http.route('/api/partner/company/dashboard', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_company
    def get_dashboard(self, **kw):
        company = request.env['res.partner'].sudo().browse(request.partner_id)
        workers = request.env['hcp.worker'].sudo().search([
            ('company_id', '=', request.partner_id)
        ])
        active_workers = workers.filtered(
            lambda w: w.is_active and w.availability != 'off_duty'
        )
        ongoing = request.env['hcp.booking'].sudo().search_count([
            ('accepted_worker_id', 'in', workers.ids),
            ('partner_status', 'in', ['ready_to_start', 'on_the_way',
                                       'reached', 'service_started']),
            ('status', '!=', 'cancelled'),
        ])
        completed = request.env['hcp.booking'].sudo().search_count([
            ('accepted_worker_id', 'in', workers.ids),
            ('partner_status', '=', 'closed'),
        ])
        return json_resp(ok({
            'dashboard': {
                'totalWorkers': len(workers),
                'activeWorkers': len(active_workers),
                'ongoingServices': ongoing,
                'completedServices': completed,
            }
        }))

    # ── GET /api/partner/company/financials ───────────────────────────────────
    @http.route('/api/partner/company/financials', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_company
    def get_financials(self, **kw):
        company = request.env['res.partner'].sudo().browse(request.partner_id)
        if not company.exists():
            return json_resp(err('Company not found', 404), status=404)
        return json_resp(ok({'financials': company.get_financials()}))

    # ── GET /api/partner/company/workers ──────────────────────────────────────
    @http.route('/api/partner/company/workers', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_company
    def list_workers(self, **kw):
        workers = request.env['hcp.worker'].sudo().search([
            ('company_id', '=', request.partner_id)
        ], order='name asc')
        return json_resp(ok({'workers': [w.to_dict() for w in workers]}))

    # ── POST /api/partner/company/workers ─────────────────────────────────────
    @http.route('/api/partner/company/workers', type='json', auth='none',
                methods=['POST'], csrf=False, cors='*')
    @require_company
    def create_worker(self, **kw):
        data = body()
        required = ('name', 'phone')
        missing = [f for f in required if not data.get(f)]
        if missing:
            return err(f'Missing: {", ".join(missing)}')

        # Generate initial password
        raw_password = request.env['hcp.worker']._generate_password()

        # auth='none' routes carry no user (env.uid is None even after .sudo()),
        # so odoo_company_id's default (self.env.company) resolves to nothing —
        # bind to the admin user so the required odoo_company_id gets a real value.
        admin = request.env.ref('base.user_admin')
        worker = request.env['hcp.worker'].sudo().with_user(admin).create({
            'name': data['name'],
            'phone': data['phone'],
            'email': data.get('email') or False,
            'company_id': request.partner_id,
            # item 4.7: accept both numeric IDs and string codes
            'service_category_ids': [(6, 0, _resolve_category_ids(
                request.env,
                data.get('serviceCategoryIds', []),
                data.get('serviceCategoryCodes', []),
            ))],
            'iqama_number':     data.get('iqamaNumber') or False,
            'iqama_expiry':     data.get('iqamaExpiry') or False,
            'iqama_copy_url':   data.get('iqamaCopyUrl') or False,
            'passport_number':  data.get('passportNumber') or False,
            'passport_expiry':  data.get('passportExpiry') or False,
            'passport_copy_url': data.get('passportCopyUrl') or False,
            'profile_photo_url': data.get('profilePhotoUrl') or False,
            # B2: Personal & employment fields
            'date_of_birth':    data.get('dateOfBirth') or False,
            'nationality':      data.get('nationality') or False,
            'address':          data.get('address') or False,
            'services_offered': data.get('servicesOffered') or False,
            'experience_years': int(data.get('experienceYears') or 0),
            'joining_date':     data.get('joiningDate') or False,
            'is_active': True,
            'availability': 'available',
        })
        worker.set_password(raw_password)

        return ok({
            'worker': worker.to_dict(),
            'credentials': {
                'workerId': worker.worker_id_seq,
                'password': raw_password,
            },
        })

    # ── GET /api/partner/company/workers/<id> ─────────────────────────────────
    @http.route('/api/partner/company/workers/<int:worker_id>', type='http',
                auth='none', methods=['GET'], csrf=False, cors='*')
    @require_company
    def get_worker(self, worker_id, **kw):
        worker = request.env['hcp.worker'].sudo().browse(worker_id)
        if not worker.exists() or worker.company_id.id != request.partner_id:
            return json_resp(err('Worker not found', 404), status=404)
        return json_resp(ok({'worker': worker.to_dict()}))

    # ── PATCH /api/partner/company/workers/<id>/status ────────────────────────
    @http.route('/api/partner/company/workers/<int:worker_id>/status', type='json',
                auth='none', methods=['PATCH'], csrf=False, cors='*')
    @require_company
    def update_worker_status(self, worker_id, **kw):
        data = body()
        is_active = data.get('isActive')
        if is_active is None:
            return err('isActive is required')

        worker = request.env['hcp.worker'].sudo().browse(worker_id)
        if not worker.exists() or worker.company_id.id != request.partner_id:
            return err('Worker not found', 404)

        worker.write({'is_active': bool(is_active)})
        return ok({'worker': worker.to_dict()})

    # ── GET /api/partner/company/settlements ──────────────────────────────────
    @http.route('/api/partner/company/settlements', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_company
    def list_settlements(self, **kw):
        settlements = request.env['hcp.settlement'].sudo().search([
            ('company_id', '=', request.partner_id)
        ], order='period_end desc', limit=24)
        return json_resp(ok({'settlements': [s.to_dict() for s in settlements]}))

    # ── GET /api/partner/company/bookings ─────────────────────────────────────
    @http.route('/api/partner/company/bookings', type='http', auth='none',
                methods=['GET'], csrf=False, cors='*')
    @require_company
    def list_bookings(self, **kw):
        """Company sees all bookings assigned to their workers (read-only)."""
        params  = request.httprequest.args
        page    = int(params.get('page', 1))
        limit   = int(params.get('limit', 20))
        status  = params.get('status')

        workers = request.env['hcp.worker'].sudo().search([
            ('company_id', '=', request.partner_id)
        ])
        domain = [('accepted_worker_id', 'in', workers.ids)]
        if status:
            domain.append(('partner_status', '=', status))

        Booking = request.env['hcp.booking'].sudo()
        total   = Booking.search_count(domain)
        bookings = Booking.search(domain, order='create_date desc',
                                  limit=limit, offset=(page - 1) * limit)
        return json_resp(ok({
            'bookings': [b.to_partner_dict() for b in bookings],
            'pagination': {'page': page, 'limit': limit, 'total': total},
        }))

    # ── 1.1: PATCH /api/partner/company/workers/<id> — update worker ──────────
    @http.route('/api/partner/company/workers/<int:worker_id>', type='json',
                auth='none', methods=['PATCH'], csrf=False, cors='*')
    @require_company
    def update_worker(self, worker_id, **kw):
        data = body()
        worker = request.env['hcp.worker'].sudo().browse(worker_id)
        if not worker.exists() or worker.company_id.id != request.partner_id:
            return err('Worker not found', 404)

        vals = {}
        if 'name' in data:
            vals['name'] = data['name']
        if 'phone' in data:
            vals['phone'] = data['phone']
        if 'email' in data:
            vals['email'] = data.get('email') or False
        if 'profilePhotoUrl' in data:
            vals['profile_photo_url'] = data.get('profilePhotoUrl') or False
        if 'iqamaNumber' in data:
            vals['iqama_number'] = data.get('iqamaNumber') or False
        if 'iqamaExpiry' in data:
            vals['iqama_expiry'] = data.get('iqamaExpiry') or False
        if 'iqamaCopyUrl' in data:
            vals['iqama_copy_url'] = data.get('iqamaCopyUrl') or False
        if 'passportNumber' in data:
            vals['passport_number'] = data.get('passportNumber') or False
        if 'passportExpiry' in data:
            vals['passport_expiry'] = data.get('passportExpiry') or False
        if 'passportCopyUrl' in data:
            vals['passport_copy_url'] = data.get('passportCopyUrl') or False
        if 'profilePhotoUrl' in data:
            vals['profile_photo_url'] = data.get('profilePhotoUrl') or False
        # B2: Personal & employment fields
        if 'dateOfBirth' in data:
            vals['date_of_birth'] = data.get('dateOfBirth') or False
        if 'nationality' in data:
            vals['nationality'] = data.get('nationality') or False
        if 'address' in data:
            vals['address'] = data.get('address') or False
        if 'servicesOffered' in data:
            vals['services_offered'] = data.get('servicesOffered') or False
        if 'experienceYears' in data:
            vals['experience_years'] = int(data.get('experienceYears') or 0)
        if 'joiningDate' in data:
            vals['joining_date'] = data.get('joiningDate') or False

        # item 4.7: resolve categories by code OR numeric id
        if 'serviceCategoryIds' in data or 'serviceCategoryCodes' in data:
            cat_ids = _resolve_category_ids(
                request.env,
                data.get('serviceCategoryIds', []),
                data.get('serviceCategoryCodes', []),
            )
            vals['service_category_ids'] = [(6, 0, cat_ids)]

        if vals:
            worker.write(vals)

        return ok({'worker': worker.to_dict()})

    # ── PATCH /api/partner/company/documents — update/re-upload documents ─────
    @http.route('/api/partner/company/documents', type='json',
                auth='none', methods=['PATCH'], csrf=False, cors='*')
    @require_company
    def update_documents(self, **kw):
        """
        Registration-time upload (company_register) only ever writes these
        fields once, at signup — this lets an existing company replace a
        document afterwards. Each URL is obtained first from
        POST /api/partner/uploads, then passed here to persist it on the
        record and re-link the underlying attachment to this company so it
        shows up under the record's own Attachments in the backend.
        Body accepts any subset of: crUrl, vatUrl, nationalAddressUrl,
        ownerIdUrl, logoUrl.
        """
        data = body()
        company = request.env['res.partner'].sudo().browse(request.partner_id)
        if not company.exists():
            return err('Company not found', 404)

        field_map = {
            'crUrl':                'doc_cr_url',
            'vatUrl':               'doc_vat_url',
            'nationalAddressUrl':   'doc_national_addr_url',
            'ownerIdUrl':           'doc_owner_id_url',
            'logoUrl':              'doc_logo_url',
        }

        vals = {}
        for key, field_name in field_map.items():
            if key in data:
                url = data.get(key) or False
                vals[field_name] = url
                if url:
                    relink_attachment(request.env, url, 'res.partner', company.id)

        if vals:
            company.write(vals)

        return ok({'company': company.to_partner_dict()})

    # ── 1.2: DELETE /api/partner/company/workers/<id> ─────────────────────────
    @http.route('/api/partner/company/workers/<int:worker_id>', type='http',
                auth='none', methods=['DELETE'], csrf=False, cors='*')
    @require_company
    def delete_worker(self, worker_id, **kw):
        worker = request.env['hcp.worker'].sudo().browse(worker_id)
        if not worker.exists() or worker.company_id.id != request.partner_id:
            return json_resp(err('Worker not found', 404), status=404)
        if worker.availability == 'busy':
            return json_resp(err('Cannot delete a worker with an active job', 400), status=400)
        worker.unlink()
        return json_resp(ok({'message': 'Worker deleted'}))
