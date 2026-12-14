"""
JTech Tally Bridge - TDL Deployer

Deploys TDL files to TallyPrime using multiple methods:

1. Manual: Write .tdl file + show loading instructions
2. HTTP API: Send TDL content via TallyPrime's HTTP XML API
3. File system: Copy .tdl to TallyPrime's TDL directory
4. Command line: Restart TallyPrime with /tdl flag

Methods 2-4 require additional configuration (Tally path, permissions).

Tier: Enterprise (tdl_customization)
"""

import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from config.logging_config import get_logger

log = get_logger(__name__)


def deploy_manual(tdl_path: Path) -> dict:
    """
    Method 1: Manual deployment.
    Writes the .tdl file and returns instructions for loading in TallyPrime.

    Returns: instructions string + file path
    """

    if not tdl_path.exists():
        return {"success": False, "error": f"TDL file not found: {tdl_path}"}

    instructions = f"""
=== MANUAL TDL DEPLOYMENT INSTRUCTIONS ===

TDL File: {tdl_path}

To load this TDL in TallyPrime:

1. Open TallyPrime
2. Press F1 (Help)
3. Click "TDLs & Add-Ons"
4. Press F4 (Manage Local TDLs)
5. Set "Load selected TDL file on startup" to Yes
6. Select the TDL file: {tdl_path}
7. Press Enter to load
8. Restart TallyPrime if prompted

The TDL will be active immediately after loading.
"""

    log.info("Manual TDL deployment instructions generated for %s", tdl_path)

    return {
        "success": True,
        "method": "manual",
        "file": str(tdl_path),
        "instructions": instructions,
        "message": "TDL file ready. Load manually in TallyPrime per instructions.",
    }


def deploy_via_http(tdl_path: Path) -> dict:
    """
    Method 2: Deploy TDL via TallyPrime HTTP API.

    TallyPrime supports inline TDL via the <TDL> tag in XML requests.
    This method sends the TDL content as an XML envelope.

    Note: TallyPrime may or may not persist the TDL after restart
    depending on version and configuration.
    """

    if not tdl_path.exists():
        return {"success": False, "error": f"TDL file not found: {tdl_path}"}

    tdl_content = tdl_path.read_text(encoding="utf-8")

    # Escape XML special chars in TDL content
    escaped_tdl = (
        tdl_content
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )

    # Build XML request with inline TDL
    xml_request = f"""<ENVELOPE>
<HEADER>
<VERSION>1</VERSION>
<TALLYREQUEST>EXPORT</TALLYREQUEST>
<TYPE>COLLECTION</TYPE>
<ID>JTech TDL Load</ID>
</HEADER>
<BODY>
<DESC>
<STATICVARIABLES>
<SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
</STATICVARIABLES>
<TDL>
{TDLMESSAGE_START}
<TDLMESSAGE>
{escaped_tdl}
</TDLMESSAGE>
{TDLMESSAGE_END}
</TDL>
</DESC>
</BODY>
</ENVELOPE>"""

    # Actually, the proper format is to embed TDL directly
    # TallyPrime's HTTP API accepts TDL in the <TDL><TDLMESSAGE> block
    xml_request = f"""<ENVELOPE>
<HEADER>
<VERSION>1</VERSION>
<TALLYREQUEST>EXPORT</TALLYREQUEST>
<TYPE>DATA</TYPE>
<ID>JTech TDL Deploy</ID>
</HEADER>
<BODY>
<DESC>
<TDL>
<TDLMESSAGE>
{tdl_content}
</TDLMESSAGE>
</TDL>
</DESC>
</BODY>
</ENVELOPE>"""

    try:
        from core.connection import send_tally_request
        from core.xml_sanitizer import sanitize_xml
        from core.xml_parser import parse_xml, local_name, get_field

        response = send_tally_request(xml_request)

        # Check response for success
        clean_xml, _ = sanitize_xml(response.content)
        root = parse_xml(clean_xml)

        # Look for error indicators
        errors = []
        for el in root.iter():
            tag = local_name(el.tag)
            if tag == "ERROR" and el.text:
                errors.append(el.text.strip())
            if tag == "LINEERROR" and el.text:
                errors.append(el.text.strip())

        if errors:
            return {
                "success": False,
                "method": "http",
                "errors": errors,
                "message": f"TallyPrime rejected TDL: {errors[:3]}",
            }

        log.info("TDL deployed via HTTP: %s", tdl_path.name)

        return {
            "success": True,
            "method": "http",
            "file": str(tdl_path),
            "message": "TDL deployed via HTTP API. Check TallyPrime for changes.",
        }

    except Exception as exc:
        log.error("HTTP TDL deployment failed: %s", exc)
        return {
            "success": False,
            "method": "http",
            "error": str(exc),
            "message": f"HTTP deployment failed: {exc}",
        }


def deploy_to_directory(tdl_path: Path,
                         tally_dir: str = None) -> dict:
    """
    Method 3: Copy .tdl file to TallyPrime's TDL directory.

    TallyPrime auto-loads .tdl files from its installation directory
    on next startup.

    Args:
        tdl_path: TDL file to deploy
        tally_dir: TallyPrime installation directory
                   (default: try common paths)
    """

    if not tdl_path.exists():
        return {"success": False, "error": f"TDL file not found: {tdl_path}"}

    # Try to find TallyPrime directory
    if not tally_dir:
        # Common TallyPrime installation paths on Windows
        common_paths = [
            os.environ.get("TALLY_INSTALL_DIR", ""),
            "C:\\Program Files\\TallyPrime",
            "C:\\TallyPrime",
            "C:\\Tally\\TallyPrime",
            os.path.expanduser("~\\TallyPrime"),
        ]

        for path in common_paths:
            if path and os.path.exists(path):
                tally_dir = path
                break

    if not tally_dir:
        return {
            "success": False,
            "method": "directory",
            "error": "TallyPrime installation directory not found",
            "message": (
                "Set TALLY_INSTALL_DIR env var to your TallyPrime path, "
                "e.g. C:\\Program Files\\TallyPrime"
            ),
        }

    # Copy TDL file
    dest_path = Path(tally_dir) / tdl_path.name

    try:
        shutil.copy2(str(tdl_path), str(dest_path))
        log.info("TDL copied to Tally directory: %s", dest_path)

        return {
            "success": True,
            "method": "directory",
            "file": str(tdl_path),
            "destination": str(dest_path),
            "message": (
                f"TDL copied to {dest_path}. "
                "Restart TallyPrime to auto-load."
            ),
        }
    except (PermissionError, OSError) as exc:
        return {
            "success": False,
            "method": "directory",
            "error": str(exc),
            "message": f"Cannot copy to {dest_path}: {exc}",
        }


def deploy_via_cli(tdl_path: Path,
                    tally_exe: str = None) -> dict:
    """
    Method 4: Restart TallyPrime with TDL file via command line.

    TallyPrime supports: tallyprime.exe /tdl:"path/to/file.tdl"

    Args:
        tdl_path: TDL file to load
        tally_exe: path to TallyPrime executable
    """

    if not tdl_path.exists():
        return {"success": False, "error": f"TDL file not found: {tdl_path}"}

    # Find TallyPrime executable
    if not tally_exe:
        tally_exe = os.environ.get("TALLY_EXE", "")

    if not tally_exe:
        # Try common paths
        common_exes = [
            "C:\\Program Files\\TallyPrime\\TallyPrime.exe",
            "C:\\TallyPrime\\TallyPrime.exe",
        ]
        for exe in common_exes:
            if os.path.exists(exe):
                tally_exe = exe
                break

    if not tally_exe:
        return {
            "success": False,
            "method": "cli",
            "error": "TallyPrime executable not found",
            "message": "Set TALLY_EXE env var to TallyPrime.exe path",
        }

    # Build command
    cmd = [tally_exe, f'/tdl:"{tdl_path}"']

    try:
        # Note: This will start TallyPrime. We don't wait for it.
        if os.name == "nt":
            subprocess.Popen(
                cmd,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
            )
        else:
            # WSL/Linux — can't start Windows exe directly
            # Try via cmd.exe
            cmd_str = f'cmd.exe /c "{tally_exe}" /tdl:"{tdl_path}"'
            subprocess.Popen(cmd_str, shell=True)

        log.info("TallyPrime started with TDL: %s", tdl_path.name)

        return {
            "success": True,
            "method": "cli",
            "file": str(tdl_path),
            "command": " ".join(cmd),
            "message": "TallyPrime restarting with TDL loaded",
        }
    except Exception as exc:
        return {
            "success": False,
            "method": "cli",
            "error": str(exc),
            "message": f"Failed to start TallyPrime: {exc}",
        }


def deploy(tdl_path: Path, method: str = "manual",
           tally_dir: str = None, tally_exe: str = None) -> dict:
    """
    Deploy TDL file using specified method.

    Args:
        tdl_path: .tdl file to deploy
        method: 'manual' | 'http' | 'directory' | 'cli'
        tally_dir: TallyPrime directory (for method='directory')
        tally_exe: TallyPrime executable (for method='cli')

    Returns: deployment result dict
    """

    method = method.lower()

    if method == "manual":
        return deploy_manual(tdl_path)
    elif method == "http":
        return deploy_via_http(tdl_path)
    elif method == "directory":
        return deploy_to_directory(tdl_path, tally_dir)
    elif method == "cli":
        return deploy_via_cli(tdl_path, tally_exe)
    else:
        return {
            "success": False,
            "error": f"Unknown method '{method}'. Use: manual, http, directory, cli",
        }
