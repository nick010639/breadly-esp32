"""Validate per-board modeling sources and pin confidence when an experiment supplies them."""
from urllib.parse import urlsplit


GEOMETRY = {"documented", "measured", "approximate"}


def string_list(value, label):
    if not isinstance(value, list) or any(not isinstance(s, str) or not s.strip() for s in value):
        raise ValueError(f"{label}: expected a list of nonempty strings")
    if len(set(value)) != len(value):
        raise ValueError(f"{label}: repeated value")
    return set(value)


def verified_terminals(part):
    evidence = part["modelEvidence"]
    name = part["id"]
    if not isinstance(evidence, dict) or not isinstance(evidence.get("variant"), str) or not evidence["variant"].strip():
        raise ValueError(f"{name}: specify the board variant under modelEvidence")
    geometry = evidence.get("geometry")
    if not isinstance(geometry, str) or geometry not in GEOMETRY:
        raise ValueError(f"{name}: unknown geometry confidence")
    pins = string_list(evidence.get("verifiedPins"), f"{name}.verifiedPins")
    if not pins.issubset(part["pins"]):
        raise ValueError(f"{name}: verifiedPins contains an undeclared terminal")
    mapping = evidence.get("codePins", {})
    if not isinstance(mapping, dict) or any(
            pin not in pins or not (type(value) is int and value >= 0 or isinstance(value, str) and value.isidentifier())
            for pin, value in mapping.items()):
        raise ValueError(f"{name}: codePins 须将已核实的实物端子映射到代码编号或标识符")
    unknowns = string_list(evidence.get("unknowns", []), f"{name}.unknowns")
    if geometry == "approximate" and not unknowns:
        raise ValueError(f"{name}: describe what is approximate in unknowns")

    sources = evidence.get("sources")
    if not isinstance(sources, list):
        raise ValueError(f"{name}: sources must be a list")
    covered = set()
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("title"), str) or not source["title"].strip():
            raise ValueError(f"{name}: give each source a title")
        scope = string_list(source.get("scope"), f"{name}.scope")
        if not scope or not scope.issubset({"geometry", "pinout", "power"}):
            raise ValueError(f"{name}: identify the geometry, pinout or power information covered by this source")
        if ("url" in source) == ("record" in source):
            raise ValueError(f"{name}: give each source either a public URL or a local record name")
        if "url" in source:
            url = source["url"]
            if not isinstance(url, str) or any(ch.isspace() for ch in url):
                raise ValueError(f"{name}: invalid source URL")
            parsed = urlsplit(url)
            if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username is not None or parsed.password is not None:
                raise ValueError(f"{name}: use a public http(s) source URL without credentials")
        elif not isinstance(source["record"], str) or not source["record"].strip():
            raise ValueError(f"{name}: local record needs a description")
        covered.update(scope)
    if geometry in {"documented", "measured"} and "geometry" not in covered:
        raise ValueError(f"{name}: geometry requires a dimension drawing or measurement record")
    if pins and "pinout" not in covered:
        raise ValueError(f"{name}: verified pins require pinout evidence")
    return pins


def check_model_evidence(parts, wires):
    verified = {p["id"]: verified_terminals(p) for p in parts if "modelEvidence" in p}
    for wire in wires:
        if wire["status"] != "confirmed":
            continue
        for part, pin in (wire["from"], wire["to"]):
            if part in verified and pin not in verified[part]:
                raise ValueError(f"{wire['id']}: {part}.{pin} is unverified; confirm it or mark the wire pending")
