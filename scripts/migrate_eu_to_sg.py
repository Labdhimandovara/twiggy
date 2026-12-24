"""Safely migrate existing EU-west-1 PostgreSQL data to Singapore (ap-southeast-1) without modifying EU."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")
load_dotenv(ROOT_DIR / ".env.sg")

TABLES_IN_ORDER = [
    "users",
    "user_profiles",
    "addresses",
    "restaurants",
    "dishes",
    "carts",
    "cart_items",
    "order_confirmations",
    "orders",
    "order_items",
    "order_status_events",
    "agent_conversations",
    "agent_messages",
    "operation_records",
]


def main() -> None:
    eu_url = os.environ.get("DATABASE_URL")
    sg_url = os.environ.get("SG_DATABASE_URL")
    if not eu_url or not sg_url:
        raise RuntimeError("Both DATABASE_URL and SG_DATABASE_URL must be configured.")
    if eu_url == sg_url:
        raise RuntimeError("Source and target URLs must be distinct.")

    eu_engine = create_engine(eu_url, pool_pre_ping=True)
    sg_engine = create_engine(sg_url, pool_pre_ping=True)

    eu_tables = set(inspect(eu_engine).get_table_names(schema="public"))
    sg_tables = set(inspect(sg_engine).get_table_names(schema="public"))

    report: dict[str, Any] = {"tables": {}, "rls": {}, "anon_grants": 0}

    with eu_engine.connect() as eu_conn, sg_engine.begin() as sg_conn:
        for table in TABLES_IN_ORDER:
            if table not in eu_tables:
                report["tables"][table] = {"status": "skipped_not_on_source", "eu": 0, "sg": 0}
                continue
            if table not in sg_tables:
                raise RuntimeError(f"Target table '{table}' missing in SG; run alembic upgrade head first.")

            rows = eu_conn.execute(text(f'SELECT * FROM "public"."{table}"')).mappings().all()
            if rows:
                cols = list(rows[0].keys())
                col_list = ", ".join(f'"{c}"' for c in cols)
                param_list = ", ".join(f":{c}" for c in cols)
                stmt = text(
                    f'INSERT INTO "public"."{table}" ({col_list}) VALUES ({param_list}) ON CONFLICT DO NOTHING'
                )
                payload = []
                for r in rows:
                    d = dict(r)
                    for k, v in d.items():
                        if isinstance(v, (dict, list)):
                            d[k] = json.dumps(v)
                    payload.append(d)
                sg_conn.execute(stmt, payload)

            eu_cnt = eu_conn.execute(text(f'SELECT count(*) FROM "public"."{table}"')).scalar_one()
            sg_cnt = sg_conn.execute(text(f'SELECT count(*) FROM "public"."{table}"')).scalar_one()
            report["tables"][table] = {"eu": int(eu_cnt), "sg": int(sg_cnt), "match": eu_cnt == sg_cnt}

        rls_rows = sg_conn.execute(
            text(
                "SELECT tablename, rowsecurity FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename = ANY(:tbls)"
            ),
            {"tbls": TABLES_IN_ORDER},
        ).all()
        for tname, rls_on in rls_rows:
            report["rls"][tname] = bool(rls_on)

        anon_grants = sg_conn.execute(
            text(
                "SELECT count(*) FROM information_schema.role_table_grants "
                "WHERE table_schema = 'public' AND grantee IN ('anon', 'authenticated')"
            )
        ).scalar_one()
        report["anon_grants"] = int(anon_grants)

    print(json.dumps(report, indent=2))
    mismatches = [t for t, info in report["tables"].items() if info.get("match") is False]
    rls_off = [t for t, on in report["rls"].items() if not on]
    if mismatches or rls_off or report["anon_grants"] > 0:
        print(f"Verification failed: mismatches={mismatches}, rls_off={rls_off}, anon_grants={report['anon_grants']}")
        sys.exit(1)


if __name__ == "__main__":
    main()
