from odoo import http, fields
from odoo.http import request
from odoo.exceptions import AccessError, ValidationError
import json
import hashlib
from odoo.http import Response
import ast
import logging
_logger = logging.getLogger(__name__)

DENIED_MODELS_PREFIX = (
    "ir.",
    "base.",
    "res.users",
    "res.groups",
    "mail.message",
    "bus.",
)

class ApiExplorerController(http.Controller):

    def _check_model(self, model, operation):
        """
        Validate model access and block restricted models.
        operation: read | create | write | unlink
        """
        for prefix in DENIED_MODELS_PREFIX:
            if model.startswith(prefix):
                raise AccessError(f"Access to model '{model}' is denied.")

        if model not in request.env:
            raise ValidationError(f"Model '{model}' does not exist.")

        model_obj = request.env[model]
        return model_obj
    
    def _add_rate_headers(self, response):
        """Attach X-RateLimit-* headers to a Response object."""
        for k, v in getattr(request, "_rate_limit_headers", {}).items():
            response.headers[k] = v
        return response

    def _check_api_key(self):
        api_key = request.httprequest.headers.get("X-API-KEY")

        if not api_key:
            raise AccessError("Missing API key")

        api_key = api_key.strip()
        token = request.env["api.token"].sudo().search([
            ("token_hash", "=", api_key),
            ("active", "=", True),
        ], limit=1)

        if not token:
            raise AccessError("Invalid API key")

        if token.expires_at and token.expires_at < fields.Datetime.now():
            raise AccessError("API key expired")

        if not token.user_id:
            raise AccessError("Token has no user assigned")

        if token.rate_limit > 0:
            allowed, remaining, reset_in = (
                request.env["api.rate.limit"]
                .sudo()
                .check_and_increment(
                    token_id=token.id,
                    limit=token.rate_limit,
                    window_seconds=token.rate_limit_window,
                )
            )
            if not allowed:
                raise AccessError(
                    f"Rate limit exceeded. Try again in {reset_in} seconds."
                )
            request._rate_limit_headers = {
                "X-RateLimit-Limit":     str(token.rate_limit),
                "X-RateLimit-Remaining": str(remaining),
                "X-RateLimit-Reset":     str(reset_in),
            }
        else:
            request._rate_limit_headers = {}

        request.update_env(user=token.user_id.id)

        token.sudo().write({
            "last_used": fields.Datetime.now()
        })

        return token
    def _normalize_domain(self, domain):
        """Recursively convert tuples to lists so domain is JSON-serialisable."""
        if isinstance(domain, (list, tuple)):
            return [self._normalize_domain(item) for item in domain]
        return domain

    def _safe_search_read(self, model, domain, limit, offset, fields_list=None):
        """
        Fetch only stored, non-computed fields to avoid broken compute methods
        in third-party modules (e.g. compute methods that incorrectly call
        ensure_one() on a multi-record set).

        If fields_list is provided, it is used as-is (caller's responsibility).
        Otherwise, only safe stored non-computed fields are selected.
        """
        model_obj = request.env[model]

        if fields_list:
            safe_fields = fields_list
        else:
            all_fields = model_obj.fields_get()
            safe_fields = [
                name for name, attrs in all_fields.items()
                if not attrs.get("compute")   
                and not attrs.get("related")  
                and attrs.get("store", True) 
            ]
            
            if "id" not in safe_fields:
                safe_fields.append("id")

        return model_obj.search_read(
            domain=domain,
            fields=safe_fields,
            limit=limit,
            offset=offset,
        )


    @http.route("/api_explorer/models", type="json", auth="user")
    def get_models(self):
        models = request.env["ir.model"].search([])
        result = []

        for m in models:
            try:
                request.env[m.model].check_access_rights("read")
                result.append({
                    "model": m.model,
                    "name": m.name,
                })
            except AccessError:
                continue

        return result

    @http.route("/api_explorer/get", type="json", auth="user")
    def get_records(self, model, domain=None, page=1, page_size=100):
        """
        Fetch records with pagination support.
        - domain: JSON list (string or list)
        - page: int (default 1)
        - page_size: int (default 100, max 1000)
        """
        self._check_model(model, "read")

        if not domain:
            domain = []
        elif isinstance(domain, str):
            try:
                domain = json.loads(domain)
            except json.JSONDecodeError:
                try:
                    import ast
                    domain = ast.literal_eval(domain)
                    domain = self._normalize_domain(domain)
                except Exception:
                    raise ValidationError(
                        "Invalid domain format. Use JSON format like "
                        '[["name", "=", "Test"]]'
                    )

        if not isinstance(domain, list):
            raise ValidationError("Domain must be a list")

        try:
            page = int(page) if page else 1
            page_size = int(page_size) if page_size else 100
        except ValueError:
            raise ValidationError("Page and page_size must be integers")

        if page < 1:
            page = 1

        if page_size < 1:
            raise ValidationError("Page size must be greater than 0")

        if page_size > 1000:
            raise ValidationError("Page size cannot exceed 1000 (API protection)")

        offset = (page - 1) * page_size
        total_count = request.env[model].search_count(domain)

        try:
            records = request.env[model].search_read(
                domain=domain,
                limit=page_size,
                offset=offset,
            )
        except Exception as e:
            _logger.warning(
                "search_read failed for model '%s', falling back to safe fields. Error: %s",
                model, str(e)
            )
            records = self._safe_search_read(model, domain, page_size, offset)

        total_pages = (total_count + page_size - 1) // page_size

        return {
            "model": model,
            "domain": domain,
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_previous": page > 1,
            "count": len(records),
            "records": records,
        }

    @http.route("/api_explorer/fields", type="json", auth="user")
    def get_fields(self, model):
        """Return only fields that are required in the Odoo form view"""
        self._check_model(model, "create")

        model_obj = request.env[model]
        fields_data = model_obj.fields_get()

        try:
            defaults = model_obj.default_get(list(fields_data.keys()))
        except Exception:
            defaults = {}

        ui_required = set()
        try:
            view_info = model_obj.get_views([[False, "form"]])
            for source in view_info.get("models", {}).values():
                for fname, finfo in source.items():
                    if finfo.get("required"):
                        ui_required.add(fname)
        except Exception as e:
            _logger.warning("get_views failed for '%s': %s", model, str(e))

        try:
            views = request.env["ir.ui.view"].sudo().search([
                ("model", "=", model),
                ("type", "=", "form"),
                ("active", "=", True),
                ("mode", "=", "primary"),
            ], order="priority asc")

            import xml.etree.ElementTree as ET

            for view in views:
                try:
                    arch = view.get_combined_arch()
                    tree = ET.fromstring(arch)
                    for field_node in tree.iter("field"):
                        fname = field_node.get("name")
                        if not fname:
                            continue
                        required_attr = field_node.get("required")
                        if required_attr and required_attr not in ("0", "False", "false"):
                            ui_required.add(fname)
                except Exception:
                    continue

        except Exception as e:
            _logger.warning("View XML parse failed for '%s': %s", model, str(e))

        orm_required = {
            name for name, field in fields_data.items()
            if field.get("required") and not field.get("readonly")
            and not (field.get("compute") and not field.get("store"))
        }

        all_required = ui_required | orm_required

        _logger.info(
            "Required fields for model '%s': ui=%s orm=%s",
            model, ui_required, orm_required
        )

        SKIP_FIELDS = {
            "id", "__last_update", "write_date", "write_uid",
            "create_date", "create_uid", "display_name",
            "sale_warn", "invoice_warn", "picking_warn",
            "sale_warn_msg", "invoice_warn_msg", "picking_warn_msg",
        }

        schema = {}
        for name in all_required:
            if name in SKIP_FIELDS:
                continue

            field = fields_data.get(name)
            if not field:
                continue

            if field.get("readonly"):
                continue

            if field.get("compute") and not field.get("store"):
                continue

            field_type = field.get("type")
            if field_type == "one2many":
                continue

            has_default = name in defaults and defaults[name] not in (None, False, "")

            field_info = {
                "string":        field.get("string", name),
                "type":          field_type,
                "required":      True,
                "readonly":      False,
                "has_default":   has_default,
                "default_value": str(defaults[name]) if has_default else None,
            }

            if field_type in ("many2one", "many2many"):
                field_info["relation"] = field.get("relation", "")

            if field_type == "selection":
                field_info["selection_values"] = {
                    k: v for k, v in field.get("selection", [])
                }

            schema[name] = field_info

        return schema

    @http.route("/api_explorer/create", type="json", auth="user")
    def create_record(self, model, values):
        """Create a new record with validation and error handling"""
        try:
            self._check_model(model, "create")
        except Exception as e:
            return {"error": f"Model '{model}' is not valid or cannot be created. Error: {str(e)}"}

        try:
            model_obj = request.env[model]

            required_fields = [
                field for field, attrs in model_obj.fields_get().items()
                if attrs.get('required')
            ]
            missing_fields = [field for field in required_fields if field not in values]

            if missing_fields:
                return {"error": f"Missing required fields: {', '.join(missing_fields)}"}

            record = model_obj.create(values)

            return {
                "id": record.id,
                "display_name": record.display_name,
            }

        except Exception as e:
            return {"error": str(e)}

    @http.route("/api_explorer/update", type="json", auth="user")
    def update_record(self, model, record_id, values):
        try:
            self._check_model(model, "write")

            record = request.env[model].browse(record_id)
            if not record.exists():
                return {"error": "Record not found"}

            record.write(values)
            return {
                "status": "updated",
                "id": record.id,
                "display_name": record.display_name,
            }

        except Exception as e:
            return {"error": str(e)}

    @http.route("/api_explorer/delete", type="json", auth="user")
    def delete_record(self, model, record_id):
        try:
            self._check_model(model, "unlink")

            record = request.env[model].browse(record_id)
            if not record.exists():
                return {"error": "Record not found"}

            record.unlink()
            return {
                "status": "deleted",
                "id": record_id,
            }

        except Exception as e:
            return {"error": str(e)}

   
    @http.route("/api/v1/<string:model>", type="http", auth="none", methods=["GET"], csrf=False)
    def rest_get(self, model, **params):
        """
        REST GET endpoint with pagination and optional field selection.

        Query params:
          - domain      : JSON domain list, e.g. [["active","=",true]]
          - page        : page number (default 1)
          - page_size   : records per page (default 100, max 1000)
          - fields      : comma-separated field names to return,
                          e.g. fields=id,name,list_price
                          Omit to return all safe fields.
        """
        try:
            self._check_api_key()
            self._check_model(model, "read")

            raw_domain = params.get("domain", "[]")
            try:
                domain = json.loads(raw_domain)
            except json.JSONDecodeError:
                try:
                    domain = ast.literal_eval(raw_domain)
                    domain = self._normalize_domain(domain)
                except Exception:
                    body = json.dumps({"status": "error", "message": "Invalid domain format"}, default=str)
                    return Response(body, status=400, content_type="application/json")

            page = int(params.get("page", 1))
            page_size = int(params.get("page_size", 100))

            if page < 1:
                page = 1
            if page_size < 1 or page_size > 1000:
                page_size = 100

            offset = (page - 1) * page_size

            requested_fields = params.get("fields")
            fields_list = (
                [f.strip() for f in requested_fields.split(",") if f.strip()]
                if requested_fields else None
            )

            total_count = request.env[model].search_count(domain)

            try:
                records = request.env[model].search_read(
                    domain=domain,
                    fields=fields_list,   
                    limit=page_size,
                    offset=offset,
                )
            except Exception as e:
                _logger.warning(
                    "search_read failed for model '%s' (fields=%s), "
                    "falling back to safe fields. Error: %s",
                    model, fields_list, str(e)
                )
                records = self._safe_search_read(
                    model, domain, page_size, offset, fields_list=fields_list
                )

            total_pages = (total_count + page_size - 1) // page_size

            body = json.dumps({
                "model": model,
                "page": page,
                "page_size": page_size,
                "total_records": total_count,
                "total_pages": total_pages,
                "has_next": page < total_pages,
                "has_previous": page > 1,
                "records": records,
            }, default=str)

            return Response(body, status=200, content_type="application/json")

        except (AccessError, ValidationError) as e:
            body = json.dumps({"status": "error", "message": str(e)}, default=str)
            return Response(body, status=403, content_type="application/json")

        except Exception as e:
            _logger.exception("Unexpected error in rest_get for model '%s'", model)
            body = json.dumps({"status": "error", "message": str(e)}, default=str)
            return Response(body, status=500, content_type="application/json")

    @http.route("/api/v1/<string:model>", type="http", auth="none", methods=["POST"], csrf=False)
    def rest_post(self, model, **params):
        """Create a new record via REST API"""
        try:
            self._check_api_key()
            self._check_model(model, "create")

            try:
                data = json.loads(request.httprequest.data.decode('utf-8'))
            except json.JSONDecodeError as e:
                body = json.dumps({"status": "error", "message": f"Invalid JSON: {str(e)}"}, default=str)
                return Response(body, status=400, content_type="application/json")

            record = request.env[model].create(data)

            body = json.dumps({
                "status": "success",
                "id": record.id,
                "display_name": record.display_name,
            }, default=str)
            return Response(body, status=201, content_type="application/json")

        except (AccessError, ValidationError) as e:
            body = json.dumps({"status": "error", "message": str(e)}, default=str)
            return Response(body, status=403, content_type="application/json")

        except Exception as e:
            body = json.dumps({"status": "error", "message": str(e)}, default=str)
            return Response(body, status=400, content_type="application/json")

    @http.route("/api/v1/<string:model>/<int:record_id>", type="http", auth="none", methods=["PUT"], csrf=False)
    def rest_put(self, model, record_id, **params):
        """Update an existing record via REST API"""
        try:
            self._check_api_key()
            model_obj = self._check_model(model, "write")

            try:
                data = json.loads(request.httprequest.data.decode('utf-8'))
            except json.JSONDecodeError as e:
                return Response(
                    json.dumps({"status": "error", "message": f"Invalid JSON: {str(e)}"}),
                    status=400, content_type="application/json"
                )

            record = model_obj.browse(record_id)

            if not record.exists():
                return Response(
                    json.dumps({"status": "error", "message": f"Record with ID {record_id} not found"}),
                    status=404, content_type="application/json"
                )

            clean_data = {
                k: v for k, v in data.items()
                if v not in [None, False, "", []]
            }

            if not clean_data:
                return Response(
                    json.dumps({"status": "error", "message": "No valid fields to update"}),
                    status=400, content_type="application/json"
                )

            fields_info = model_obj.fields_get()

            for field_name, value in clean_data.items():
                if field_name not in fields_info:
                    return Response(
                        json.dumps({
                            "status": "error",
                            "message": f"Field '{field_name}' does not exist on model '{model}'"
                        }),
                        status=400, content_type="application/json"
                    )

                field_type = fields_info[field_name].get("type")

                if field_type == "many2one":
                    if not isinstance(value, int):
                        return Response(
                            json.dumps({
                                "status": "error",
                                "message": f"Field '{field_name}' must be an integer (ID)"
                            }),
                            status=400, content_type="application/json"
                        )

            for field_name, attrs in fields_info.items():
                if attrs.get("required"):
                    if field_name in data and not data[field_name]:
                        return Response(
                            json.dumps({
                                "status": "error",
                                "message": f"'{field_name}' is required and cannot be empty"
                            }),
                            status=400, content_type="application/json"
                        )

            record.write(clean_data)

            return Response(
                json.dumps({
                    "status": "success",
                    "id": record.id,
                    "display_name": record.display_name,
                }),
                status=200,
                content_type="application/json"
            )

        except (AccessError, ValidationError) as e:
            return Response(
                json.dumps({
                    "status": "error",
                    "message": str(e)
                }),
                status=403,
                content_type="application/json"
            )

        except Exception as e:
            _logger.exception("Error in rest_put")
            return Response(
                json.dumps({
                    "status": "error",
                    "message": str(e)
                }),
                status=400,
                content_type="application/json"
            )

    @http.route("/api/v1/<string:model>/<int:record_id>", type="http", auth="none", methods=["DELETE"], csrf=False)
    def rest_delete(self, model, record_id, **params):
        """Delete a record via REST API"""
        try:
            self._check_api_key()
            self._check_model(model, "unlink")

            record = request.env[model].browse(record_id)

            if not record.exists():
                body = json.dumps({"status": "error", "message": f"Record with ID {record_id} not found"}, default=str)
                return Response(body, status=404, content_type="application/json")

            record.unlink()

            body = json.dumps({
                "status": "success",
                "message": f"Record {record_id} deleted successfully",
            }, default=str)
            return Response(body, status=200, content_type="application/json")

        except (AccessError, ValidationError) as e:
            body = json.dumps({"status": "error", "message": str(e)}, default=str)
            return Response(body, status=403, content_type="application/json")

        except Exception as e:
            body = json.dumps({"status": "error", "message": str(e)}, default=str)
            return Response(body, status=400, content_type="application/json")
        
    @http.route("/api_explorer/my_tokens", type="json", auth="user", methods=["POST"])
    def my_tokens(self, **kwargs):
        """Return active token names for the current user (never the raw key)."""
        tokens = request.env["api.token"].search([
            ("user_id", "=", request.env.uid),
            ("active", "=", True),
        ])
        return [{"id": t.id, "name": t.name} for t in tokens]