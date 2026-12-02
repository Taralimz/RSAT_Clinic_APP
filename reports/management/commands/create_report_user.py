"""Create or update the read-only database user for Metabase (D11, D86).

The user may read the views in the reporting schema and nothing else. Views run
with their owner's rights, so the user needs no access to the tables behind them,
including client_pii.

    REPORT_DB_PASSWORD=... python manage.py create_report_user [--username rsat_report]
"""
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from psycopg import sql


def grant_report_access(username, password):
    role = sql.Identifier(username)
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [username])
        verb = "ALTER" if cursor.fetchone() else "CREATE"
        cursor.execute(
            sql.SQL(verb + " ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(
                role, sql.Literal(password)
            )
        )
        database = sql.Identifier(connection.settings_dict["NAME"])
        for statement in (
            "GRANT CONNECT ON DATABASE {db} TO {role}",
            "REVOKE ALL ON SCHEMA public FROM {role}",
            "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {role}",
            "GRANT USAGE ON SCHEMA reporting TO {role}",
            "GRANT SELECT ON ALL TABLES IN SCHEMA reporting TO {role}",
            "ALTER DEFAULT PRIVILEGES IN SCHEMA reporting GRANT SELECT ON TABLES TO {role}",
        ):
            cursor.execute(sql.SQL(statement).format(db=database, role=role))


class Command(BaseCommand):
    help = "Create or update the read-only reporting database user (views only, no PII)."

    def add_arguments(self, parser):
        parser.add_argument("--username", default="rsat_report")

    def handle(self, *args, username, **options):
        password = os.environ.get("REPORT_DB_PASSWORD", "")
        if len(password) < 16:
            raise CommandError("Set REPORT_DB_PASSWORD to at least 16 characters")
        grant_report_access(username, password)
        self.stdout.write(f"Report user {username} can read the reporting schema only.")
