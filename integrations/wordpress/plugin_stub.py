"""
JTech Tally Bridge - WordPress customer portal plugin (STUB)

A WordPress plugin that lets customers view their statements
via the bridge REST API.

Tier: Business
Feature flag: wp_customer_portal

IMPLEMENTATION STATUS: STUB
This file documents the plugin. Actual plugin code lives in a
separate WordPress plugin PHP file (to be developed).

Plugin structure:
    jtech-customer-portal/
        jtech-customer-portal.php    # main plugin file
        includes/
            api-client.php           # calls bridge REST API
            shortcodes.php           # [jtech_statement], [jtech_invoices]
        templates/
            statement.php
            invoices.php
        assets/
            css/style.css

WordPress setup:
1. Install plugin
2. Settings > JTech Portal > API URL + API key
3. Add page with shortcode [jtech_statement]
"""

from config.logging_config import get_logger

log = get_logger(__name__)


def generate_plugin_zip(output_path) -> dict:
    """Generate WordPress plugin zip for distribution."""

    # TODO: package the PHP plugin files
    log.info("[STUB] WordPress plugin zip generation called")
    return {"stub": True, "output": str(output_path)}
