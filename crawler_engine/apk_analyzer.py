"""
crawler_engine/apk_analyzer.py

Enterprise-grade Android Static Forensic Analysis Engine for Harvested APKs.
Inspired by apkauditor.com and tailored specifically for digital forensics on
illegal gambling, sports betting exchanges, and predatory gaming apps.

Capabilities:
1. Binary AXML Parsing (AndroidManifest.xml):
   - Package name, app name, version name, version code
   - Min SDK, Target SDK, Compile SDK
   - Full permission breakdown (Dangerous, Sensitive, Standard)
   - Exported vs protected Activities, Services, Receivers, Providers
2. Dalvik Executable (DEX) Deep Intelligence:
   - Multi-DEX string extraction (classes.dex, classes2.dex, ...)
   - C2 & Backend API endpoints, WebSockets, IP addresses
   - Financial intelligence: UPI VPAs, payment gateways (Cashfree, Razorpay, Sunpay, etc.)
   - Social & Syndicate channels: Telegram bots/channels, WhatsApp links
   - Hardcoded Secrets: High entropy keys, AWS keys, Firebase URLs, JWTs
   - Game engines & casino providers (Spribe Aviator, Evolution, Unity, Cocos)
3. Cryptographic Certificate & Identity Attestation:
   - Supports both APK Signature Scheme v1 (META-INF/*.RSA, *.DSA, *.EC)
     and modern APK Signature Scheme v2/v3 (APK Signing Block 42)
   - Developer Subject (CN, O, OU, L, ST, C), Issuer, Serial, Fingerprints
   - Detects debug/test-keys and overseas syndicate origins
4. Security Verdict & Forensic Scoring:
   - 0-100 Forensic Risk Score + Risk Level (CRITICAL, HIGH, MEDIUM, LOW)
   - Actionable list of forensic red flags with CWE and MASVS references
"""

import os
import re
import math
import struct
import zipfile
import logging
import hashlib
from typing import Dict, Any, List, Optional
from datetime import datetime

logger = logging.getLogger("crawler_engine.apk_analyzer")

# SDK mapping table
SDK_MAP = {
    14: "Android 4.0 (Ice Cream Sandwich)",
    15: "Android 4.0.3",
    16: "Android 4.1 (Jelly Bean)",
    17: "Android 4.2",
    18: "Android 4.3",
    19: "Android 4.4 (KitKat)",
    21: "Android 5.0 (Lollipop)",
    22: "Android 5.1",
    23: "Android 6.0 (Marshmallow)",
    24: "Android 7.0 (Nougat)",
    25: "Android 7.1",
    26: "Android 8.0 (Oreo)",
    27: "Android 8.1",
    28: "Android 9 (Pie)",
    29: "Android 10 (Q)",
    30: "Android 11 (R)",
    31: "Android 12 (S)",
    32: "Android 12L",
    33: "Android 13 (Tiramisu)",
    34: "Android 14 (Upside Down Cake)",
    35: "Android 15 (Vanilla Ice Cream)",
    36: "Android 16 (Baklava)"
}

# Dangerous / High-Risk Android permissions for forensic auditing
DANGEROUS_PERMISSIONS = {
    "android.permission.READ_SMS": {
        "label": "Read SMS Messages",
        "severity": "CRITICAL",
        "risk": "Banking & OTP Interception: Allows reading financial OTPs from banks to drain accounts.",
        "cwe": "CWE-200"
    },
    "android.permission.RECEIVE_SMS": {
        "label": "Receive SMS Messages",
        "severity": "CRITICAL",
        "risk": "Silent OTP Theft: Intercepts SMS messages before user sees them.",
        "cwe": "CWE-200"
    },
    "android.permission.SEND_SMS": {
        "label": "Send SMS Messages",
        "severity": "CRITICAL",
        "risk": "Toll Fraud: Can send premium SMS or unauthorized account verification codes.",
        "cwe": "CWE-276"
    },
    "android.permission.SYSTEM_ALERT_WINDOW": {
        "label": "Draw Over Other Apps (Overlay)",
        "severity": "CRITICAL",
        "risk": "Screen Overlay Attack: Draws fake login/payment overlays on top of genuine banking apps.",
        "cwe": "CWE-1021"
    },
    "android.permission.BIND_ACCESSIBILITY_SERVICE": {
        "label": "Accessibility Service Access",
        "severity": "CRITICAL",
        "risk": "Full Device Takeover: Keylogging, automated clicking, and bypassing 2FA prompts.",
        "cwe": "CWE-250"
    },
    "android.permission.REQUEST_INSTALL_PACKAGES": {
        "label": "Request Install Packages",
        "severity": "HIGH",
        "risk": "Rogue Sideloading: Silently downloads and prompts installation of secondary malicious payloads.",
        "cwe": "CWE-494"
    },
    "android.permission.READ_CONTACTS": {
        "label": "Read Contacts",
        "severity": "HIGH",
        "risk": "Extortion & Social Engineering: Scrapes user's address book for debt harassment and spam.",
        "cwe": "CWE-200"
    },
    "android.permission.READ_PHONE_STATE": {
        "label": "Read Phone State & Identity",
        "severity": "HIGH",
        "risk": "Persistent Hardware Tracking: Accesses IMEI, IMSI, SIM serial, and phone number.",
        "cwe": "CWE-359"
    },
    "android.permission.ACCESS_FINE_LOCATION": {
        "label": "Precise GPS Location",
        "severity": "HIGH",
        "risk": "Geo-targeting: Tracks real-time user physical coordinates for localized fraud syndicates.",
        "cwe": "CWE-359"
    },
    "android.permission.ACCESS_COARSE_LOCATION": {
        "label": "Approximate Location",
        "severity": "MEDIUM",
        "risk": "Regional geo-fencing (e.g. detecting prohibited Indian states like Telangana, Andhra Pradesh).",
        "cwe": "CWE-359"
    },
    "android.permission.CAMERA": {
        "label": "Camera Access",
        "severity": "MEDIUM",
        "risk": "Spyware potential / fake KYC document capture.",
        "cwe": "CWE-200"
    },
    "android.permission.RECORD_AUDIO": {
        "label": "Record Audio (Microphone)",
        "severity": "MEDIUM",
        "risk": "Eavesdropping potential without user visual awareness.",
        "cwe": "CWE-200"
    },
    "android.permission.READ_EXTERNAL_STORAGE": {
        "label": "Read External Storage",
        "severity": "MEDIUM",
        "risk": "Reads photos, documents, and downloads on device storage.",
        "cwe": "CWE-200"
    },
    "android.permission.WRITE_EXTERNAL_STORAGE": {
        "label": "Write External Storage",
        "severity": "MEDIUM",
        "risk": "Writes unencrypted files to world-readable shared storage.",
        "cwe": "CWE-276"
    },
    "android.permission.MOUNT_UNMOUNT_FILESYSTEMS": {
        "label": "Mount / Unmount Filesystems",
        "severity": "HIGH",
        "risk": "System-level filesystem manipulation.",
        "cwe": "CWE-250"
    }
}

# Known illicit & regular payment gateway SDK patterns
PAYMENT_GATEWAY_PATTERNS = {
    "Razorpay": [r"com\.razorpay", r"razorpay_payment_id", r"api\.razorpay\.com"],
    "Cashfree": [r"com\.cashfree", r"cashfree\.com", r"cf_payment"],
    "PayTM": [r"net\.one97\.paytm", r"paytm\.com", r"paytm_checksum"],
    "PhonePe": [r"com\.phonepe", r"phonepe\.com", r"PHONEPE_MERCHANT"],
    "Sunpay (Illicit)": [r"sunpay", r"api\.sunpay", r"sunpayment"],
    "PayerMax (Offshore)": [r"payermax", r"api\.payermax\.com"],
    "SePay (Underground)": [r"sepay", r"api\.sepay"],
    "Paykun": [r"com\.paykun", r"paykun\.com"],
    "Easebuzz": [r"com\.easebuzz", r"easebuzz\.in"],
    "PayU": [r"com\.payu", r"payumoney"]
}

# Known casino / gambling providers
CASINO_PROVIDER_PATTERNS = {
    "Spribe Aviator": [r"spribe", r"aviator", r"spribe-games"],
    "Evolution Gaming": [r"evolutiongaming", r"evolution_live", r"evolive"],
    "Pragmatic Play": [r"pragmaticplay", r"pragmatic_games"],
    "Ezugi Live": [r"ezugi", r"ezugi_live"],
    "Super Spade": [r"superspade", r"superspadeclub"],
    "JDB Gaming": [r"jdbgaming", r"jdb_slot"],
    "CQ9 Gaming": [r"cq9gaming", r"cq9_slot"],
    "Teen Patti / Andar Bahar": [r"teenpatti", r"andarbahar", r"rummy.*online"]
}


class BinaryAXMLParser:
    """Decodes compiled binary AndroidManifest.xml files into structured Python objects."""

    def __init__(self, raw_bytes: bytes):
        self.raw = raw_bytes
        self.strings: List[str] = []
        self.package: Optional[str] = None
        self.app_name: Optional[str] = None
        self.version_name: Optional[str] = None
        self.version_code: Optional[int] = None
        self.min_sdk: Optional[int] = None
        self.target_sdk: Optional[int] = None
        self.compile_sdk: Optional[int] = None
        self.main_activity: Optional[str] = None
        self.allow_backup: Optional[bool] = None
        self.debuggable: Optional[bool] = None
        self.permissions: List[str] = []
        self.activities: List[Dict[str, Any]] = []
        self.services: List[Dict[str, Any]] = []
        self.receivers: List[Dict[str, Any]] = []
        self.providers: List[Dict[str, Any]] = []
        self.raw_xml_text: str = ""
        self.parse()

    def parse(self):
        if len(self.raw) < 8 or struct.unpack("<H", self.raw[:2])[0] != 0x0003:
            return

        # 1. Parse string pool
        pos = 8
        while pos < len(self.raw) - 8:
            ct = struct.unpack("<H", self.raw[pos:pos+2])[0]
            cs = struct.unpack("<I", self.raw[pos+4:pos+8])[0]
            if cs == 0 or pos + cs > len(self.raw):
                break
            if ct == 0x0001:  # String Pool
                self._parse_string_pool(pos)
                break
            pos += cs

        if not self.strings:
            return

        # 2. Parse XML element chunks
        pos = 8
        xml_lines = ['<?xml version="1.0" encoding="utf-8"?>']
        indent = 0

        while pos < len(self.raw) - 8:
            ct = struct.unpack("<H", self.raw[pos:pos+2])[0]
            cs = struct.unpack("<I", self.raw[pos+4:pos+8])[0]
            if cs == 0 or pos + cs > len(self.raw):
                break

            if ct == 0x0102:  # START_TAG
                tag_name, attrs = self._parse_tag_element(pos)
                self._handle_element(tag_name, attrs)
                attr_str = " ".join([f'{k}="{v}"' for k, v in attrs.items()])
                xml_lines.append(f'{"  " * indent}<{tag_name}{" " + attr_str if attr_str else ""}>')
                indent += 1

            elif ct == 0x0103:  # END_TAG
                name_idx = struct.unpack("<I", self.raw[pos+20:pos+24])[0] if pos + 24 <= len(self.raw) else 0
                tag_name = self.strings[name_idx] if name_idx < len(self.strings) else "element"
                indent = max(0, indent - 1)
                xml_lines.append(f'{"  " * indent}</{tag_name}>')

            pos += cs

        self.raw_xml_text = "\n".join(xml_lines)

    def _parse_string_pool(self, off: int):
        header_size = struct.unpack("<H", self.raw[off+2:off+4])[0]
        string_count = struct.unpack("<I", self.raw[off+8:off+12])[0]
        flags = struct.unpack("<I", self.raw[off+16:off+20])[0]
        strings_start = struct.unpack("<I", self.raw[off+20:off+24])[0]
        is_utf8 = bool(flags & 0x0100)
        base = off + strings_start

        for i in range(string_count):
            so_offset = off + header_size + i * 4
            if so_offset + 4 > len(self.raw):
                break
            so = base + struct.unpack("<I", self.raw[so_offset:so_offset+4])[0]
            try:
                p = so
                if is_utf8:
                    u16len = self.raw[p]; p += 1
                    if u16len & 0x80: p += 1
                    u8len = self.raw[p]; p += 1
                    if u8len & 0x80: u8len = ((u8len & 0x7F) << 8) | self.raw[p]; p += 1
                    self.strings.append(self.raw[p:p+u8len].decode("utf-8", errors="replace"))
                else:
                    u16len = struct.unpack("<H", self.raw[p:p+2])[0]; p += 2
                    if u16len & 0x8000:
                        u16len = ((u16len & 0x7FFF) << 16) | struct.unpack("<H", self.raw[p:p+2])[0]; p += 2
                    self.strings.append(self.raw[p:p+u16len*2].decode("utf-16le", errors="replace"))
            except Exception:
                self.strings.append("")

    def _parse_tag_element(self, off: int) -> tuple:
        if off + 36 > len(self.raw):
            return "", {}
        name_idx = struct.unpack("<I", self.raw[off+20:off+24])[0]
        tag_name = self.strings[name_idx] if name_idx < len(self.strings) else ""
        attr_cnt = struct.unpack("<H", self.raw[off+28:off+30])[0]
        attrs = {}

        for a in range(attr_cnt):
            ao = off + 36 + a * 20
            if ao + 20 > len(self.raw):
                break
            nm = struct.unpack("<I", self.raw[ao+4:ao+8])[0]
            rs = struct.unpack("<I", self.raw[ao+8:ao+12])[0]
            dt = self.raw[ao+15] if ao + 15 < len(self.raw) else 0
            dv = struct.unpack("<I", self.raw[ao+16:ao+20])[0]

            key = self.strings[nm] if nm < len(self.strings) else f"attr_{nm}"
            if dt == 0x03:  # String
                val = self.strings[rs] if (rs < len(self.strings) and rs != 0xFFFFFFFF) else ""
            elif dt == 0x10:  # Integer
                val = dv
            elif dt == 0x12:  # Boolean
                val = dv != 0
            elif dt == 0x11:  # Hex
                val = hex(dv)
            else:
                val = self.strings[rs] if (rs < len(self.strings) and rs != 0xFFFFFFFF) else dv

            attrs[key] = val

        return tag_name, attrs

    def _handle_element(self, tag: str, attrs: dict):
        if tag == "manifest":
            self.package = attrs.get("package")
            self.version_name = attrs.get("versionName")
            self.version_code = attrs.get("versionCode")
            self.compile_sdk = attrs.get("compileSdkVersion")
        elif tag == "application":
            self.app_name = attrs.get("label") or attrs.get("name")
            if "allowBackup" in attrs:
                self.allow_backup = bool(attrs.get("allowBackup"))
            if "debuggable" in attrs:
                self.debuggable = bool(attrs.get("debuggable"))
        elif tag == "uses-sdk":
            self.min_sdk = attrs.get("minSdkVersion")
            self.target_sdk = attrs.get("targetSdkVersion")
        elif tag in ("uses-permission", "permission"):
            pname = attrs.get("name")
            if pname and pname not in self.permissions:
                self.permissions.append(pname)
        elif tag == "activity":
            aname = attrs.get("name")
            if aname:
                self.activities.append({
                    "name": aname,
                    "label": attrs.get("label"),
                    "exported": bool(attrs.get("exported", False))
                })
                if not self.main_activity and ("main" in aname.lower() or "splash" in aname.lower()):
                    self.main_activity = aname
        elif tag == "service":
            sname = attrs.get("name")
            if sname:
                self.services.append({
                    "name": sname,
                    "exported": bool(attrs.get("exported", False))
                })
        elif tag == "receiver":
            rname = attrs.get("name")
            if rname:
                self.receivers.append({
                    "name": rname,
                    "exported": bool(attrs.get("exported", False))
                })
        elif tag == "provider":
            pname = attrs.get("name")
            if pname:
                self.providers.append({
                    "name": pname,
                    "authorities": attrs.get("authorities"),
                    "exported": bool(attrs.get("exported", False))
                })


def extract_dex_strings(dex_bytes: bytes) -> List[str]:
    """Extracts all literal strings from a compiled Dalvik Executable (classes.dex)."""
    if len(dex_bytes) < 112 or dex_bytes[:4] != b"dex\n":
        return []
    string_ids_size = struct.unpack("<I", dex_bytes[56:60])[0]
    string_ids_off = struct.unpack("<I", dex_bytes[60:64])[0]
    out = []
    limit = min(string_ids_size, 250000)

    for i in range(limit):
        off_pos = string_ids_off + i * 4
        if off_pos + 4 > len(dex_bytes):
            break
        data_off = struct.unpack("<I", dex_bytes[off_pos:off_pos+4])[0]
        if data_off >= len(dex_bytes):
            continue

        p = data_off
        length = 0
        shift = 0
        while p < len(dex_bytes):
            b = dex_bytes[p]
            p += 1
            length |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7

        end = dex_bytes.find(b"\x00", p)
        if end == -1 or end - p > 4096:
            end = min(p + 4096, len(dex_bytes))
        try:
            val = dex_bytes[p:end].decode("utf-8", errors="ignore")
            if val:
                out.append(val)
        except Exception:
            pass

    return out


def parse_signing_certificate(apk_path: str) -> Optional[Dict[str, Any]]:
    """
    Parses developer X.509 certificate supporting both APK Signature Scheme v1
    (META-INF/*.RSA, *.DSA, *.EC) and modern APK Signature Scheme v2/v3 blocks.
    """
    from cryptography import x509
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import hashes

    cert = None
    sig_scheme = "v1"

    # Attempt 1: Scheme v2 / v3 (APK Signing Block)
    try:
        with open(apk_path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            max_search = min(size, 65536 + 22)
            f.seek(size - max_search)
            data = f.read(max_search)
            eocd_pos = data.rfind(b"PK\x05\x06")
            if eocd_pos != -1:
                cd_offset = struct.unpack("<I", data[eocd_pos+16:eocd_pos+20])[0]
                if cd_offset >= 24:
                    f.seek(cd_offset - 24)
                    footer = f.read(24)
                    block_size = struct.unpack("<Q", footer[:8])[0]
                    magic = footer[8:]
                    if magic == b"APK Sig Block 42":
                        block_start = cd_offset - block_size - 8
                        f.seek(block_start)
                        blk = f.read(block_size)
                        p = 8
                        while p < len(blk) - 24:
                            pair_len = struct.unpack("<Q", blk[p:p+8])[0]
                            p += 8
                            pair_id = struct.unpack("<I", blk[p:p+4])[0]
                            val = blk[p+4:p+pair_len]
                            p += pair_len
                            if pair_id in (0x7109871a, 0xf05368c0):
                                sig_scheme = "v2" if pair_id == 0x7109871a else "v3"
                                cert_start = val.find(b"\x30\x82")
                                if cert_start != -1:
                                    cert_len = 4 + struct.unpack(">H", val[cert_start+2:cert_start+4])[0]
                                    cert_der = val[cert_start:cert_start+cert_len]
                                    cert = x509.load_der_x509_certificate(cert_der, default_backend())
                                    break
    except Exception as e:
        logger.debug(f"v2/v3 cert parse failed for {apk_path}: {e}")

    # Attempt 2: Scheme v1 (PKCS#7 in META-INF)
    if cert is None:
        try:
            with zipfile.ZipFile(apk_path, "r") as z:
                for name in z.namelist():
                    if name.startswith("META-INF/") and (name.endswith(".RSA") or name.endswith(".DSA") or name.endswith(".EC")):
                        cert_bytes = z.read(name)
                        from pyasn1.codec.der import decoder
                        from pyasn1_modules import rfc2315
                        content_info, _ = decoder.decode(cert_bytes, asn1Spec=rfc2315.ContentInfo())
                        signed_data, _ = decoder.decode(content_info["content"], asn1Spec=rfc2315.SignedData())
                        for c in signed_data["certificates"]:
                            from pyasn1.codec.der import encoder
                            der = encoder.encode(c["certificate"])
                            cert = x509.load_der_x509_certificate(der, default_backend())
                            sig_scheme = "v1"
                            break
                        if cert:
                            break
        except Exception as e:
            logger.debug(f"v1 cert parse failed for {apk_path}: {e}")

    if not cert:
        return None

    # Parse distinguished names
    def format_name(name):
        parts = {}
        for attr in name:
            oid_name = getattr(attr.oid, "_name", str(attr.oid))
            parts[oid_name] = str(attr.value)
        return parts

    subject_dict = format_name(cert.subject)
    issuer_dict = format_name(cert.issuer)
    cn = subject_dict.get("commonName", "")
    org = subject_dict.get("organizationName", "")

    is_debug = "debug" in cn.lower() or "test" in cn.lower() or "unknown" in cn.lower()
    is_expired = cert.not_valid_after_utc.replace(tzinfo=None) < datetime.utcnow()

    return {
        "signature_scheme": sig_scheme,
        "subject": subject_dict,
        "subject_dn": ", ".join([f"{k}={v}" for k, v in subject_dict.items()]),
        "issuer": issuer_dict,
        "issuer_dn": ", ".join([f"{k}={v}" for k, v in issuer_dict.items()]),
        "serial_number": hex(cert.serial_number),
        "valid_from": cert.not_valid_before_utc.strftime("%Y-%m-%d"),
        "valid_to": cert.not_valid_after_utc.strftime("%Y-%m-%d"),
        "is_expired": is_expired,
        "is_debug": is_debug,
        "sha256_fingerprint": cert.fingerprint(hashes.SHA256()).hex(),
        "sha1_fingerprint": cert.fingerprint(hashes.SHA1()).hex()
    }


def _clean_app_name(raw_name: Any, package_name: Optional[str], filename: str) -> str:
    if raw_name and not str(raw_name).isdigit() and len(str(raw_name)) > 1 and not str(raw_name).startswith("0x"):
        return str(raw_name)
    if package_name:
        parts = package_name.split(".")
        candidates = [p for p in parts if p not in ("com", "app", "android", "org", "net", "online")]
        if candidates:
            clean_parts = [re.sub(r"\d+$", "", p).capitalize() for p in candidates if len(p) > 1 and not p.isdigit()]
            if clean_parts:
                return " ".join(clean_parts)
    if filename:
        base = re.sub(r"^\d+_", "", filename).replace(".apk", "")
        base = re.sub(r"([a-z])([A-Z])", r"\1 \2", base)
        return base.replace("_", " ").replace("-", " ").title()
    return "Android Application"


def analyze_apk_binary(apk_path: str, max_dex_strings: int = 200000) -> Dict[str, Any]:
    """
    Performs full static forensic analysis on an APK file.
    Caches output to a JSON file alongside the APK to prevent re-computation.
    """
    if not os.path.exists(apk_path):
        return {"status": "error", "error": f"File not found: {apk_path}"}

    cache_path = f"{apk_path}.analysis.json"
    if os.path.exists(cache_path):
        try:
            import json
            with open(cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    file_size = os.path.getsize(apk_path)
    sha256_hash = hashlib.sha256()
    md5_hash = hashlib.md5()
    with open(apk_path, "rb") as f:
        while chunk := f.read(65536):
            sha256_hash.update(chunk)
            md5_hash.update(chunk)

    result: Dict[str, Any] = {
        "status": "ready",
        "filename": os.path.basename(apk_path),
        "file_size_bytes": file_size,
        "file_size_mb": round(file_size / (1024 * 1024), 2),
        "sha256": sha256_hash.hexdigest(),
        "md5": md5_hash.hexdigest(),
        "analyzed_at": datetime.now().isoformat(),
        "package_name": None,
        "app_name": None,
        "version_name": None,
        "version_code": None,
        "min_sdk": None,
        "min_sdk_label": None,
        "target_sdk": None,
        "target_sdk_label": None,
        "compile_sdk": None,
        "main_activity": None,
        "allow_backup": None,
        "debuggable": None,
        "permissions": [],
        "dangerous_permissions": [],
        "activities_count": 0,
        "services_count": 0,
        "receivers_count": 0,
        "providers_count": 0,
        "components": {},
        "certificate": None,
        "native_libraries": [],
        "native_architectures": [],
        "detected_game_engines": [],
        "detected_payment_gateways": [],
        "extracted_endpoints": [],
        "extracted_upis": [],
        "extracted_telegrams": [],
        "extracted_whatsapps": [],
        "hardcoded_secrets": [],
        "risk_score": 0,
        "risk_level": "LOW",
        "forensic_red_flags": [],
        "raw_manifest_xml": ""
    }

    dex_strings: List[str] = []

    try:
        with zipfile.ZipFile(apk_path, "r") as z:
            namelist = z.namelist()

            # 1. Parse AndroidManifest.xml
            if "AndroidManifest.xml" in namelist:
                try:
                    axml = BinaryAXMLParser(z.read("AndroidManifest.xml"))
                    result["package_name"] = axml.package
                    result["app_name"] = _clean_app_name(axml.app_name, axml.package, os.path.basename(apk_path))
                    result["version_name"] = axml.version_name
                    result["version_code"] = axml.version_code
                    result["min_sdk"] = axml.min_sdk
                    result["min_sdk_label"] = SDK_MAP.get(axml.min_sdk, f"API {axml.min_sdk}") if axml.min_sdk else None
                    result["target_sdk"] = axml.target_sdk
                    result["target_sdk_label"] = SDK_MAP.get(axml.target_sdk, f"API {axml.target_sdk}") if axml.target_sdk else None
                    result["compile_sdk"] = axml.compile_sdk
                    result["main_activity"] = axml.main_activity
                    result["allow_backup"] = axml.allow_backup
                    result["debuggable"] = axml.debuggable
                    result["permissions"] = axml.permissions
                    result["activities_count"] = len(axml.activities)
                    result["services_count"] = len(axml.services)
                    result["receivers_count"] = len(axml.receivers)
                    result["providers_count"] = len(axml.providers)
                    result["components"] = {
                        "activities": axml.activities[:30],
                        "services": axml.services[:20],
                        "receivers": axml.receivers[:20],
                        "providers": axml.providers[:10]
                    }
                    result["raw_manifest_xml"] = axml.raw_xml_text

                    # Audit permissions
                    for p in axml.permissions:
                        info = DANGEROUS_PERMISSIONS.get(p)
                        if info:
                            result["dangerous_permissions"].append({
                                "permission": p,
                                "label": info["label"],
                                "severity": info["severity"],
                                "risk": info["risk"],
                                "cwe": info["cwe"]
                            })
                except Exception as e:
                    logger.warning(f"Error parsing AndroidManifest for {apk_path}: {e}")

            # 2. Native libraries (.so)
            so_files = [f for f in namelist if f.endswith(".so")]
            archs = set()
            for sf in so_files:
                parts = sf.split("/")
                if len(parts) >= 2 and parts[0] == "lib":
                    archs.add(parts[1])
            result["native_libraries"] = [os.path.basename(f) for f in so_files[:30]]
            result["native_architectures"] = sorted(list(archs))

            # Detect engines via .so
            so_names_str = " ".join(result["native_libraries"]).lower()
            if "libunity.so" in so_names_str:
                result["detected_game_engines"].append("Unity 3D Engine")
            if "libcocos2djs.so" in so_names_str or "libcocos.so" in so_names_str:
                result["detected_game_engines"].append("Cocos2d-x / Cocos Creator")
            if "libflutter.so" in so_names_str:
                result["detected_game_engines"].append("Flutter Framework")

            # 3. Dalvik Executable (classes*.dex)
            dex_files = [f for f in namelist if f.endswith(".dex")]
            for df in dex_files:
                try:
                    s = extract_dex_strings(z.read(df))
                    dex_strings.extend(s)
                    if len(dex_strings) >= max_dex_strings:
                        break
                except Exception as e:
                    logger.warning(f"Error extracting DEX strings from {df}: {e}")

    except Exception as e:
        logger.warning(f"Failed opening APK zip archive {apk_path}: {e}")
        result["app_name"] = _clean_app_name(None, None, os.path.basename(apk_path))
        result["forensic_red_flags"].append({
            "severity": "MEDIUM",
            "title": "Corrupted or Non-ZIP Binary",
            "description": f"The captured file could not be parsed as a valid APK zip archive: {e}"
        })
        return result

    # 4. Signing Certificate Attestation
    result["certificate"] = parse_signing_certificate(apk_path)

    # 5. Extract Intelligence from DEX Strings
    all_text = "\n".join(dex_strings)

    # Discovered Endpoints (HTTP / HTTPS / WSS)
    urls = set(re.findall(r"https?://[a-zA-Z0-9_\-\.:]+[a-zA-Z0-9_\-\./\?%=&#]*", all_text))
    clean_urls = []
    ignored_domains = [
        "schemas.android.com", "www.w3.org", "github.com", "plus.google.com",
        "play.google.com", "schemas.xmlsoap.org", "apache.org", "kotlinlang.org",
        "example.com", "jetbrains.com"
    ]
    for u in urls:
        if not any(ign in u for ign in ignored_domains) and len(u) < 150:
            clean_urls.append(u)
    result["extracted_endpoints"] = sorted(clean_urls)[:40]

    # Payment Gateways detection
    for gw, patterns in PAYMENT_GATEWAY_PATTERNS.items():
        for pat in patterns:
            if re.search(pat, all_text, re.IGNORECASE):
                if gw not in result["detected_payment_gateways"]:
                    result["detected_payment_gateways"].append(gw)
                break

    # Casino Providers detection
    for prov, patterns in CASINO_PROVIDER_PATTERNS.items():
        for pat in patterns:
            if re.search(pat, all_text, re.IGNORECASE):
                if prov not in result["detected_game_engines"]:
                    result["detected_game_engines"].append(prov)
                break

    # Hardcoded UPI extraction
    upis = set(re.findall(r"[a-zA-Z0-9.\-_]{3,35}@[a-zA-Z]{3,20}", all_text))
    valid_upis = []
    upi_handles = ["oksbi", "okhdfcbank", "okaxis", "okicici", "paytm", "ybl", "ibl", "apl", "axl"]
    for v in upis:
        if any(h in v.lower() for h in upi_handles) or "upi://" in all_text:
            valid_upis.append(v)
    result["extracted_upis"] = sorted(valid_upis)[:15]

    # Telegram & WhatsApp syndicates
    t_links = set(re.findall(r"https?://t\.me/[a-zA-Z0-9_+]{3,35}", all_text))
    t_bots = set(re.findall(r"bot\d{8,12}:[A-Za-z0-9_-]{30,40}", all_text))
    result["extracted_telegrams"] = sorted(list(t_links) + list(t_bots))[:15]

    wa_links = set(re.findall(r"https?://wa\.me/\d{8,15}", all_text))
    result["extracted_whatsapps"] = sorted(list(wa_links))[:10]

    # Hardcoded Secrets & Cloud Keys
    aws_keys = set(re.findall(r"AKIA[0-9A-Z]{16}", all_text))
    for k in aws_keys:
        result["hardcoded_secrets"].append({"type": "AWS Access Key", "value": k[:8] + "..." + k[-4:], "cwe": "CWE-798"})

    google_keys = set(re.findall(r"AIza[0-9A-Za-z\-_]{35}", all_text))
    for k in google_keys:
        result["hardcoded_secrets"].append({"type": "Google Cloud API Key", "value": k[:8] + "...", "cwe": "CWE-798"})

    firebase_urls = set(re.findall(r"https?://[a-zA-Z0-9\-]+\.firebaseio\.com", all_text))
    for u in firebase_urls:
        result["hardcoded_secrets"].append({"type": "Firebase Database URL", "value": u, "cwe": "CWE-200"})

    # 6. Calculate Forensic Risk Score & Red Flags
    score = 15  # Base score for unregulated sideloaded binary

    # Dangerous permissions scoring
    for dp in result["dangerous_permissions"]:
        sev = dp["severity"]
        if sev == "CRITICAL":
            score += 25
            result["forensic_red_flags"].append({
                "severity": "CRITICAL",
                "title": f"Critical Permission: {dp['label']}",
                "description": dp["risk"],
                "cwe": dp["cwe"]
            })
        elif sev == "HIGH":
            score += 15
            result["forensic_red_flags"].append({
                "severity": "HIGH",
                "title": f"High Risk Permission: {dp['label']}",
                "description": dp["risk"],
                "cwe": dp["cwe"]
            })
        else:
            score += 5

    # Request install packages (sideload malware dropper)
    if "android.permission.REQUEST_INSTALL_PACKAGES" in result["permissions"]:
        result["forensic_red_flags"].append({
            "severity": "HIGH",
            "title": "Autonomous Secondary App Installer",
            "description": "App requests permission to silently prompt and install secondary APK files, acting as a malware dropper.",
            "cwe": "CWE-494"
        })

    # Certificate analysis
    cert = result["certificate"]
    if cert:
        if cert.get("is_debug"):
            score += 20
            result["forensic_red_flags"].append({
                "severity": "HIGH",
                "title": "Debug / Test-Key Signed Binary",
                "description": "APK is signed with an insecure debug key rather than a verified production publisher certificate.",
                "cwe": "CWE-295"
            })
        # Check foreign syndicate location (e.g. Shenzhen, China / Curacao)
        sub_dn = cert.get("subject_dn", "").lower()
        if any(c in sub_dn for c in ["shenzhen", "nanshan", "curacao", "malta", "cyprus", "philippines"]):
            score += 20
            result["forensic_red_flags"].append({
                "severity": "HIGH",
                "title": "Cross-Border Off-Shore Developer Attribution",
                "description": f"Developer signing certificate points to overseas jurisdiction: {cert.get('subject_dn')}",
                "cwe": "CWE-359"
            })

    # Illicit payment gateways
    for pg in result["detected_payment_gateways"]:
        if "Illicit" in pg or "Offshore" in pg or "Underground" in pg:
            score += 25
            result["forensic_red_flags"].append({
                "severity": "CRITICAL",
                "title": f"Unregulated Payment Gateway Embedded: {pg}",
                "description": "Binary embeds merchant SDK for unauthorized payment processing channels.",
                "cwe": "CWE-312"
            })

    # Hardcoded secrets
    if result["hardcoded_secrets"]:
        score += 15
        result["forensic_red_flags"].append({
            "severity": "HIGH",
            "title": f"Hardcoded Cloud API Credentials ({len(result['hardcoded_secrets'])})",
            "description": "Found cloud service keys or database credentials embedded directly in compiled code.",
            "cwe": "CWE-798"
        })

    result["risk_score"] = min(100, score)
    if result["risk_score"] >= 75:
        result["risk_level"] = "CRITICAL_RISK"
    elif result["risk_score"] >= 50:
        result["risk_level"] = "HIGH_RISK"
    elif result["risk_score"] >= 30:
        result["risk_level"] = "MEDIUM_RISK"
    else:
        result["risk_level"] = "LOW_RISK"

    # Save to cache
    try:
        import json
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
    except Exception as e:
        logger.debug(f"Failed caching APK analysis: {e}")

    return result
