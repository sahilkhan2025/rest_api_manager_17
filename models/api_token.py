import hashlib
import secrets
from odoo import models, fields, api
from odoo.exceptions import ValidationError


class ApiToken(models.Model):
    _name = "api.token"
    _description = "API Token"
    _order = "create_date desc"
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(string="Token Name",required=True,help="A friendly label for this token, e.g. 'Mobile App' or 'CI Pipeline'.",
    )
    user_id = fields.Many2one(
        "res.users",
        string="Assigned User",
        required=True,
        default=lambda self: self.env.user,
        help="Requests authenticated with this token will run as this user.",
    )
    token_hash = fields.Char(
        string="Token Hash",
        readonly=True,
        copy=False,
        help="SHA-256 hash of the raw token. The raw value is shown only once.",
    )
    plain_token = fields.Char(
        string="API Key",
        store=False,
        readonly=True,
        copy=False,
        help="Shown only immediately after generation. Copy it now!",
    )
    active = fields.Boolean(default=True, string="Active")
    expires_at = fields.Datetime(
        string="Expires At",
        help="Leave empty for a non-expiring token.",
    )
    last_used = fields.Datetime(string="Last Used", readonly=True)
    note = fields.Text(string="Notes")


    is_expired = fields.Boolean(
        string="Expired",
        compute="_compute_is_expired",
        store=False,
    )

    rate_limit = fields.Integer(
    string="Rate Limit (req/min)",
    default=60,
    help="Maximum API requests allowed per minute for this token. Set 0 to disable.",
)
    rate_limit_window = fields.Integer(
        string="Window (seconds)",
        default=60,
        help="Rolling time window in seconds.",
    )

    @api.depends("expires_at")
    def _compute_is_expired(self):
        now = fields.Datetime.now()
        for rec in self:
            rec.is_expired = bool(rec.expires_at and rec.expires_at < now)


    def action_generate_token(self):
        """Generate a new random token, store its hash, expose the plain value once."""
        for rec in self:
            raw = secrets.token_urlsafe(40)
            rec.token_hash = hashlib.sha256(raw.encode()).hexdigest()
            rec.plain_token = raw
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "New API Key Generated",
                "message": "Copy the key from the 'API Key' field — it will NOT be shown again.",
                "type": "warning",
                "sticky": True,
            },
        }

    def action_revoke(self):
        self.write({"active": False})

    def action_activate(self):
        self.write({"active": True})

    _sql_constraints = [
        ("token_hash_unique", "UNIQUE(token_hash)", "Token hash must be unique."),
    ]