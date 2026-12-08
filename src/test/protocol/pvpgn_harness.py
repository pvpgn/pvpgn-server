"""Helpers for the protocol tests: start a private bnetd and talk to it.

Only the Python standard library is used, so the tests run anywhere the
server builds.
"""

import hashlib
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time


_PORTS_GIVEN = set()


def free_port():
    """Ask the OS for a port nobody is using right now, for TCP and for UDP
    (bnetd opens both on its game port), and never give the same one twice."""
    for _attempt in range(200):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        if port in _PORTS_GIVEN:
            continue
        datagram = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            datagram.bind(("127.0.0.1", port))
        except OSError:
            continue
        finally:
            datagram.close()
        _PORTS_GIVEN.add(port)
        return port
    raise RuntimeError("could not find a free port")


class Server:
    """A bnetd started from a private copy of an installed tree.

    The installed tree is copied to a temporary directory so the test never
    touches the original accounts or logs, and the server listens only on
    the loopback interface, on ports chosen at start-up.
    """

    def __init__(self, install_root):
        self.install_root = os.path.abspath(install_root)
        self.accounts = []
        self.workdir = None
        self.process = None
        self.ports = {}
        self.logfile = None
        self._stdout = None
        self.realm = None
        self.helpers = {}
        self.exit_codes = {}
        self.root = None

    @staticmethod
    def _find(root, names):
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in names:
                if name in filenames:
                    return os.path.join(dirpath, name)
        raise RuntimeError("could not find %s under %s" % (" or ".join(names), root))

    def add_account(self, username, password, **attributes):
        """Create an account on disk before the server starts.

        Extra attributes are given as key=value, with "__" standing for the
        backslash in the attribute name: BNET__auth__admin="true".
        """
        self.accounts.append((username, password, attributes))
        return self

    def _write_accounts_sqlite(self, path):
        """Seed the accounts into the SQLite database, which the server has
        already filled with its tables: one table per attribute group, one
        column per attribute, one row per account."""
        import sqlite3
        database = sqlite3.connect(path)
        tables = [row[0] for row in database.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for index, (username, password, attributes) in enumerate(self.accounts):
            uid = index + 1
            values = {
                "BNET__username": username.lower(),
                "BNET__acct__username": username,
                "BNET__acct__userid": str(uid),
                "BNET__acct__passhash1": "".join("%08x" % word for word in
                                                 xsha1(password.lower().encode("latin-1"))),
            }
            values.update(attributes)
            by_table = {"profile": {}, "Record": {}, "friend": {}}
            for key, value in values.items():
                group, column = key.split("__", 1)
                by_table.setdefault(group, {})[column.replace("__", "_")] = value
            for group, columns in by_table.items():
                table = "pvpgn_" + group
                if table not in tables:
                    raise RuntimeError("the server did not create the table " + table)
                known = [row[1] for row in database.execute("PRAGMA table_info(%s)" % table)]
                for name in columns:
                    if name not in known:
                        database.execute("ALTER TABLE %s ADD COLUMN %s VARCHAR(128)" % (table, name))
                names = ["uid"] + list(columns)
                database.execute("INSERT INTO %s (%s) VALUES (%s)"
                                 % (table, ", ".join(names), ", ".join("?" for _ in names)),
                                 [uid] + list(columns.values()))
        database.commit()
        database.close()

    def _write_accounts(self, root):
        if not self.accounts:
            return
        users = None
        for dirpath, dirnames, _filenames in os.walk(root):
            if "users" in dirnames:
                users = os.path.join(dirpath, "users")
                break
        if users is None:
            raise RuntimeError("could not find the users directory under " + root)
        for index, (username, password, attributes) in enumerate(self.accounts):
            values = {
                "BNET\\\\acct\\\\username": username,
                "BNET\\\\acct\\\\userid": str(5000 + index),
                "BNET\\\\acct\\\\passhash1": "".join("%08x" % word for word in
                                                   xsha1(password.lower().encode("latin-1"))),
            }
            for key, value in attributes.items():
                values[key.replace("__", "\\\\")] = value
            with open(os.path.join(users, username), "w", encoding="latin-1", newline="\n") as handle:
                for key, value in values.items():
                    handle.write('"%s"="%s"\n' % (key, value))

    def start(self, extra_config=None, realm=None):
        """Start bnetd, and with realm="Name" also the Diablo II realm
        servers d2cs and d2dbs, set up as one closed realm of that name."""
        self.workdir = tempfile.mkdtemp(prefix="pvpgn-test-")
        root = os.path.join(self.workdir, "root")
        shutil.copytree(self.install_root, root)
        self.root = root
        self.realm = realm

        # PVPGN_TEST_STORAGE=sqlite3 keeps the accounts in an SQLite database
        # instead of files; it needs servers built with WITH_SQLITE3.
        self.storage = os.environ.get("PVPGN_TEST_STORAGE", "file")
        if self.storage == "sqlite3":
            self.database = os.path.join(self.workdir, "users.db")
        elif self.storage == "file":
            self._write_accounts(root)
        else:
            raise RuntimeError("unknown PVPGN_TEST_STORAGE: " + self.storage)

        exe = self._find(root, ["bnetd.exe", "bnetd"])
        conf = self._find(root, ["bnetd.conf"])
        with open(conf, "r", encoding="latin-1") as handle:
            text = handle.read()

        # Unix builds bake the install prefix into every path in the config.
        # Point those at the private copy. Windows builds use paths relative
        # to the install root, which is used as the working directory.
        match = re.search(r'^\s*filedir\s*=\s*"?([^"\r\n]*?)[/\\]var[/\\]pvpgn[/\\]files"?\s*$', text, re.M)
        if match and os.path.isabs(match.group(1)):
            baked = match.group(1)
            conf_root = os.path.dirname(os.path.dirname(os.path.dirname(conf)))
            for dirpath, _dirnames, filenames in os.walk(os.path.dirname(conf)):
                for name in filenames:
                    path = os.path.join(dirpath, name)
                    with open(path, "rb") as handle:
                        data = handle.read()
                    if baked.encode() in data:
                        with open(path, "wb") as handle:
                            handle.write(data.replace(baked.encode(), conf_root.encode()))
            with open(conf, "r", encoding="latin-1") as handle:
                text = handle.read()
            cwd = conf_root
        else:
            cwd = os.path.dirname(os.path.dirname(conf))

        self.ports = {name: free_port() for name in ("bnet", "w3route", "telnet", "irc", "d2cs", "d2dbs")}
        if realm:
            with open(self._find(root, ["realm.conf"]), "a", encoding="latin-1") as handle:
                handle.write('\n"%s" "test realm" 127.0.0.1:%d\n' % (realm, self.ports["d2cs"]))
        self.logfile = os.path.join(self.workdir, "bnetd.log")
        overrides = {
            "servaddrs": '"127.0.0.1:%d"' % self.ports["bnet"],
            "w3routeaddr": '"127.0.0.1:%d"' % self.ports["w3route"],
            "telnetaddrs": '"127.0.0.1:%d"' % self.ports["telnet"],
            "ircaddrs": '"127.0.0.1:%d"' % self.ports["irc"],
            "logfile": '"%s"' % self.logfile.replace("\\", "/"),
            "loglevels": "fatal,error,warn,info,debug,trace",
            # never announce a test server to the public trackers
            "track": "0",
            "new_accounts": "true",
        }
        if self.storage == "sqlite3":
            overrides["storage_path"] = ('"sql:mode=sqlite3;name=%s;default=0;prefix=pvpgn_"'
                                         % self.database.replace("\\", "/"))
        if extra_config:
            overrides.update(extra_config)
        # later lines win, so appending is enough to override
        with open(conf, "a", encoding="latin-1") as handle:
            handle.write("\n")
            for key, value in overrides.items():
                handle.write("%s = %s\n" % (key, value))

        self._stdout = open(os.path.join(self.workdir, "stdout.log"), "wb")
        if self.storage == "sqlite3" and self.accounts:
            # The server creates its tables, with their defaults, the first
            # time it starts. Let it do that, then add the accounts.
            first = subprocess.Popen(
                [exe, "-f", "-c", conf], cwd=cwd,
                stdout=self._stdout, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            try:
                self._wait_until_listening("bnet", first, "bnetd")
            finally:
                self._stop_process(first)
            self._write_accounts_sqlite(self.database)
        self.process = subprocess.Popen(
            [exe, "-f", "-c", conf], cwd=cwd,
            stdout=self._stdout, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        self._wait_until_listening("bnet", self.process, "bnetd")
        if realm:
            self._start_helper("d2dbs", cwd, {
                "servaddrs": "127.0.0.1:%d" % self.ports["d2dbs"],
                "gameservlist": "127.0.0.1",
                "shutdown_delay": "0",
            })
            self._start_helper("d2cs", cwd, {
                "shutdown_delay": "0",
                "realmname": realm,
                "servaddrs": "127.0.0.1:%d" % self.ports["d2cs"],
                "gameservlist": "127.0.0.1",
                "bnetdaddr": "127.0.0.1:%d" % self.ports["bnet"],
                "s2s_retryinterval": "1",
            })
        return self

    def _start_helper(self, name, cwd, overrides):
        """Start d2cs or d2dbs from the same private tree."""
        exe = self._find(self.root, [name + ".exe", name])
        conf = self._find(self.root, [name + ".conf"])
        logfile = os.path.join(self.workdir, name + ".log")
        overrides = dict(overrides, logfile='"%s"' % logfile.replace("\\", "/"),
                         loglevels="fatal,error,warn,info,debug,trace")
        with open(conf, "a", encoding="latin-1") as handle:
            handle.write("\n")
            for key, value in overrides.items():
                handle.write("%s = %s\n" % (key, value))
        stdout = open(os.path.join(self.workdir, name + ".stdout.log"), "wb")
        process = subprocess.Popen([exe, "-f", "-c", conf], cwd=cwd, stdout=stdout,
                                   stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        self.helpers[name] = (process, stdout)
        self._wait_until_listening(name, process, name)

    # Creating the tables of an SQLite database takes a slow machine more
    # than half a minute; a server that fails to start is noticed at once.
    def _wait_until_listening(self, port, process, name, timeout=180.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if process.poll() is not None:
                raise RuntimeError("%s exited with code %s during start-up\n%s"
                                   % (name, process.returncode, self.log_tail()))
            try:
                socket.create_connection(("127.0.0.1", self.ports[port]), timeout=1).close()
                return
            except OSError:
                time.sleep(0.2)
        raise RuntimeError("%s did not start listening in time\n%s" % (name, self.log_tail()))

    def is_running(self):
        return self.process is not None and self.process.poll() is None

    def stopped_servers(self):
        """Names of the servers that are no longer running."""
        stopped = [] if self.is_running() else ["bnetd"]
        return stopped + [name for name, (process, _stdout) in self.helpers.items() if process.poll() is not None]

    def log_text(self):
        parts = []
        names = ["bnetd.log", "stdout.log"]
        for helper in self.helpers:
            names += [helper + ".log", helper + ".stdout.log"]
        for path in (os.path.join(self.workdir or "", name) for name in names):
            try:
                with open(path, "r", encoding="latin-1") as handle:
                    parts.append(handle.read())
            except OSError:
                pass
        return "\n".join(parts)

    def log_tail(self, lines=40):
        """The errors the servers logged, then the last lines of the logs."""
        text = self.log_text().splitlines()
        errors = [line for line in text if "[error]" in line or "[fatal]" in line]
        return "\n".join(errors[:20] + ["..."] + text[-lines:])

    @staticmethod
    def _stop_process(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        return process.returncode

    def stop(self):
        """Stop the servers and return bnetd's exit code; the exit codes of
        the realm servers are kept in exit_codes."""
        code = None
        for name, (process, stdout) in self.helpers.items():
            self.exit_codes[name] = self._stop_process(process)
            stdout.close()
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            code = self.process.returncode
        if self._stdout:
            self._stdout.close()
        return code

    def cleanup(self):
        if self.workdir:
            shutil.rmtree(self.workdir, ignore_errors=True)


class TextClient:
    """A line based connection, used for the telnet/bot gateway and IRC."""

    def __init__(self, port, timeout=10.0):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.timeout = timeout
        self.buffer = b""

    def send(self, line):
        self.sock.sendall(line.encode("latin-1") + b"\r\n")

    def read_until(self, text, timeout=None):
        """Read until `text` shows up; return everything read up to and including it."""
        want = text.encode("latin-1")
        deadline = time.time() + (timeout or self.timeout)
        while want not in self.buffer:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise AssertionError("timed out waiting for %r; got %r" % (text, self.buffer))
            self.sock.settimeout(remaining)
            try:
                data = self.sock.recv(4096)
            except socket.timeout:
                continue
            if not data:
                raise AssertionError("connection closed while waiting for %r; got %r" % (text, self.buffer))
            self.buffer += data
        index = self.buffer.index(want) + len(want)
        result, self.buffer = self.buffer[:index], self.buffer[index:]
        return result.decode("latin-1")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def _rol(value, count):
    count %= 32
    return ((value << count) | (value >> (32 - count))) & 0xffffffff


def xsha1(data):
    """Battle.net's "broken SHA-1", as five 32 bit words.

    It differs from SHA-1 in three ways: words are little-endian, the input
    is zero padded with no length appended, and the message schedule
    computes ROL(1, x) where SHA-1 computes ROL(x, 1).
    """
    state = [0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476, 0xc3d2e1f0]
    for offset in range(0, len(data), 64):
        words = list(struct.unpack("<16I", data[offset:offset + 64].ljust(64, b"\0")))
        for i in range(16, 80):
            words.append(_rol(1, (words[i - 16] ^ words[i - 8] ^ words[i - 14] ^ words[i - 3]) & 31))
        a, b, c, d, e = state
        for i in range(80):
            if i < 20:
                f, k = (b & c) | ((~b & 0xffffffff) & d), 0x5a827999
            elif i < 40:
                f, k = b ^ c ^ d, 0x6ed9eba1
            elif i < 60:
                f, k = (b & c) | (b & d) | (c & d), 0x8f1bbcdc
            else:
                f, k = b ^ c ^ d, 0xca62c1d6
            a, b, c, d, e = (_rol(a, 5) + f + e + k + words[i]) & 0xffffffff, a, _rol(b, 30), c, d
        state = [(x + y) & 0xffffffff for x, y in zip(state, (a, b, c, d, e))]
    return state


def password_hash(password):
    """The hash the server stores for an account password."""
    return struct.pack("<5I", *xsha1(password.lower().encode("latin-1")))


# Battle.net packet ids used by the tests
SID_ENTERCHAT = 0x0a
SID_JOINCHANNEL = 0x0c
SID_CHATCOMMAND = 0x0e
SID_CHATEVENT = 0x0f
SID_STARTADVEX3 = 0x1c
SID_PING = 0x25
SID_GETLADDERDATA = 0x2e
SID_LOGONRESPONSE2 = 0x3a
SID_CREATEACCOUNT2 = 0x3d
SID_AUTH_INFO = 0x50
SID_EXTRAWORK = 0x4b
SID_AUTH_CHECK = 0x51
SID_AUTH_ACCOUNTCREATE = 0x52
SID_AUTH_ACCOUNTLOGON = 0x53
SID_AUTH_ACCOUNTLOGONPROOF = 0x54

# chat event ids
EID_SHOWUSER = 0x01
EID_JOIN = 0x02
EID_LEAVE = 0x03
EID_WHISPER = 0x04
EID_TALK = 0x05
EID_CHANNEL = 0x07
EID_WHISPERSENT = 0x0a
EID_INFO = 0x12
EID_ERROR = 0x13


class Srp:
    """The client side of the Warcraft III login (Battle.net's SRP variant).

    Written from the protocol description, not from the server code: the
    group is a 256 bit prime with generator 47, every number travels as 32
    little-endian bytes, and the hash is ordinary SHA-1. The password never
    leaves the client; the server only stores a salt and a verifier.
    """

    N = 0xF8FF1A8B619918032186B68CA092B5557E976C78C73212D91216F6658523C787
    G = 47

    def __init__(self, username, password, private_key=0x1F2E3D4C5B6A79880123456789ABCDEF0FEDCBA9876543211122334455667788):
        self.username = username.upper().encode("latin-1")
        self.password = password.upper().encode("latin-1")
        self.a = private_key % self.N
        self.A = pow(self.G, self.a, self.N)
        self.key = None
        self.proof = None

    @staticmethod
    def _bytes(number, size=32):
        return number.to_bytes(size, "little")

    @staticmethod
    def _sha1(data):
        return hashlib.sha1(data).digest()

    def _private_value(self, salt):
        inner = self._sha1(self.username + b":" + self.password)
        return int.from_bytes(self._sha1(salt + inner), "little")

    def verifier(self, salt):
        """What the server stores when the account is created."""
        return self._bytes(pow(self.G, self._private_value(salt), self.N))

    def public_key(self):
        return self._bytes(self.A)

    def client_proof(self, salt, server_public_key):
        """The proof that we know the password, given the server's challenge."""
        B = int.from_bytes(server_public_key, "little")
        x = self._private_value(salt)
        u = int.from_bytes(self._sha1(server_public_key)[:4], "big")
        secret = self._bytes(pow((B - pow(self.G, x, self.N)) % self.N, self.a + u * x, self.N))
        # the session key interleaves the hashes of the even and the odd bytes
        even, odd = self._sha1(secret[0::2]), self._sha1(secret[1::2])
        self.key = bytes(b for pair in zip(even, odd) for b in pair)
        group = bytes(a ^ b for a, b in zip(self._sha1(bytes([self.G])), self._sha1(self._bytes(self.N))))
        self.proof = self._sha1(group + self._sha1(self.username) + salt + self.public_key()
                                + server_public_key + self.key)
        return self.proof

    def expected_server_proof(self):
        """What the server must answer to show that it knows the verifier."""
        return self._sha1(self.public_key() + self.proof + self.key)


def tag(text):
    """A four character tag as it goes on the wire (stored reversed)."""
    return text.encode("ascii")[::-1]


def cstring(data, offset):
    """Read a NUL terminated string; return it and the offset after it."""
    end = data.index(b"\0", offset)
    return data[offset:end].decode("latin-1"), end + 1


class BnetClient:
    """A minimal game client speaking the binary Battle.net chat protocol.

    Every packet is: 0xff, a packet id, the total length as a little-endian
    16 bit number, then the payload.
    """

    def __init__(self, port, product="STAR", timeout=10.0):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.timeout = timeout
        self.product = product
        self.buffer = b""
        self.client_token = 0x1234abcd
        self.server_token = None
        # the first byte selects the protocol: 1 is the game protocol
        self.sock.sendall(b"\x01")

    def send(self, packet_id, payload=b""):
        self.sock.sendall(struct.pack("<BBH", 0xff, packet_id, len(payload) + 4) + payload)

    def _fill(self, count, deadline):
        while len(self.buffer) < count:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise AssertionError("timed out waiting for data from the server")
            self.sock.settimeout(remaining)
            try:
                data = self.sock.recv(4096)
            except socket.timeout:
                continue
            if not data:
                raise AssertionError("the server closed the connection")
            self.buffer += data

    def recv(self, timeout=None):
        """Return the next packet as (id, payload); pings are answered and skipped."""
        deadline = time.time() + (timeout or self.timeout)
        while True:
            self._fill(4, deadline)
            marker, packet_id, length = struct.unpack("<BBH", self.buffer[:4])
            if marker != 0xff or length < 4:
                raise AssertionError("bad packet header %r" % self.buffer[:4])
            self._fill(length, deadline)
            payload, self.buffer = self.buffer[4:length], self.buffer[length:]
            if packet_id == SID_PING:
                self.send(SID_PING, payload)
                continue
            return packet_id, payload

    def expect(self, packet_id, timeout=None):
        """Skip packets until one with the given id arrives; return its payload."""
        deadline = time.time() + (timeout or self.timeout)
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise AssertionError("timed out waiting for packet 0x%02x" % packet_id)
            got, payload = self.recv(remaining)
            if got == packet_id:
                return payload

    def handshake(self):
        """Identify the game and pass the version check."""
        self.send(SID_AUTH_INFO, struct.pack("<I", 0) + tag("IX86") + tag(self.product)
                  + struct.pack("<I", 0xd3) + tag("enUS") + struct.pack("<IiII", 0, 0, 0x409, 0x409)
                  + b"USA\0United States\0")
        payload = self.expect(SID_AUTH_INFO)
        _logon_type, self.server_token = struct.unpack("<II", payload[:8])

        key = struct.pack("<4I", 13, 1, 12345, 0) + b"\0" * 20
        self.send(SID_AUTH_CHECK, struct.pack("<IIIII", self.client_token, 0x01010101, 0x12345678, 1, 0)
                  + key + b"starcraft.exe 01/01/00 00:00:00 1000000\0tester\0")
        payload = self.expect(SID_AUTH_CHECK)
        return struct.unpack("<I", payload[:4])[0]

    def create_account(self, username, password):
        """Return the server's status code: 0 means the account was created."""
        self.send(SID_CREATEACCOUNT2, password_hash(password) + username.encode("latin-1") + b"\0")
        return struct.unpack("<I", self.expect(SID_CREATEACCOUNT2)[:4])[0]

    def login(self, username, password):
        """Return the server's status code: 0 ok, 1 no such account, 2 wrong password."""
        tokens = struct.pack("<II", self.client_token, self.server_token)
        proof = struct.pack("<5I", *xsha1(tokens + password_hash(password)))
        self.send(SID_LOGONRESPONSE2, tokens + proof + username.encode("latin-1") + b"\0")
        return struct.unpack("<I", self.expect(SID_LOGONRESPONSE2)[:4])[0]

    def create_account_srp(self, username, password, salt=None):
        """Create a Warcraft III style account; return the server's status code."""
        salt = salt or bytes(range(100, 132))
        verifier = Srp(username, password).verifier(salt)
        self.send(SID_AUTH_ACCOUNTCREATE, salt + verifier + username.encode("latin-1") + b"\0")
        return struct.unpack("<I", self.expect(SID_AUTH_ACCOUNTCREATE)[:4])[0]

    def login_srp(self, username, password):
        """Log in with the Warcraft III handshake.

        Returns (status, server proof is valid). The status is that of the
        first step that failed, or 0.
        """
        srp = Srp(username, password)
        self.send(SID_AUTH_ACCOUNTLOGON, srp.public_key() + username.encode("latin-1") + b"\0")
        reply = self.expect(SID_AUTH_ACCOUNTLOGON)
        status = struct.unpack("<I", reply[:4])[0]
        if status != 0:
            return status, False
        salt, server_public_key = reply[4:36], reply[36:68]
        self.send(SID_AUTH_ACCOUNTLOGONPROOF, srp.client_proof(salt, server_public_key))
        reply = self.expect(SID_AUTH_ACCOUNTLOGONPROOF)
        status = struct.unpack("<I", reply[:4])[0]
        return status, reply[4:24] == srp.expected_server_proof()

    def enter_chat(self, username):
        """Return the name the server gave us in chat."""
        self.send(SID_ENTERCHAT, username.encode("latin-1") + b"\0\0")
        name, _offset = cstring(self.expect(SID_ENTERCHAT), 0)
        return name

    def join_channel(self, channel, flags=2):
        self.send(SID_JOINCHANNEL, struct.pack("<I", flags) + channel.encode("latin-1") + b"\0")

    def say(self, text):
        self.send(SID_CHATCOMMAND, text.encode("latin-1") + b"\0")

    def create_game(self, name, password="", host="host"):
        """Advertise a game the way Starcraft does; return the status, 0 for success."""
        info = ",44,14,6,2,1,1,1,3b2a2e2d,3,%s\r(2)Challenger.scm\r" % host
        self.send(SID_STARTADVEX3, struct.pack("<HHIHHII", 0, 0, 0, 2, 1, 0, 0)
                  + name.encode("latin-1") + b"\0" + password.encode("latin-1") + b"\0"
                  + info.encode("latin-1") + b"\0")
        return struct.unpack("<I", self.expect(SID_STARTADVEX3)[:4])[0]

    def texts(self, seconds=1.0):
        """The texts of the chat events that arrive in the next moment."""
        found = []
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                found.append(self.next_event(max(0.05, deadline - time.time()))[2])
            except AssertionError:
                break
        return found

    def next_event(self, timeout=None):
        """Return the next chat event as (event id, username, text)."""
        payload = self.expect(SID_CHATEVENT, timeout)
        event_id = struct.unpack("<I", payload[:4])[0]
        username, offset = cstring(payload, 24)
        text, _offset = cstring(payload, offset)
        return event_id, username, text

    def wait_text(self, text, timeout=None):
        """Skip chat events until one carries exactly this text; return (event id, username)."""
        deadline = time.time() + (timeout or self.timeout)
        seen = []
        while True:
            remaining = deadline - time.time()
            try:
                if remaining <= 0:
                    raise AssertionError("timed out")
                got, who, got_text = self.next_event(remaining)
            except AssertionError:
                raise AssertionError("timed out waiting for chat text %r; saw %r" % (text, seen))
            seen.append((got, who, got_text))
            if got_text == text:
                return got, who

    def wait_event(self, event_id, username=None, timeout=None):
        """Skip chat events until a matching one arrives; return (username, text)."""
        deadline = time.time() + (timeout or self.timeout)
        seen = []
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise AssertionError("timed out waiting for chat event 0x%02x from %r; saw %r"
                                     % (event_id, username, seen))
            try:
                got, who, text = self.next_event(remaining)
            except AssertionError:
                raise AssertionError("timed out waiting for chat event 0x%02x from %r; saw %r"
                                     % (event_id, username, seen))
            seen.append((got, who, text))
            if got == event_id and (username is None or who.lower() == username.lower()):
                return who, text

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass
