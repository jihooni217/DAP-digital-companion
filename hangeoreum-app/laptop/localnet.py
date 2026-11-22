"""LAN transport: TLS certificate pin from the in-person QR, no public binding policy."""
import ipaddress
import os
import socket
import ssl
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from storage import atomic_write

PORTS = (8754, 8755, 8756, 8757)
LAN = tuple(ipaddress.ip_network(block) for block in
            ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '169.254.0.0/16'))


def allowed_address(value, loopback=False):
    address = ipaddress.IPv4Address(value)
    return (loopback and address.is_loopback) or any(address in net for net in LAN)


def local_addresses():
    candidates = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(('1.1.1.1', 80))  # Route lookup only.
            candidates.append(sock.getsockname()[0])
    except OSError:
        pass
    try:
        candidates.extend(item[4][0] for item in socket.getaddrinfo(
            socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM))
    except OSError:
        pass
    if os.name == 'nt':
        # Get local interface addresses even when Windows name resolution returns one.
        import ctypes
        mask, count, offset = 0x02 | 0x04 | 0x08, ctypes.c_ulong(16000), 0
        while True:
            buffer = ctypes.create_string_buffer(count.value)
            code = ctypes.windll.iphlpapi.GetAdaptersAddresses(
                socket.AF_INET, mask, None, buffer, ctypes.byref(count))
            if code != 111 or offset >= 1:
                break
            offset += 1
        if code == 0:
            pointer = ctypes.c_void_p
            class Adapter(ctypes.Structure):
                _fields_ = [('header', ctypes.c_uint64), ('next', pointer),
                            ('name', pointer), ('unicast', pointer)]
            class Unicast(ctypes.Structure):
                _fields_ = [('header', ctypes.c_uint64), ('next', pointer),
                            ('address', pointer), ('length', ctypes.c_int)]
            next_adapter = ctypes.addressof(buffer)
            while next_adapter:
                adapter = Adapter.from_address(next_adapter)
                first = adapter.unicast
                while first:
                    current = Unicast.from_address(first)
                    if current.address and current.length == 16:
                        candidates.append(socket.inet_ntoa(ctypes.string_at(current.address + 4, 4)))
                    first = current.next
                next_adapter = adapter.next
    return list(dict.fromkeys(ip for ip in candidates if allowed_address(ip)))


def tls_identity(root):
    pem = root / 'laptop-identity.pem'
    if not pem.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Hangeoreum LAN')])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder()
                .subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(days=1))
                .not_valid_after(now + timedelta(days=3650))
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                .sign(key, hashes.SHA256()))
        atomic_write(pem, cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert = x509.load_pem_x509_certificate(pem.read_bytes())
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(str(pem))
    return tls, cert.fingerprint(hashes.SHA256()).hex()
