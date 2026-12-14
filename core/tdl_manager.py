"""
JTech Tally Bridge - TDL Manager

Lists and manages TDLs loaded in TallyPrime.

Uses TallyPrime's HTTP API to query loaded TDLs.
"""

from typing import List, Dict

from core.connection import send_tally_request
from core.xml_sanitizer import sanitize_xml
from core.xml_parser import parse_xml, local_name, get_field, iter_elements
from config.logging_config import get_logger

log = get_logger(__name__)


TDL_LIST_XML = """<ENVELOPE>
<HEADER>
<VERSION>1</VERSION>
<TALLYREQUEST>EXPORT</TALLYREQUEST>
<TYPE>COLLECTION</TYPE>
<ID>JTech TDL List</ID>
</HEADER>
<BODY>
<DESC>
<STATICVARIABLES>
<SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
</STATICVARIABLES>
<TDL>
<TDLMESSAGE>
<COLLECTION NAME="JTech TDL List" ISMODIFY="No">
<TYPE>TDLFile</TYPE>
<NATIVEMETHOD>Name</NATIVEMETHOD>
<NATIVEMETHOD>IsActive</NATIVEMETHOD>
<NATIVEMETHOD>FilePath</NATIVEMETHOD>
</COLLECTION>
</TDLMESSAGE>
</TDL>
</DESC>
</BODY>
</ENVELOPE>"""


def list_loaded_tdls() -> List[Dict]:
    """
    Query TallyPrime for loaded TDL files.

    Returns: list of {name, is_active, file_path}
    """

    try:
        response = send_tally_request(TDL_LIST_XML)
        clean_xml, _ = sanitize_xml(response.content)
        root = parse_xml(clean_xml)

        tdls = []
        for el in iter_elements(root, "TDLFILE"):
            name = get_field(el, "NAME") or el.attrib.get("NAME", "")
            is_active = get_field(el, "ISACTIVE")
            file_path = get_field(el, "FILEPATH")

            if name:
                tdls.append({
                    "name": name,
                    "is_active": is_active == "Yes" if is_active else None,
                    "file_path": file_path,
                })

        log.info("Found %d loaded TDLs", len(tdls))
        return tdls

    except Exception as exc:
        log.error("Failed to list TDLs: %s", exc)
        return []


def get_tdl_status() -> dict:
    """Get overall TDL status for dashboard."""

    loaded = list_loaded_tdls()

    return {
        "total_loaded": len(loaded),
        "active": sum(1 for t in loaded if t.get("is_active")),
        "inactive": sum(1 for t in loaded if t.get("is_active") is False),
        "tdls": loaded,
    }
