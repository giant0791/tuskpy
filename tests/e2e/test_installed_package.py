import importlib.metadata
import re

from tuskpy.protocol import StartupMessage, TuskpyEncoding

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def test_installed_package_has_a_semver_version():
    assert SEMVER.match(importlib.metadata.version("tuskpy"))


def test_installed_protocol_package_writes_and_reads_postgresql_v3_bytes():
    encoding = TuskpyEncoding()
    message = StartupMessage(196608, (("user", "alice"),))
    postgresql_v3_bytes = bytes.fromhex(
        "00 00 00 14"  # length: 20
        " 00 03 00 00"  # protocol version: 3.0
        " 75 73 65 72 00"  # "user\0"
        " 61 6c 69 63 65 00"  # "alice\0"
        " 00"  # terminator
    )

    data = encoding.encode_startup(message)

    assert data == postgresql_v3_bytes
    assert encoding.decode_startup(data) == message
