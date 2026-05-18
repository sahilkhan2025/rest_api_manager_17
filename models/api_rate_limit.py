from odoo import models, fields, api
import logging

_logger = logging.getLogger(__name__)

class ApiRateLimit(models.Model):
    _name = "api.rate.limit"
    _description = "API Rate Limit Tracker"
    _rec_name = "token_id"

    token_id = fields.Many2one(
        "api.token",
        string="Token",
        required=True,
        ondelete="cascade",   
    )
    window_start = fields.Datetime(
        string="Window Start",
        required=True,
        help="Start of the current 1-minute window",
    )
    request_count = fields.Integer(
        string="Request Count",
        default=0,
    )

    _sql_constraints = [
        ("token_unique", "UNIQUE(token_id)", "One rate limit record per token."),
    ]

    def check_and_increment(self, token_id, limit=60, window_seconds=60):
        now = fields.Datetime.now()
        self.env.cr.execute(
            """
            SELECT id, window_start, request_count
            FROM api_rate_limit
            WHERE token_id = %s
            FOR UPDATE NOWAIT
            """,
            (token_id,)
        )
        row = self.env.cr.fetchone()

        if not row:
            self.env.cr.execute(
                """
                INSERT INTO api_rate_limit (token_id, window_start, request_count,
                    create_date, write_date, create_uid, write_uid)
                VALUES (%s, %s, 1, %s, %s, %s, %s)
                """,
                (token_id, now, now, now,
                 self.env.uid or 1, self.env.uid or 1)
            )
            return True, limit - 1, window_seconds

        record_id, window_start, request_count = row

        elapsed = (now - window_start).total_seconds()

        if elapsed >= window_seconds:
            self.env.cr.execute(
                """
                UPDATE api_rate_limit
                SET window_start = %s, request_count = 1,
                    write_date = %s, write_uid = %s
                WHERE id = %s
                """,
                (now, now, self.env.uid or 1, record_id)
            )
            return True, limit - 1, window_seconds

        if request_count >= limit:
            reset_in = int(window_seconds - elapsed)
            _logger.warning(
                "Rate limit exceeded for token_id=%s (%d/%d). Resets in %ds",
                token_id, request_count, limit, reset_in
            )
            return False, 0, reset_in

        self.env.cr.execute(
            """
            UPDATE api_rate_limit
            SET request_count = request_count + 1,
                write_date = %s, write_uid = %s
            WHERE id = %s
            """,
            (now, self.env.uid or 1, record_id)
        )
        remaining = limit - (request_count + 1)
        reset_in = int(window_seconds - elapsed)
        return True, remaining, reset_in