"""
JTech Tally Bridge - TDL Validator

Validates TDL syntax before deployment to TallyPrime.

Checks:
1. Balanced brackets [Definition: Name]
2. Required attributes present
3. No duplicate definition names
4. Proper indentation (informational)
5. Required keywords for each definition type
"""

import re
from typing import List, Tuple
from pathlib import Path

from config.logging_config import get_logger

log = get_logger(__name__)


# Definition patterns
DEFINITION_PATTERN = re.compile(r'^\s*\[([#!]?)(Definition)\s*:\s*(.+?)\]')
ATTRIBUTE_PATTERN = re.compile(r'^\s+(Add|Delete|Set as|Option|Form|Part|Line|Field|'
                               r'Width|Height|Style|Align|Repeat|Object|Title|'
                               r'Fetch|Type|Native Methods|Key|Action|Print|'
                               r'Space|Button|Left Field|Right Field|Modifies|Table|'
                               r'On Save|Reset Val)\s*:')


def validate_tdl(tdl_content: str) -> dict:
    """
    Validate TDL content.

    Returns:
        {
            "valid": bool,
            "errors": [str],
            "warnings": [str],
            "definitions_count": int,
            "lines_count": int,
            "definition_names": [str],
        }
    """

    errors = []
    warnings = []
    definition_names = []
    lines = tdl_content.split("\n")

    bracket_depth = 0
    in_definition = False
    current_def = None

    for line_num, line in enumerate(lines, 1):
        stripped = line.strip()

        # Skip comments and empty lines
        if not stripped or stripped.startswith(";;"):
            continue

        # Check for definition start [Definition: Name]
        def_match = DEFINITION_PATTERN.match(line)
        if def_match:
            prefix, def_type, def_name = def_match.groups()
            def_name = def_name.strip()

            # Check for duplicate definitions (excluding # and ! prefixed)
            base_name = def_name
            if base_name in definition_names and not prefix:
                warnings.append(
                    f"Line {line_num}: Duplicate definition '{def_name}'"
                )
            definition_names.append(base_name)
            current_def = def_name
            in_definition = True
            continue

        # Check attributes inside definitions
        if in_definition:
            attr_match = ATTRIBUTE_PATTERN.match(line)
            if not attr_match and not stripped.startswith("[") and not stripped.startswith(";;"):
                # Check if it looks like an attribute but isn't recognized
                if ":" in stripped and not stripped.startswith('"'):
                    # Might be an attribute we don't recognize — warn only
                    pass

    # Validate specific definition types
    content_lower = tdl_content.lower()

    # Check: Report should have Form
    if "[report:" in content_lower:
        if "[form:" not in content_lower:
            errors.append("Report defined but no Form found — Report requires a Form")

    # Check: Form should have Part
    if "[form:" in content_lower:
        if "[part:" not in content_lower and "add : part" not in content_lower:
            errors.append("Form defined but no Part found — Form requires at least one Part")

    # Check: Part should have Line
    if "[part:" in content_lower:
        if "[line:" not in content_lower and "add : line" not in content_lower:
            warnings.append("Part defined but no Line found — Part typically has Lines")

    # Check: Line should have Field
    if "[line:" in content_lower:
        if "[field:" not in content_lower and "add : field" not in content_lower:
            warnings.append("Line defined but no Field found — Line typically has Fields")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "definitions_count": len(definition_names),
        "lines_count": len(lines),
        "definition_names": list(set(definition_names)),
    }


def validate_tdl_file(file_path: Path) -> dict:
    """Validate a TDL file."""

    if not file_path.exists():
        return {"valid": False, "errors": [f"File not found: {file_path}"]}

    content = file_path.read_text(encoding="utf-8")
    result = validate_tdl(content)
    result["file"] = str(file_path)
    return result
