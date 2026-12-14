"""
JTech Tally Bridge - BI tool integrations

Modules:
  - tableau  - Tableau connector (Hyper file export, Webhook)
  - grafana  - Grafana datasource (SimpleJson / PostgreSQL)
  - looker   - Looker connector (LookML export)

Power BI & Metabase already exist at integrations/powerbi/ and integrations/metabase/.
Tier-gated: integration_tableau, integration_grafana, integration_looker
"""

import os
import json
import csv
import sqlite3
from datetime import datetime, date
from typing import List, Dict, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


# ============================================================================
# TABLEAU CONNECTOR
# ============================================================================

class TableauConnector:
    """
    Tableau connector - exports data as Hyper or CSV files
    that Tableau can consume, and pushes to Tableau Server via REST API.

    Setup:
      1. Install tableauhyperapi (optional, for .hyper output)
         pip install tableauhyperapi
      2. Get Tableau Server credentials
      3. Set env:
         TABLEAU_SERVER_URL, TABLEAU_USERNAME, TABLEAU_PASSWORD,
         TABLEAU_SITE_NAME (default: Default), TABLEAU_PROJECT
    """

    def __init__(self):
        self.server_url = os.environ.get("TABLEAU_SERVER_URL")
        self.username = os.environ.get("TABLEAU_USERNAME")
        self.password = os.environ.get("TABLEAU_PASSWORD")
        self.site = os.environ.get("TABLEAU_SITE_NAME", "Default")
        self.project = os.environ.get("TABLEAU_PROJECT", "Default")

    @property
    def configured(self) -> bool:
        return bool(self.server_url and self.username and self.password)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "server": self.server_url,
            "setup_instructions": (
                "1. Get Tableau Server access\n"
                "2. Set env: TABLEAU_SERVER_URL, TABLEAU_USERNAME, "
                "TABLEAU_PASSWORD, TABLEAU_SITE_NAME, TABLEAU_PROJECT\n"
                "3. Optionally pip install tableauhyperapi for .hyper output"
            ),
        }

    def export_csv(self, data: List[dict], filepath: str) -> Dict:
        """Export data to CSV (Tableau can ingest CSV)."""

        if not data:
            return {"error": "No data to export"}

        keys = list(data[0].keys())
        try:
            with open(filepath, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=keys)
                writer.writeheader()
                writer.writerows(data)
            return {
                "status": "exported",
                "file": filepath,
                "rows": len(data),
                "columns": len(keys),
                "size_kb": round(os.path.getsize(filepath) / 1024, 2),
            }
        except Exception as exc:
            log.error("Tableau CSV export failed: %s", exc)
            return {"error": str(exc)}

    def export_hyper(self, data: List[dict], filepath: str,
                    table_name: str = "TallyData") -> Dict:
        """Export data to .hyper file (requires tableauhyperapi)."""

        try:
            from tableauhyperapi import (
                HyperProcess, Connection, CreateMode,
                TableDefinition, SqlType, Inserter, TableName,
            )
        except ImportError:
            # Fallback to CSV if hyperapi not installed
            log.info("tableauhyperapi not installed, exporting CSV instead")
            return self.export_csv(data, filepath.replace(".hyper", ".csv"))

        if not data:
            return {"error": "No data"}

        try:
            with HyperProcess(telemetry=False) as hyper:
                with Connection(hyper.endpoint, filepath, CreateMode.CREATE_AND_REPLACE) as conn:
                    # Infer schema from first row
                    first = data[0]
                    cols = []
                    for k, v in first.items():
                        if isinstance(v, int):
                            cols.append((k, SqlType.int()))
                        elif isinstance(v, float):
                            cols.append((k, SqlType.double()))
                        else:
                            cols.append((k, SqlType.text()))

                    table_def = TableDefinition(TableName(table_name))
                    for name, dtype in cols:
                        table_def.add_column(name, dtype)
                    conn.catalog.create_table(table_def)

                    with Inserter(conn, table_def) as inserter:
                        for row in data:
                            inserter.add_row([row.get(k) for k, _ in cols])
                        inserter.execute()

            return {
                "status": "exported",
                "file": filepath,
                "rows": len(data),
                "format": "hyper",
            }
        except Exception as exc:
            log.error("Tableau Hyper export failed: %s", exc)
            return {"error": str(exc)}

    def publish_to_server(self, filepath: str, datasource_name: str) -> Dict:
        """Publish datasource to Tableau Server."""

        if not self.configured:
            return {"error": "Tableau Server not configured"}

        # Sign in
        auth_url = f"{self.server_url}/api/3.16/auth/signin"
        auth_body = {
            "credentials": {
                "name": self.username,
                "password": self.password,
                "site": {"contentUrl": self.site},
            }
        }
        try:
            r = requests.post(auth_url, json=auth_body, timeout=30,
                              headers={"Content-Type": "application/json",
                                       "Accept": "application/json"})
            r.raise_for_status()
            token = r.json()["credentials"]["token"]
            site_id = r.json()["credentials"]["site"]["id"]
        except Exception as exc:
            log.error("Tableau signin failed: %s", exc)
            return {"error": str(exc)}

        # Publish (chunked upload would be needed for large files)
        upload_url = f"{self.server_url}/api/3.16/sites/{site_id}/datasources"
        upload_url += f"?uploadType=AppendRequestType"

        headers = {"X-Tableau-Auth": token}
        try:
            with open(filepath, "rb") as f:
                files = {"datasource": (datasource_name, f)}
                payload = {
                    "datasource": {
                        "name": datasource_name,
                        "project": {"name": self.project},
                    }
                }
                r = requests.post(upload_url, headers=headers,
                                  files=files, data={"request_payload": json.dumps(payload)},
                                  timeout=300)
                r.raise_for_status()
            return {"status": "published", "datasource": datasource_name,
                    "site": self.site, "project": self.project}
        except Exception as exc:
            log.error("Tableau publish failed: %s", exc)
            return {"error": str(exc)}


# ============================================================================
# GRAFANA DATASOURCE
# ============================================================================

class GrafanaDatasource:
    """
    Grafana integration - exposes Tally data as a SimpleJson datasource
    OR uses PostgreSQL/SQLite as Grafana datasource directly.

    Setup:
      1. Run JTech bridge in API mode (Django server)
      2. In Grafana: Data Sources > Add > SimpleJson
      3. URL: http://jtech-host:8000/grafana/query
      4. Set env:
         GRAFANA_API_KEY (for direct API management)
         GRAFANA_URL (for dashboard provisioning)
    """

    def __init__(self):
        self.api_key = os.environ.get("GRAFANA_API_KEY")
        self.url = os.environ.get("GRAFANA_URL", "http://localhost:3000")

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Install Grafana (https://grafana.com)\n"
                "2. Add SimpleJson datasource plugin\n"
                "3. URL: http://<jtech-host>:8000/grafana/query\n"
                "4. Set env: GRAFANA_API_KEY, GRAFANA_URL (for provisioning)"
            ),
        }

    def query_data(self, target: str, time_from: str, time_to: str) -> Dict:
        """Return Grafana-compatible time series data."""

        # Read from local DB
        db_path = os.environ.get("JTECH_DB_PATH", "/tmp/jtech.sqlite3")
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(target)
            rows = cursor.fetchall()
            conn.close()
            return {
                "target": target[:50],
                "datapoints": [
                    [row[0], int(datetime.strptime(row[1], "%Y-%m-%d").timestamp() * 1000)]
                    if len(row) > 1 else [row[0], int(datetime.now().timestamp() * 1000)]
                    for row in rows
                ],
            }
        except Exception as exc:
            log.error("Grafana query failed: %s", exc)
            return {"target": target, "datapoints": [], "error": str(exc)}

    def list_dashboards(self) -> List[dict]:
        """List Grafana dashboards via API."""

        if not self.configured:
            return []
        url = f"{self.url}/api/search?type=dash-db"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            r = requests.get(url, headers=headers, timeout=30)
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            log.error("Grafana list_dashboards failed: %s", exc)
            return []

    def provision_dashboard(self, dashboard_json: dict) -> Dict:
        """Provision a dashboard via API."""

        if not self.configured:
            return {"error": "Grafana API not configured"}

        url = f"{self.url}/api/dashboards/db"
        headers = {"Authorization": f"Bearer {self.api_key}",
                   "Content-Type": "application/json"}
        body = {"dashboard": dashboard_json, "overwrite": True}
        try:
            r = requests.post(url, headers=headers, json=body, timeout=60)
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            log.error("Grafana provision failed: %s", exc)
            return {"error": str(exc)}


# ============================================================================
# LOOKER CONNECTOR
# ============================================================================

class LookerConnector:
    """
    Looker connector - exports LookML view files for Tally data,
    and uses Looker API for dashboard management.

    Setup:
      1. Get Looker instance URL, client_id, client_secret
      2. Set env:
         LOOKER_BASE_URL, LOOKER_CLIENT_ID, LOOKER_CLIENT_SECRET
      3. Generate LookML view for Tally tables
      4. Push to Looker instance
    """

    def __init__(self):
        self.base_url = os.environ.get("LOOKER_BASE_URL")
        self.client_id = os.environ.get("LOOKER_CLIENT_ID")
        self.client_secret = os.environ.get("LOOKER_CLIENT_SECRET")
        self._access_token = None

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.client_id and self.client_secret)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Get Looker URL + API3 credentials\n"
                "2. Set env: LOOKER_BASE_URL, LOOKER_CLIENT_ID, "
                "LOOKER_CLIENT_SECRET\n"
                "3. Use generate_lookml() to create view files"
            ),
        }

    def _authenticate(self) -> str:
        if self._access_token:
            return self._access_token

        url = f"{self.base_url}/api/4.0/login"
        params = {"client_id": self.client_id, "client_secret": self.client_secret}
        try:
            r = requests.post(url, params=params, timeout=30)
            r.raise_for_status()
            self._access_token = r.json()["access_token"]
            return self._access_token
        except Exception as exc:
            raise RuntimeError(f"Looker auth failed: {exc}") from exc

    def generate_lookml(self, table_name: str, columns: List[dict]) -> str:
        """Generate LookML view definition for a Tally table."""

        lookml = f'view: {table_name} {{\n'
        lookml += '  sql_table_name: ' + table_name + ' ;;\n\n'
        lookml += '  dimension_group: created {\n'
        lookml += '    type: time\n'
        lookml += '    timeframes: [raw, date, week, month, quarter, year]\n'
        lookml += '    sql: ${TABLE}.created_at ;;\n'
        lookml += '  }\n\n'

        for col in columns:
            name = col["name"]
            dtype = col.get("type", "string").lower()
            if dtype in ("int", "integer", "float", "double", "real"):
                lookml += f'  dimension: {name} {{\n'
                lookml += f'    type: number\n'
                lookml += f'    sql: ${{TABLE}}.{name} ;;\n'
                lookml += f'  }}\n\n'
            elif dtype in ("date", "datetime", "timestamp"):
                lookml += f'  dimension_group: {name} {{\n'
                lookml += f'    type: time\n'
                lookml += f'    timeframes: [raw, date, week, month, year]\n'
                lookml += f'    sql: ${{TABLE}}.{name} ;;\n'
                lookml += f'  }}\n\n'
            else:
                lookml += f'  dimension: {name} {{\n'
                lookml += f'    type: string\n'
                lookml += f'    sql: ${{TABLE}}.{name} ;;\n'
                lookml += f'  }}\n\n'

        # Default measure
        lookml += '  measure: count {\n'
        lookml += '    type: count\n'
        lookml += '    drill_fields: [detail*]\n'
        lookml += '  }\n\n'
        lookml += '  set: detail {\n'
        lookml += '    fields: [' + ', '.join(c["name"] for c in columns[:5]) + ']\n'
        lookml += '  }\n'
        lookml += '}\n'

        return lookml

    def export_lookml_file(self, table_name: str, columns: List[dict],
                           filepath: str) -> Dict:
        """Generate LookML and save to file."""

        lookml = self.generate_lookml(table_name, columns)
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(lookml)
            return {
                "status": "exported",
                "file": filepath,
                "table": table_name,
                "lines": len(lookml.splitlines()),
            }
        except Exception as exc:
            log.error("LookML export failed: %s", exc)
            return {"error": str(exc)}


# ============================================================================
# Registry
# ============================================================================

BI_CLIENTS = {
    "tableau": TableauConnector,
    "grafana": GrafanaDatasource,
    "looker": LookerConnector,
}


def get_bi_status() -> dict:
    return {
        name: {"configured": cls().configured,
               "setup": cls().get_config_status()["setup_instructions"]}
        for name, cls in BI_CLIENTS.items()
    }
