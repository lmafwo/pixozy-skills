#!/usr/bin/env python3
"""Zero-dependency Pixozy ZIP I/O helper supporting standard & WinZip AES-128/192/256 ZIPs.

Pixozy Tools exports artwork ZIPs encrypted with WinZip AES (compression method 99,
extra header 0x9901, default password "123456"). Python's stdlib `zipfile` cannot
decrypt method 99 natively, so this helper implements full WinZip AE-1/AE-2
decryption and optional WinZip AE-2 (AES-256) re-encryption using Python stdlib only
(fast `openssl` AES-ECB when available, with a pure-Python FIPS-197 AES fallback).
"""

from __future__ import annotations

import hashlib
import hmac
import os
import shutil
import struct
import subprocess
import zipfile
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

DEFAULT_PIXOZY_ZIP_PASSWORD = "123456"

# --- Pure-Python FIPS-197 AES-128/192/256 ECB fallback (zero dependencies) ---
_SBOX = (
    0x63, 0x7C, 0x77, 0x7B, 0xF2, 0x6B, 0x6F, 0xC5, 0x30, 0x01, 0x67, 0x2B, 0xFE, 0xD7, 0xAB, 0x76,
    0xCA, 0x82, 0xC9, 0x7D, 0xFA, 0x59, 0x47, 0xF0, 0xAD, 0xD4, 0xA2, 0xAF, 0x9C, 0xA4, 0x72, 0xC0,
    0xB7, 0xFD, 0x93, 0x26, 0x36, 0x3F, 0xF7, 0xCC, 0x34, 0xA5, 0xE5, 0xF1, 0x71, 0xD8, 0x31, 0x15,
    0x04, 0xC7, 0x23, 0xC3, 0x18, 0x96, 0x05, 0x9A, 0x07, 0x12, 0x80, 0xE2, 0xEB, 0x27, 0xB2, 0x75,
    0x09, 0x83, 0x2C, 0x1A, 0x1B, 0x6E, 0x5A, 0xA0, 0x52, 0x3B, 0xD6, 0xB3, 0x29, 0xE3, 0x2F, 0x84,
    0x53, 0xD1, 0x00, 0xED, 0x20, 0xFC, 0xB1, 0x5B, 0x6A, 0xCB, 0xBE, 0x39, 0x4A, 0x4C, 0x58, 0xCF,
    0xD0, 0xEF, 0xAA, 0xFB, 0x43, 0x4D, 0x33, 0x85, 0x45, 0xF9, 0x02, 0x7F, 0x50, 0x3C, 0x9F, 0xA8,
    0x51, 0xA3, 0x40, 0x8F, 0x92, 0x9D, 0x38, 0xF5, 0xBC, 0xB6, 0xDA, 0x21, 0x10, 0xFF, 0xF3, 0xD2,
    0xCD, 0x0C, 0x13, 0xEC, 0x5F, 0x97, 0x44, 0x17, 0xC4, 0xA7, 0x7E, 0x3D, 0x64, 0x5D, 0x19, 0x73,
    0x60, 0x81, 0x4F, 0xDC, 0x22, 0x2A, 0x90, 0x88, 0x46, 0xEE, 0xB8, 0x14, 0xDE, 0x5E, 0x0B, 0xDB,
    0xE0, 0x32, 0x3A, 0x0A, 0x49, 0x06, 0x24, 0x5C, 0xC2, 0xD3, 0xAC, 0x62, 0x91, 0x95, 0xE4, 0x79,
    0xE7, 0xC8, 0x37, 0x6D, 0x8D, 0xD5, 0x4E, 0xA9, 0x6C, 0x56, 0xF4, 0xEA, 0x65, 0x7A, 0xAE, 0x08,
    0xBA, 0x78, 0x25, 0x2E, 0x1C, 0xA6, 0xB4, 0xC6, 0xE8, 0xDD, 0x74, 0x1F, 0x4B, 0xBD, 0x8B, 0x8A,
    0x70, 0x3E, 0xB5, 0x66, 0x48, 0x03, 0xF6, 0x0E, 0x61, 0x35, 0x57, 0xB9, 0x86, 0xC1, 0x1D, 0x9E,
    0xE1, 0xF8, 0x98, 0x11, 0x69, 0xD9, 0x8E, 0x94, 0x9B, 0x1E, 0x87, 0xE9, 0xCE, 0x55, 0x28, 0xDF,
    0x8C, 0xA1, 0x89, 0x0D, 0xBF, 0xE6, 0x42, 0x68, 0x41, 0x99, 0x2D, 0x0F, 0xB0, 0x54, 0xBB, 0x16,
)
_RCON = (0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)
_XTIME = tuple(((i << 1) ^ 0x1B) & 0xFF if (i & 0x80) else (i << 1) for i in range(256))
_OPENSSL_BIN = shutil.which("openssl")


def _aes_expand_key(key: bytes) -> List[bytes]:
    nk = len(key) // 4
    nr = nk + 6
    words: List[List[int]] = [list(key[i : i + 4]) for i in range(0, len(key), 4)]
    for i in range(nk, 4 * (nr + 1)):
        tmp = list(words[i - 1])
        if i % nk == 0:
            tmp = [_SBOX[tmp[1]] ^ _RCON[i // nk], _SBOX[tmp[2]], _SBOX[tmp[3]], _SBOX[tmp[0]]]
        elif nk > 6 and i % nk == 4:
            tmp = [_SBOX[b] for b in tmp]
        prev = words[i - nk]
        words.append([prev[j] ^ tmp[j] for j in range(4)])
    return [bytes(b for w in words[r * 4 : (r + 1) * 4] for b in w) for r in range(nr + 1)]


def _aes_encrypt_block_py(block: bytes, round_keys: List[bytes]) -> bytes:
    s = [block[i] ^ round_keys[0][i] for i in range(16)]
    nr = len(round_keys) - 1
    sb = _SBOX
    xt = _XTIME
    for r in range(1, nr):
        # SubBytes + ShiftRows
        t = [
            sb[s[0]], sb[s[5]], sb[s[10]], sb[s[15]],
            sb[s[4]], sb[s[9]], sb[s[14]], sb[s[3]],
            sb[s[8]], sb[s[13]], sb[s[2]], sb[s[7]],
            sb[s[12]], sb[s[1]], sb[s[6]], sb[s[11]],
        ]
        rk = round_keys[r]
        # MixColumns + AddRoundKey
        out = [0] * 16
        for c in range(0, 16, 4):
            a0, a1, a2, a3 = t[c], t[c + 1], t[c + 2], t[c + 3]
            xor = a0 ^ a1 ^ a2 ^ a3
            out[c] = a0 ^ xor ^ xt[a0 ^ a1] ^ rk[c]
            out[c + 1] = a1 ^ xor ^ xt[a1 ^ a2] ^ rk[c + 1]
            out[c + 2] = a2 ^ xor ^ xt[a2 ^ a3] ^ rk[c + 2]
            out[c + 3] = a3 ^ xor ^ xt[a3 ^ a0] ^ rk[c + 3]
        s = out
    rk = round_keys[nr]
    return bytes([
        sb[s[0]] ^ rk[0], sb[s[5]] ^ rk[1], sb[s[10]] ^ rk[2], sb[s[15]] ^ rk[3],
        sb[s[4]] ^ rk[4], sb[s[9]] ^ rk[5], sb[s[14]] ^ rk[6], sb[s[3]] ^ rk[7],
        sb[s[8]] ^ rk[8], sb[s[13]] ^ rk[9], sb[s[2]] ^ rk[10], sb[s[7]] ^ rk[11],
        sb[s[12]] ^ rk[12], sb[s[1]] ^ rk[13], sb[s[6]] ^ rk[14], sb[s[11]] ^ rk[15],
    ])


def _aes_ecb_encrypt_blocks(key: bytes, blocks: bytes) -> bytes:
    """Encrypt 16-byte-aligned blocks with AES-{128,192,256}-ECB (pure-Python safe fallback if sandbox blocks openssl)."""
    global _OPENSSL_BIN
    if not blocks:
        return b""
    if _OPENSSL_BIN and os.environ.get("PIXOZY_PURE_PYTHON_AES") != "1":
        cipher_name = f"-aes-{len(key) * 8}-ecb"
        try:
            proc = subprocess.run(
                [_OPENSSL_BIN, "enc", cipher_name, "-K", key.hex(), "-nopad"],
                input=blocks,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            if proc.returncode == 0 and len(proc.stdout) == len(blocks):
                return proc.stdout
        except OSError:
            # Restricted sandboxes (e.g. Codex) may block spawning external binaries;
            # disable openssl for the rest of the process and fall back cleanly to pure Python AES.
            _OPENSSL_BIN = None
    rks = _aes_expand_key(key)
    out = bytearray(len(blocks))
    for i in range(0, len(blocks), 16):
        out[i : i + 16] = _aes_encrypt_block_py(blocks[i : i + 16], rks)
    return bytes(out)


def _winzip_aes_ctr_xor(key: bytes, data: bytes) -> bytes:
    """Apply WinZip little-endian 128-bit counter AES-CTR keystream (counter starts at 1)."""
    if not data:
        return b""
    num_blocks = (len(data) + 15) // 16
    counters = bytearray(num_blocks * 16)
    for i in range(num_blocks):
        struct.pack_into("<Q", counters, i * 16, i + 1)
    keystream = _aes_ecb_encrypt_blocks(key, bytes(counters))
    # Fast chunked XOR via int.from_bytes
    d_int = int.from_bytes(data, "big")
    k_int = int.from_bytes(keystream[: len(data)], "big")
    return (d_int ^ k_int).to_bytes(len(data), "big")


def _parse_aes_extra(extra: bytes) -> Optional[Tuple[int, int]]:
    """Parse WinZip 0x9901 extra field -> (strength, actual_compression_method)."""
    i = 0
    while i + 4 <= len(extra):
        hid, hlen = struct.unpack_from("<HH", extra, i)
        if i + 4 + hlen > len(extra):
            break
        if hid == 0x9901 and hlen >= 7:
            strength = extra[i + 4 + 4]
            actual_method = struct.unpack_from("<H", extra, i + 4 + 5)[0]
            return strength, actual_method
        i += 4 + hlen
    return None


def _decrypt_winzip_aes_entry(zip_path: Path, info: zipfile.ZipInfo, password: str) -> bytes:
    with zip_path.open("rb") as fp:
        fp.seek(info.header_offset)
        lhdr = fp.read(30)
        if len(lhdr) < 30 or lhdr[:4] != b"PK\x03\x04":
            raise ValueError(f"Invalid local ZIP header for {info.filename}")
        fname_len, extra_len = struct.unpack_from("<HH", lhdr, 26)
        fp.seek(info.header_offset + 30 + fname_len)
        local_extra = fp.read(extra_len)
        aes_meta = _parse_aes_extra(local_extra) or _parse_aes_extra(info.extra)
        if not aes_meta:
            raise ValueError(f"Missing WinZip AES 0x9901 metadata for {info.filename}")
        strength, actual_method = aes_meta
        if strength not in (1, 2, 3):
            raise ValueError(f"Unsupported WinZip AES strength {strength} for {info.filename}")
        key_len = 8 + strength * 8
        salt_len = key_len // 2
        if info.compress_size < salt_len + 12:
            raise ValueError(f"Truncated WinZip AES entry {info.filename}")
        raw_payload = fp.read(info.compress_size)

    salt = raw_payload[:salt_len]
    pwd_verify = raw_payload[salt_len : salt_len + 2]
    ciphertext = raw_payload[salt_len + 2 : -10]
    auth_code = raw_payload[-10:]

    derived = hashlib.pbkdf2_hmac("sha1", password.encode("utf-8"), salt, 1000, key_len * 2 + 2)
    enc_key = derived[:key_len]
    mac_key = derived[key_len : key_len * 2]
    expected_verify = derived[key_len * 2 :]
    if not hmac.compare_digest(pwd_verify, expected_verify):
        raise ValueError(f"Invalid ZIP password for encrypted entry {info.filename} (default Pixozy Tools password is '123456')")

    calc_mac = hmac.new(mac_key, ciphertext, hashlib.sha1).digest()[:10]
    if not hmac.compare_digest(auth_code, calc_mac):
        raise ValueError(f"WinZip AES HMAC verification failed for {info.filename}")

    plain_comp = _winzip_aes_ctr_xor(enc_key, ciphertext)
    if actual_method == 8:
        return zlib.decompress(plain_comp, -15)
    if actual_method == 0:
        return plain_comp
    raise ValueError(f"Unsupported compression method {actual_method} inside WinZip AES entry {info.filename}")


def read_zip_entry_bytes(
    zf: zipfile.ZipFile,
    zip_path: Path,
    info: zipfile.ZipInfo,
    password: str = DEFAULT_PIXOZY_ZIP_PASSWORD,
) -> bytes:
    """Read entry bytes from standard, ZipCrypto, or WinZip AES-128/192/256 Pixozy ZIPs."""
    if info.compress_type == 99:
        return _decrypt_winzip_aes_entry(zip_path, info, password)
    if info.flag_bits & 0x1:
        try:
            return zf.read(info, pwd=password.encode("utf-8"))
        except RuntimeError as exc:
            raise ValueError(f"Failed to decrypt ZIP entry {info.filename}: {exc}") from exc
    return zf.read(info)


def is_zip_winzip_aes(infos: Sequence[zipfile.ZipInfo]) -> bool:
    return any(info.compress_type == 99 for info in infos)


def _deflate_raw(data: bytes) -> bytes:
    comp = zlib.compressobj(zlib.Z_DEFAULT_COMPRESSION, zlib.DEFLATED, -15)
    return comp.compress(data) + comp.flush()


def write_pixozy_zip(
    entries: Sequence[Tuple[str, bytes]],
    output_zip: Path,
    encrypt_password: Optional[str] = None,
) -> None:
    """Write a Pixozy-import-compatible ZIP (unencrypted standard DEFLATE or WinZip AE-2 AES-256).

    Never emits data descriptors (flags & 8 == 0), matching Pixozy `readArtworkZipFile`.
    """
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    if not encrypt_password:
        with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for rel_name, payload in entries:
                norm_name = rel_name.replace("\\", "/").lstrip("/")
                zout.writestr(norm_name, payload)
        return

    # Write genuine WinZip AE-2 (AES-256, method=99, extra 0x9901, flags=0x0001, flags&8==0)
    pwd_bytes = encrypt_password.encode("utf-8")
    local_parts: List[bytes] = []
    central_parts: List[bytes] = []
    offset = 0

    for rel_name, raw_data in entries:
        norm_name = rel_name.replace("\\", "/").lstrip("/")
        name_bytes = norm_name.encode("utf-8")
        # Use raw DEFLATE (8) for compressible payloads, STORE (0) for empty
        if raw_data:
            comp_data = _deflate_raw(raw_data)
            actual_method = 8
        else:
            comp_data = b""
            actual_method = 0

        salt = os.urandom(16)  # strength=3 -> AES-256 -> 16-byte salt, 32-byte enc_key, 32-byte mac_key
        derived = hashlib.pbkdf2_hmac("sha1", pwd_bytes, salt, 1000, 66)
        enc_key = derived[:32]
        mac_key = derived[32:64]
        pwd_verify = derived[64:66]

        ciphertext = _winzip_aes_ctr_xor(enc_key, comp_data)
        auth_code = hmac.new(mac_key, ciphertext, hashlib.sha1).digest()[:10]
        aes_payload = salt + pwd_verify + ciphertext + auth_code

        # WinZip AES extra field (0x9901, len=7): AE-2 (2), vendor 'AE', strength 3 (AES-256), actual_method
        aes_extra = struct.pack("<HHH2sBH", 0x9901, 7, 2, b"AE", 3, actual_method)
        flags = 0x0801  # bit 0 = encrypted, bit 11 = UTF-8 filename, bit 3 (data descriptor) = 0!
        comp_size = len(aes_payload)
        uncomp_size = len(raw_data)

        local_hdr = struct.pack(
            "<IHHHHHIIIHH",
            0x04034B50,
            51,  # version needed 5.1 (AES)
            flags,
            99,  # WinZip AES method
            0,   # mod time
            0x5821,  # mod date
            0,   # CRC-32 must be 0 for AE-2
            comp_size,
            uncomp_size,
            len(name_bytes),
            len(aes_extra),
        )
        local_entry = local_hdr + name_bytes + aes_extra + aes_payload
        local_parts.append(local_entry)

        central_hdr = struct.pack(
            "<IHHHHHHIIIHHHHHII",
            0x02014B50,
            51,  # version made by
            51,  # version needed
            flags,
            99,
            0,
            0x5821,
            0,
            comp_size,
            uncomp_size,
            len(name_bytes),
            len(aes_extra),
            0,  # comment len
            0,  # disk number
            0,  # internal attrs
            0,  # external attrs
            offset,
        )
        central_parts.append(central_hdr + name_bytes + aes_extra)
        offset += len(local_entry)

    cd_bytes = b"".join(central_parts)
    eocd = struct.pack(
        "<IHHHHIIH",
        0x06054B50,
        0,
        0,
        len(entries),
        len(entries),
        len(cd_bytes),
        offset,
        0,
    )
    output_zip.write_bytes(b"".join(local_parts) + cd_bytes + eocd)
