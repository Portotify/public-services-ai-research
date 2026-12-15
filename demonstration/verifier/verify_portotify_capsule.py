#!/usr/bin/env python3
"""Offline REFERENCE verifier for one Portotify signed decision capsule payload (RFC-CRYPTO-VERIFIABILITY-1).

Python 3.11+ with one third-party package: ``cryptography`` (the maintained pyca library, OpenSSL-backed), which performs the
Ed25519 verification; this file writes no cryptographic primitive of its own. It deliberately imports NOTHING from the
Portotify application and needs no Portotify service: both canonicalizers are re-implemented here, independently, from the
written specification, so an auditor can verify a capsule with this single file, the library and a published public key.

Dependency (documentation only; install it yourself in an environment you trust):

    python -m pip install "cryptography==50.0.1"

(50.0.1 is the version pinned in Portotify's ``backend/requirements.txt`` and the one the test suite runs against.)

Usage:

    python -I verify_portotify_capsule.py <evidence-export.json> <public-key.pub>

Prints ``VERIFIED`` (exit 0) or ``FAILED: <reason>`` (exit 1). Usage errors exit 2.

Input 1 -- evidence export (JSON object, duplicate keys rejected, no keys other than those listed here):
    {"schemaVersion": null | "2" | "3" | "4" | "5" | "6",
     "signedPayload": { ...the canonical payload object, exactly as signed, payload_type included... },
     "signature": "<128 lowercase hex: raw 64-byte Ed25519 signature>",
     "signatureSuite": "ed25519-v1",
     "keyId": "<key id>"}
  The Portotify API export (``GET /v1/governance/decision-capsules-v2/{id}/evidence-export``) may add the unsigned envelope
  keys "format" (must be "portotify-evidence-export/1"), "canonicalization" (must name the canonicalization the version
  selects: "PCJ-0" or "PCJ-1"), "publicKeyUrl", "signedAt" and "notice". They are informational: none is signed, none is
  used to verify, and publicKeyUrl is never fetched.
Input 2 -- the archived public key file format (``/.well-known/keys/<key_id>.pub``):
    # Portotify signature envelope — Phase 1 public key
    # suite:  <signature_suite>
    # key_id: <key_id>
    <64 lowercase hex: raw 32-byte Ed25519 public key>

A second, separate input format is accepted as input 1: ``"format": "portotify-effect-evidence-export/1"``, the signed effect
evidence of one permit (see "effect evidence" below and the README). Its result is three lines, never the single word above:
``SIGNATURES: VERIFIED (<n>)``, ``CHAIN: COMPLETE`` or ``CHAIN: UNSIGNED_PREDECESSOR``, and always ``AUTHORITY: NOT_EVALUATED``.

Trust: the public key is a SEPARATE input from a separate trust source, given as a file path. Obtain it from Portotify's
published key registry (``https://<Portotify API host>/.well-known/keys/<keyId>.pub``, the path the export's publicKeyUrl
names; this tool never fetches it) or from the off-cloud key archive (e.g. ``docs/evidence/public-keys/``), NEVER from the
export itself or from whoever sent the export. A key carried inside an export is not a trust anchor: whoever produced the
export could also have produced that key (the export format has no key field, and an extra field is rejected). A VERIFIED result proves only that THIS payload was signed by the holder of THIS key (integrity and
origin of the payload). It does not prove that the decision was correct, that any authority is current, or that any effect
happened.

Canonicalization (selected by schemaVersion, never guessed):
  * null (v1) and "2".."5": PCJ-0 -- the frozen legacy algorithm (Python ``json.dumps(sort_keys=True, ensure_ascii=True,
    separators=(",", ":"))``), re-implemented below.
  * "6": PCJ-1 -- strict RFC 8785 (JCS) profile: floats, NaN/Infinity, lone surrogates, non-string keys and integers outside
    +/-(2**53-1) are rejected; UTF-16 code unit key order; raw UTF-8 with only the JCS escapes.

Ed25519: verification by ``cryptography`` (``Ed25519PublicKey.verify``, RFC 8032). In front of it this file applies input
checks the library does not apply (probed with cryptography 50.0.1: it ACCEPTS a forged signature under a small-order public
key and under a non-canonical public key encoding): the public key and R must be canonical encodings (y < p), neither may be
one of the small-order points (the libsodium blacklist, compared with the sign bit cleared), and S must be canonical (S < L).
A small-order "key" binds no signer, so VERIFIED always means a signature under a real prime-order key.
"""
from __future__ import annotations

import json
import math
import re
import sys

try:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
except ImportError:                                  # reported by main() as a usage error (exit 2), never as a verification
    InvalidSignature = Ed25519PublicKey = hashes = None

SUPPORTED_SUITE = "ed25519-v1"
PCJ0_VERSIONS = {None, "2", "3", "4", "5"}
PCJ1_VERSIONS = {"6"}
MAX_SAFE_INTEGER = 2**53 - 1


class VerificationFailure(Exception):
    """A verification failure with a stable reason."""


# ------------------------------------------------------------------------- Ed25519 (RFC 8032, verified by ``cryptography``)

_P = 2**255 - 19                                        # field prime: a canonical point encoding has y < p
_L = 2**252 + 27742317777372353535851937790883648493    # group order: a canonical S is < L
# The y-coordinate encodings (sign bit cleared) of every point whose order divides the cofactor 8, including the two
# non-canonical encodings y = p (of y = 0) and y = p + 1 (of y = 1). Same list as libsodium's ``ge25519_has_small_order``.
_SMALL_ORDER_ENCODINGS = tuple(bytes.fromhex(h) for h in (
    "0000000000000000000000000000000000000000000000000000000000000000",   # y = 0: order 4
    "0100000000000000000000000000000000000000000000000000000000000000",   # y = 1: identity, order 1
    "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",   # order 8
    "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a",   # order 8
    "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",   # y = p - 1: order 2
    "edffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",   # y = p (non-canonical 0): order 4
    "eeffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",   # y = p + 1 (non-canonical 1): order 1
))


def _canonical_point_encoding(data: bytes) -> bool:
    return (int.from_bytes(data, "little") & ((1 << 255) - 1)) < _P


def _small_order_encoding(data: bytes) -> bool:
    cleared = data[:31] + bytes([data[31] & 0x7F])
    return cleared in _SMALL_ORDER_ENCODINGS


def ed25519_verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """Ed25519 verification of ``signature`` over ``message`` under ``public_key`` (raw 32 / 64 bytes) by the cryptography
    library, after the encoding checks above. Never handles a private key."""
    if Ed25519PublicKey is None:
        raise RuntimeError("cryptography_unavailable")
    if len(public_key) != 32 or len(signature) != 64:
        return False
    r_bytes, s_bytes = signature[:32], signature[32:]
    if not _canonical_point_encoding(public_key) or _small_order_encoding(public_key):
        return False
    if not _canonical_point_encoding(r_bytes) or _small_order_encoding(r_bytes):
        return False
    if int.from_bytes(s_bytes, "little") >= _L:
        return False
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
    except (InvalidSignature, ValueError):
        return False
    return True


# ---------------------------------------------------------------------------------------------------- PCJ-0 (frozen legacy)

_PCJ0_SHORT = {'"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t", "\b": "\\b", "\f": "\\f"}


def _pcj0_string(text: str) -> str:
    out = ['"']
    for ch in text:
        short = _PCJ0_SHORT.get(ch)
        if short is not None:
            out.append(short)
            continue
        cp = ord(ch)
        if 0x20 <= cp <= 0x7E:
            out.append(ch)
        elif cp <= 0xFFFF:
            out.append(f"\\u{cp:04x}")
        else:                                  # non-BMP: escaped as a UTF-16 surrogate pair, lowercase hex
            v = cp - 0x10000
            out.append(f"\\u{0xD800 | (v >> 10):04x}\\u{0xDC00 | (v & 0x3FF):04x}")
    out.append('"')
    return "".join(out)


def _pcj0_float(value: float) -> str:
    if value != value:
        return "NaN"
    if value == math.inf:
        return "Infinity"
    if value == -math.inf:
        return "-Infinity"
    return float.__repr__(value)               # PCJ-0 number form IS Python's shortest round-trip repr layout


def pcj0(value) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if type(value) is int:
        return str(value)
    if type(value) is float:
        return _pcj0_float(value)
    if type(value) is str:
        return _pcj0_string(value)
    if type(value) is list:
        return "[" + ",".join(pcj0(v) for v in value) + "]"
    if type(value) is dict:
        if any(type(k) is not str for k in value):
            raise VerificationFailure("pcj0_non_string_key")
        return "{" + ",".join(_pcj0_string(k) + ":" + pcj0(value[k]) for k in sorted(value)) + "}"
    raise VerificationFailure(f"pcj0_unsupported_type:{type(value).__name__}")


# --------------------------------------------------------------------------------------------- PCJ-1 (strict RFC 8785 profile)

_PCJ1_SHORT = {0x22: '\\"', 0x5C: "\\\\", 0x08: "\\b", 0x09: "\\t", 0x0A: "\\n", 0x0C: "\\f", 0x0D: "\\r"}


def _pcj1_string(text: str) -> str:
    out = ['"']
    for ch in text:
        cp = ord(ch)
        if 0xD800 <= cp <= 0xDFFF:
            raise VerificationFailure("pcj1_lone_surrogate")
        if cp in _PCJ1_SHORT:
            out.append(_PCJ1_SHORT[cp])
        elif cp < 0x20:
            out.append(f"\\u{cp:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def pcj1(value, depth: int = 0) -> str:
    if depth > 64:
        raise VerificationFailure("pcj1_max_depth")
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if type(value) is int:
        if not -MAX_SAFE_INTEGER <= value <= MAX_SAFE_INTEGER:
            raise VerificationFailure("pcj1_integer_out_of_range")
        return str(value)
    if type(value) is str:
        return _pcj1_string(value)
    if type(value) is list:
        return "[" + ",".join(pcj1(v, depth + 1) for v in value) + "]"
    if type(value) is dict:
        if any(type(k) is not str for k in value):
            raise VerificationFailure("pcj1_non_string_key")
        keys = sorted(value, key=lambda k: [ord(u) for u in _utf16_units(k)])
        return "{" + ",".join(_pcj1_string(k) + ":" + pcj1(value[k], depth + 1) for k in keys) + "}"
    if type(value) is float:
        raise VerificationFailure("pcj1_float_not_allowed")
    raise VerificationFailure(f"pcj1_unsupported_type:{type(value).__name__}")


def _utf16_units(text: str) -> str:
    units = []
    for ch in text:
        cp = ord(ch)
        if 0xD800 <= cp <= 0xDFFF:
            raise VerificationFailure("pcj1_lone_surrogate")
        if cp > 0xFFFF:
            v = cp - 0x10000
            units.append(chr(0xD800 | (v >> 10)))
            units.append(chr(0xDC00 | (v & 0x3FF)))
        else:
            units.append(ch)
    return "".join(units)


# ----------------------------------------------------------------------------------------------------------------- verify

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_HEX128 = re.compile(r"^[0-9a-f]{128}$")


# The deepest JSON nesting an export may have. A real export nests a few levels (PCJ-1 itself refuses a payload deeper than 64);
# the parser and the canonicalizers are recursive, so a deeper input is refused BEFORE it is parsed (never a RecursionError).
MAX_JSON_NESTING = 128


def _check_json_nesting(text: str, limit: int = MAX_JSON_NESTING) -> None:
    """Refuse a JSON text whose ``[``/``{`` nesting exceeds ``limit``, by one linear scan that skips string contents."""
    depth = 0
    in_string = escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > limit:
                raise VerificationFailure("input_too_deeply_nested")
        elif ch in "]}":
            depth -= 1


def _no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise VerificationFailure("export_duplicate_key")
        out[key] = value
    return out


def parse_public_key_file(text: str) -> tuple[str, str, bytes]:
    """(suite, key_id, raw 32-byte public key) from the archived .pub format."""
    lines = text.replace("\r\n", "\n").split("\n")
    if len(lines) < 4 or not lines[0].startswith("# ") or not lines[1].startswith("# suite:") \
            or not lines[2].startswith("# key_id:"):
        raise VerificationFailure("public_key_file_malformed")
    suite = lines[1][len("# suite:"):].strip()
    key_id = lines[2][len("# key_id:"):].strip()
    key_hex = lines[3].strip()
    if not _HEX64.fullmatch(key_hex) or any(line.strip() for line in lines[4:]):
        raise VerificationFailure("public_key_file_malformed")
    return suite, key_id, bytes.fromhex(key_hex)


def canonical_bytes(schema_version, payload: dict) -> bytes:
    if schema_version in PCJ0_VERSIONS:
        return pcj0(payload).encode("utf-8")
    if schema_version in PCJ1_VERSIONS:
        return pcj1(payload).encode("utf-8")
    raise VerificationFailure("unsupported_schema_version")


_REQUIRED_EXPORT_KEYS = frozenset({"schemaVersion", "signedPayload", "signature", "signatureSuite", "keyId"})
# Envelope of the API export (format "portotify-evidence-export/1"). Informational only: none of these fields is signed and
# none of them is used to verify; publicKeyUrl is never fetched (the key file is a separate, independently obtained input).
_OPTIONAL_EXPORT_KEYS = frozenset({"format", "canonicalization", "publicKeyUrl", "signedAt", "notice"})
EXPORT_FORMAT = "portotify-evidence-export/1"


def _check_envelope(export: dict) -> None:
    if "format" in export and export["format"] != EXPORT_FORMAT:
        raise VerificationFailure("unsupported_export_format")
    if "canonicalization" in export:
        expected = "PCJ-1" if export["schemaVersion"] in PCJ1_VERSIONS else "PCJ-0"
        if export["canonicalization"] != expected:
            raise VerificationFailure("canonicalization_mismatch")
    for key in ("publicKeyUrl", "signedAt"):
        if key in export and export[key] is not None and type(export[key]) is not str:
            raise VerificationFailure("export_shape")
    if "notice" in export and type(export["notice"]) is not dict:
        raise VerificationFailure("export_shape")


def verify_export(export: dict, public_key_text: str) -> None:
    """Raise VerificationFailure unless the export verifies under the given public key file."""
    if not isinstance(export, dict) or not _REQUIRED_EXPORT_KEYS <= set(export) \
            or set(export) - _REQUIRED_EXPORT_KEYS - _OPTIONAL_EXPORT_KEYS:
        raise VerificationFailure("export_shape")
    suite, key_id, public_key = parse_public_key_file(public_key_text)
    if export["signatureSuite"] != SUPPORTED_SUITE:
        raise VerificationFailure("unsupported_suite")
    if suite != export["signatureSuite"]:
        raise VerificationFailure("public_key_suite_mismatch")
    if key_id != export["keyId"]:
        raise VerificationFailure("public_key_key_id_mismatch")
    schema_version = export["schemaVersion"]
    # A non-string (list / object / number / bool) schemaVersion is unsupported, never a crash: an unhashable value would
    # otherwise raise TypeError from the set membership test below.
    if schema_version is not None and type(schema_version) is not str:
        raise VerificationFailure("unsupported_schema_version")
    if schema_version not in PCJ0_VERSIONS | PCJ1_VERSIONS:
        raise VerificationFailure("unsupported_schema_version")
    _check_envelope(export)
    payload = export["signedPayload"]
    if type(payload) is not dict or "payload_type" not in payload:
        raise VerificationFailure("signed_payload_shape")
    # The discriminator is signed INSIDE the payload from v2 on; it must equal the declared version (v1 carries none).
    if schema_version is None:
        if "schema_version" in payload:
            raise VerificationFailure("schema_version_mismatch")
    elif payload.get("schema_version") != schema_version:
        raise VerificationFailure("schema_version_mismatch")
    signature = export["signature"]
    if type(signature) is not str or not _HEX128.fullmatch(signature):
        raise VerificationFailure("malformed_signature_hex")
    data = canonical_bytes(schema_version, payload)
    if not ed25519_verify(public_key, data, bytes.fromhex(signature)):
        raise VerificationFailure("signature_mismatch")


# ------------------------------------------------------------------------------------------------ effect evidence (contract v1)
#
# A different record family with its own format, its own signed-bytes prefix and its own closed contract. Its input names
# "format": "portotify-effect-evidence-export/1"; every other input takes the capsule route above, unchanged. This is an
# independent implementation of the written contract, not a copy of application code. Evidence only: nothing here evaluates, or can
# establish, an execution authority.

EFFECT_EXPORT_FORMAT = "portotify-effect-evidence-export/1"
EFFECT_DOMAIN_TAG = b"PORTOTIFY-EFFECT-EVIDENCE-V1\x00"
_EFFECT_STATEMENT = {"contract": ("portotify.effect_evidence", "contract_mismatch"),
                     "contract_version": ("1", "contract_version_unsupported"),
                     "statement": ("EVIDENCE_ONLY_NOT_AUTHORIZATION", "statement_mismatch")}
_EFFECT_CONTRACT = {"id": "portotify.effect.refund", "version": "1"}

# Field checks: a regular expression the whole text must match, a tuple of allowed texts, or a function. "?" in front of a field
# name allows null.
_ID, _CODE = r"[A-Za-z0-9._:\-]{1,128}", r"[A-Z][A-Z_]{2,63}"
_HASH, _UUID = r"[0-9a-f]{64}", r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_TIME_TEXT = r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]{6})?\+00:00"


def _TIME(value) -> bool:
    """A UTC instant that exists in the calendar."""
    match = re.fullmatch(_TIME_TEXT, value) if type(value) is str else None
    if match is None:
        return False
    year, month, day = (int(match.group(n)) for n in (1, 2, 3))
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    return year >= 1 and 1 <= month <= 12 and 1 <= day <= (31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[month - 1]


def _amount(value) -> bool:
    return type(value) is int and 0 <= value <= 10**15


def _code_list(value) -> bool:
    return (type(value) is list and len(value) <= 32 and all(type(c) is str and re.fullmatch(_CODE, c) for c in value)
            and len(set(value)) == len(value))


def _field_names(value) -> bool:
    known = ("amount_minor", "currency", "on_behalf_of", "order_id")
    return type(value) is list and all(type(f) is str and f in known for f in value) and value == sorted(set(value))


_GRANT_FIELDS = {"grant_id": _ID, "valid_until": _TIME, "?revoked_at": _TIME}
_EFFECT_FIELDS = {
    "contract": _ID, "contract_version": _ID, "statement": _ID, "event": _CODE, "evidence_id": _UUID, "tenant_id": _ID,
    "effect_contract": {"id": _ID, "version": _ID},
    "permit_id": _ID,
    "effect": {"action": ("refund",), "amount_minor": _amount, "currency": r"[A-Z]{3}",
               "binding_scheme": ("portotify-effect-binding-v1",), "binding_commitment": _HASH},
    "observed_at": _TIME,
    "predecessor": {"state": ("ROOT", "LINKED", "UNSIGNED_PREDECESSOR"), "?evidence_id": _UUID, "?record_sha256": _HASH},
}
_EFFECT_DETAIL = {
    "EFFECT_DECISION": {
        "decision": ("PERMIT_ISSUED", "POLICY_BLOCK", "REVIEW_REQUIRED"),
        "dimensions": {"data": ("DECLARED_ONLY", "INCONSISTENT"),
                       "policy": ("SATISFIED", "VIOLATED", "REQUIRES_HUMAN", "NOT_EVALUATED"),
                       "authority": ("GRANTED", "DENIED"), "freshness": ("CURRENT", "NOT_CURRENT")},
        "reason_codes": _code_list, "policy": {"id": _ID, "version": _ID, "sha256": _HASH},
        "fact_provenance": ("DECLARED_ONLY",), "proposal_origin": ("NOT_BOUND",), "requester_api_key_id": _ID,
        "?executor_api_key_id": _ID, "?grant_id": _ID, "issued_at": _TIME, "?expires_at": _TIME},
    "HUMAN_DECISION": {
        "outcome": ("APPROVED", "REJECTED"), "reason_code": _CODE, "decided_by_operator_user_id": _ID,
        "decided_via": ("CLERK", "OIDC", "PERSONNEL_DEVICE"), "?personnel_api_key_id": _ID, "approver_grant_id": _ID,
        "approver_grant_issued_by_operator_user_id": _ID, "?approved_permit_id": _ID, "decided_at": _TIME},
    "EFFECT_CONSUMED": {"consumption_id": _ID, "executor_api_key_id": _ID, "grant": _GRANT_FIELDS, "consumed_at": _TIME},
    "EFFECT_REFUSED": {"attempted": ("CONSUME", "APPROVE", "REJECT"), "reason_code": _CODE,
                       "principal": {"kind": ("EXECUTOR_API_KEY", "OPERATOR_USER"), "id": _ID},
                       "mismatched_fields": _field_names, "?grant": _GRANT_FIELDS},
}
_AUTHORITY_REASONS = {"AUTHORITY_NOT_CURRENT", "OPERATOR_NOT_LIVE", "EXECUTOR_KEY_NOT_CURRENT", "EFFECT_MISMATCH"}
_REFUSAL_REASONS = {
    "CONSUME": _AUTHORITY_REASONS | {"PERMIT_EXPIRED", "PERMIT_ALREADY_CONSUMED", "EXECUTOR_NOT_AUTHORIZED",
                                     "PERMIT_NOT_CONSUMABLE"},
    "APPROVE": _AUTHORITY_REASONS | {"APPROVER_AUTHORITY_REQUIRED", "REVIEW_NOT_APPROVABLE", "REVIEW_EXPIRED", "POLICY_CHANGED"},
    "REJECT": {"APPROVER_AUTHORITY_REQUIRED"},
}


def _check_fields(value, spec, path: str) -> None:
    if type(spec) is dict:
        if type(value) is not dict or set(value) != {name.lstrip("?") for name in spec}:
            raise VerificationFailure(f"payload_shape:{path}")
        for name, sub in spec.items():
            field = name.lstrip("?")
            if value[field] is not None or field == name:
                _check_fields(value[field], sub, f"{path}.{field}")
        return
    if type(spec) is str:
        ok = type(value) is str and re.fullmatch(spec, value) is not None
    elif type(spec) is tuple:
        ok = type(value) is str and value in spec
    else:
        ok = spec(value)
    if not ok:
        raise VerificationFailure(f"payload_shape:{path}")


def _when(text: str) -> tuple:
    """A comparable form of a checked UTC instant."""
    return text[:19], int(text[20:26]) if "." in text else 0


def _in_force(grant: dict, at: tuple) -> bool:
    return grant["revoked_at"] is None and _when(grant["valid_until"]) > at


def check_effect_payload(payload) -> None:
    """Raise unless the payload is exactly one statement of contract v1 (shape and internal consistency)."""
    if type(payload) is not dict:
        raise VerificationFailure("payload_shape:payload")
    for name, (expected, reason) in _EFFECT_STATEMENT.items():
        if payload.get(name) != expected:
            raise VerificationFailure(reason)
    event = payload.get("event")
    if type(event) is not str or event not in _EFFECT_DETAIL:
        raise VerificationFailure("event_unknown")
    _check_fields(payload, {**_EFFECT_FIELDS, "detail": _EFFECT_DETAIL[event]}, "payload")
    if payload["effect_contract"] != _EFFECT_CONTRACT:
        raise VerificationFailure("effect_contract_unsupported")

    def rule(name: str, ok: bool) -> None:
        if not ok:
            raise VerificationFailure(f"event_inconsistent:{name}")

    link, detail, at = payload["predecessor"], payload["detail"], _when(payload["observed_at"])
    present = {link["evidence_id"] is not None, link["record_sha256"] is not None}
    rule("predecessor", present == {link["state"] == "LINKED"})
    for name in ("issued_at", "decided_at", "consumed_at"):
        rule("time", name not in detail or _when(detail[name]) <= at)
    if event == "EFFECT_DECISION":
        by_person = "HUMAN_APPROVED" in detail["reason_codes"]
        rule("predecessor", link["state"] == ("LINKED" if by_person else "ROOT"))
        got = detail["dimensions"]
        rule("human_approval", got["policy"] == "REQUIRES_HUMAN" or not by_person)
        failed = (got["data"] != "DECLARED_ONLY" or got["policy"] not in ("SATISFIED", "REQUIRES_HUMAN")
                  or got["authority"] != "GRANTED" or got["freshness"] != "CURRENT")
        waits = got["policy"] == "REQUIRES_HUMAN" and not by_person
        rule("decision_dimensions",
             detail["decision"] == ("POLICY_BLOCK" if failed else "REVIEW_REQUIRED" if waits else "PERMIT_ISSUED"))
        issued = detail["decision"] == "PERMIT_ISSUED"
        rule("reason_codes", issued or len(detail["reason_codes"]) > 0)
        rule("issued_binding", {detail[f] is not None for f in ("executor_api_key_id", "grant_id", "expires_at")} == {issued})
        if issued:
            rule("amount", payload["effect"]["amount_minor"] > 0)
            rule("expiry", _when(detail["expires_at"]) > at)
            rule("separate_principals", detail["executor_api_key_id"] != detail["requester_api_key_id"])
        return
    rule("predecessor", link["state"] != "ROOT")
    if event == "HUMAN_DECISION":
        new_permit = detail["approved_permit_id"]
        rule("approved_permit", (new_permit is None) == (detail["outcome"] == "REJECTED"))
        rule("approved_permit", new_permit != payload["permit_id"])
        rule("decided_via", (detail["personnel_api_key_id"] is None) == (detail["decided_via"] != "PERSONNEL_DEVICE"))
    elif event == "EFFECT_CONSUMED":
        rule("grant_not_current", _in_force(detail["grant"], at))
    else:
        reason = detail["reason_code"]
        rule("refusal_reason", reason in _REFUSAL_REASONS[detail["attempted"]])
        rule("principal", detail["principal"]["kind"]
             == ("EXECUTOR_API_KEY" if detail["attempted"] == "CONSUME" else "OPERATOR_USER"))
        rule("mismatched_fields", (len(detail["mismatched_fields"]) > 0) == (reason == "EFFECT_MISMATCH"))
        if reason == "AUTHORITY_NOT_CURRENT" and detail["grant"] is not None:
            rule("grant_current", not _in_force(detail["grant"], at))


def _follows(child: dict, parent: dict) -> bool:
    """Whether the parent statement can stand directly before the child statement."""
    now, was = child["detail"], parent["detail"]
    if child["event"] == "EFFECT_DECISION":                       # a permit issued by a person's approval
        return (parent["event"], was.get("outcome"), was.get("approved_permit_id")) == (
            "HUMAN_DECISION", "APPROVED", child["permit_id"])
    if parent["permit_id"] != child["permit_id"]:
        return False
    reason = now.get("reason_code") if child["event"] == "EFFECT_REFUSED" else None
    if reason == "PERMIT_ALREADY_CONSUMED":
        return parent["event"] == "EFFECT_CONSUMED" and was["executor_api_key_id"] == now["principal"]["id"]
    if parent["event"] != "EFFECT_DECISION":
        return False
    decision, at = was["decision"], _when(child["observed_at"])
    if child["event"] == "HUMAN_DECISION":
        return decision == "REVIEW_REQUIRED"
    if child["event"] == "EFFECT_CONSUMED":
        return (decision == "PERMIT_ISSUED" and was["grant_id"] == now["grant"]["grant_id"]
                and was["executor_api_key_id"] == now["executor_api_key_id"] and at < _when(was["expires_at"]))
    if decision == "PERMIT_ISSUED" and now["grant"] is not None and now["grant"]["grant_id"] != was["grant_id"]:
        return False
    if now["attempted"] != "CONSUME":
        return decision == "REVIEW_REQUIRED" or reason in ("REVIEW_NOT_APPROVABLE", "APPROVER_AUTHORITY_REQUIRED")
    if reason == "PERMIT_NOT_CONSUMABLE" or decision != "PERMIT_ISSUED":
        return reason == "PERMIT_NOT_CONSUMABLE" and decision != "PERMIT_ISSUED"
    if reason == "PERMIT_EXPIRED":
        return at >= _when(was["expires_at"])
    same_executor = was["executor_api_key_id"] == now["principal"]["id"]
    return same_executor != (reason == "EXECUTOR_NOT_AUTHORIZED")


def _row_time(payload: dict):
    """When the attested row was written, or None for a refusal (which attests no row)."""
    detail = payload["detail"]
    return next((_when(detail[name]) for name in ("issued_at", "decided_at", "consumed_at") if name in detail), None)


def _older(child: dict, parent: dict) -> bool:
    if _when(child["observed_at"]) < _when(parent["observed_at"]):
        return True
    row, parent_row = _row_time(child), _row_time(parent)
    return row is not None and parent_row is not None and row < parent_row


def _check_together(payloads: list) -> None:
    """Valid records that can not all be true: an approval without the permit it issued, or a refusal the others rule out."""
    decisions = {p["permit_id"] for p in payloads if p["event"] == "EFFECT_DECISION"}
    consumed = {p["permit_id"]: _when(p["observed_at"]) for p in payloads if p["event"] == "EFFECT_CONSUMED"}
    decided = {p["permit_id"]: _when(p["observed_at"]) for p in payloads if p["event"] == "HUMAN_DECISION"}
    for p in payloads:
        detail = p["detail"]
        if p["event"] == "HUMAN_DECISION" and detail["outcome"] == "APPROVED" and detail["approved_permit_id"] not in decisions:
            raise VerificationFailure("chain_approved_permit_missing")
        if p["event"] != "EFFECT_REFUSED":
            continue
        reason = detail["reason_code"]
        if detail["attempted"] == "CONSUME":                      # what the API checks before "already consumed" stays possible
            end, possible = consumed.get(p["permit_id"]), ("EXECUTOR_NOT_AUTHORIZED", "EFFECT_MISMATCH", "PERMIT_ALREADY_CONSUMED")
            never = ("PERMIT_EXPIRED", "AUTHORITY_NOT_CURRENT", "PERMIT_NOT_CONSUMABLE")      # an expiry or revocation is final
        else:
            end, possible = decided.get(p["permit_id"]), ("APPROVER_AUTHORITY_REQUIRED",)
            never = ("REVIEW_EXPIRED", "REVIEW_NOT_APPROVABLE")
        if end is not None and (reason in never or (reason not in possible and _when(p["observed_at"]) > end)):
            raise VerificationFailure("chain_contradiction")


def _sha256_hex(data: bytes) -> str:
    digest = hashes.Hash(hashes.SHA256())
    digest.update(data)
    return digest.finalize().hex()


def verify_effect_export(export: dict, public_key_text: str) -> str:
    """Verify the records of one permit chain, predecessors first. Returns the chain state, ``COMPLETE`` (every presented record
    leads back to its root decision) or ``UNSIGNED_PREDECESSOR`` (the chain starts after a row that was never signed)."""
    if not {"format", "canonicalization", "records"} <= set(export) \
            or set(export) - {"format", "canonicalization", "records", "publicKeyUrl", "notice"}:
        raise VerificationFailure("export_shape")
    if export["canonicalization"] != "PCJ-1":
        raise VerificationFailure("canonicalization_mismatch")
    if ("publicKeyUrl" in export and type(export["publicKeyUrl"]) is not str) \
            or ("notice" in export and type(export["notice"]) is not dict):
        raise VerificationFailure("export_shape")
    records = export["records"]
    if type(records) is not list or not records:
        raise VerificationFailure("records_empty")
    suite, key_id, public_key = parse_public_key_file(public_key_text)
    seen, once, starts = {}, set(), set()
    first = None
    for record in records:
        if type(record) is not dict or set(record) != {"signedPayload", "signature", "signatureSuite", "keyId"}:
            raise VerificationFailure("record_shape")
        if record["signatureSuite"] != SUPPORTED_SUITE:
            raise VerificationFailure("unsupported_suite")
        if suite != SUPPORTED_SUITE:
            raise VerificationFailure("public_key_suite_mismatch")
        if record["keyId"] != key_id:
            raise VerificationFailure("public_key_key_id_mismatch")
        payload, signature = record["signedPayload"], record["signature"]
        if type(signature) is not str or not _HEX128.fullmatch(signature):
            raise VerificationFailure("malformed_signature_hex")
        if type(payload) is not dict:
            raise VerificationFailure("payload_shape:payload")
        message = EFFECT_DOMAIN_TAG + pcj1(payload).encode("utf-8")
        if not ed25519_verify(public_key, message, bytes.fromhex(signature)):
            raise VerificationFailure("signature_mismatch")
        check_effect_payload(payload)
        first = first or payload
        if any(payload[name] != first[name] for name in ("tenant_id", "effect_contract", "effect")):
            raise VerificationFailure("chain_mixed_subjects")
        if payload["evidence_id"] in seen:
            raise VerificationFailure("chain_duplicate_record")
        if payload["event"] != "EFFECT_REFUSED":
            if (payload["event"], payload["permit_id"]) in once:
                raise VerificationFailure("chain_duplicate_event")
            once.add((payload["event"], payload["permit_id"]))
        link = payload["predecessor"]
        if link["state"] == "LINKED":
            if link["evidence_id"] not in seen:
                raise VerificationFailure("chain_predecessor_missing")
            parent, parent_sha256 = seen[link["evidence_id"]]
            if link["record_sha256"] != parent_sha256:
                raise VerificationFailure("chain_link_mismatch")
            if _older(payload, parent):
                raise VerificationFailure("chain_time_reversed")
            if not _follows(payload, parent):
                raise VerificationFailure("chain_link_invalid")
        else:
            starts.add((link["state"], payload["permit_id"]))
        seen[payload["evidence_id"]] = (payload, _sha256_hex(message))
    if len(starts) != 1:
        raise VerificationFailure("chain_disconnected")
    _check_together([payload for payload, _ in seen.values()])
    return "COMPLETE" if starts.pop()[0] == "ROOT" else "UNSIGNED_PREDECESSOR"


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        sys.stderr.write("usage: verify_portotify_capsule.py <evidence-export.json> <public-key.pub>\n")
        return 2
    if Ed25519PublicKey is None:
        sys.stderr.write('error: the "cryptography" package is not importable; install it '
                         '(python -m pip install "cryptography==50.0.1") and run without -S\n')
        return 2
    try:
        with open(argv[1], "rb") as handle:
            text = handle.read().decode("utf-8")
        _check_json_nesting(text)
        export = json.loads(text, object_pairs_hook=_no_duplicates)
        with open(argv[2], "rb") as handle:
            key_text = handle.read().decode("utf-8")
        if type(export) is dict and export.get("format") == EFFECT_EXPORT_FORMAT:
            chain = verify_effect_export(export, key_text)
            print(f"SIGNATURES: VERIFIED ({len(export['records'])})")
            print(f"CHAIN: {chain}")
            print("AUTHORITY: NOT_EVALUATED")
            return 0
        verify_export(export, key_text)
    except VerificationFailure as exc:
        print(f"FAILED: {exc}")
        return 1
    except RecursionError:
        # defence in depth behind the nesting bound: never a traceback, always a stable FAILED line
        print("FAILED: input_too_deeply_nested")
        return 1
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f"FAILED: input_unreadable:{type(exc).__name__}")
        return 1
    print("VERIFIED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
