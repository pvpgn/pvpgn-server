"""Helpers for the Westwood Online (WOL) protocol tests.

Westwood Online is the matchmaking service of the Command & Conquer games
(Tiberian Sun, Red Alert 2, Renegade, ...). On the wire it is IRC with extra
commands, plus three side services:

  * "servserv" - the server list, asked first (VERCHK/LOBCOUNT/WHERETO);
  * the chat/game server proper (CVERS/PASS/NICK/APGAR/SERIAL/USER, then IRC
    with JOINGAME, GAMEOPT, PAGE, FINDUSER, ...);
  * the ladder service (LISTSEARCH/RUNGSEARCH), one request per connection;
  * "apireg", the account registration service (KEY=value lines, END);
  * "gameres", a binary service the game sends its results to.

In bnetd the first three share the WOL listening addresses and are told apart
by the first command the client sends; apireg and gameres have their own.

Only the Python standard library is used.
"""

import os
import re
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pvpgn_harness as harness  # noqa: E402

# Product numbers ("SKU") a client sends in CVERS/VERCHK, see common/tag.cpp
SKU_WCHAT = 1000        # Westwood Chat, speaks the older WOLv1 dialect
SKU_REDALERT = 5376     # Red Alert 1 v3.03, WOLv1
SKU_TIBERIAN_SUN = 4608
SKU_RED_ALERT_2 = 8448
SKU_YURIS_REVENGE = 10496
SKU_RENEGADE = 3072

# Lobby channel type ("game type") of each product
CHANNEL_TYPE_TIBERIAN_SUN = 18
CHANNEL_TYPE_RED_ALERT_2 = 33

# Numeric replies the tests look at (common/irc_protocol.h)
RPL_GET_LOCALE = 309
RPL_SET_LOCALE = 310
RPL_LISTSTART = 321
RPL_LISTEND = 323
RPL_GAME_CHANNEL = 326
RPL_CHANNEL = 327
RPL_GET_CODEPAGE = 328
RPL_SET_CODEPAGE = 329
RPL_TOPIC = 332
RPL_GET_BUDDY = 333
RPL_ADD_BUDDY = 334
RPL_DEL_BUDDY = 335
RPL_NAMREPLY = 353
RPL_BATTLECLAN = 358
RPL_ENDOFNAMES = 366
RPL_MOTDSTART = 375
RPL_ENDOFMOTD = 376
RPL_BAD_LOGIN = 378
RPL_VERCHK_NONREQ = 379
RPL_FIND_USER = 388
RPL_PAGE = 389
RPL_FIND_USER_EX = 398
RPL_GET_INSIDER = 399
ERR_NOSUCHNICK = 401
ERR_NOSUCHCHANNEL = 403
ERR_UNKNOWNCOMMAND = 421
ERR_NICKNAMEINUSE = 433
ERR_IDNOEXIST = 439
ERR_NOTONCHANNEL = 442
ERR_NEEDMOREPARAMS = 461
ERR_ALREADYREGISTRED = 462
ERR_CHANNELISFULL = 471
ERR_BADCHANNELKEY = 475
ERR_GAMEHASCLOSED = 478
RPL_UPDATE_NONEX = 602
RPL_WOLSERV = 605
RPL_QUIT = 607
RPL_GAMERESSERV = 608
RPL_LADDERSERV = 609
RPL_LOBCOUNT = 610

_APGAR_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789./"


def apgar(password):
    """Encode a password the way a Westwood client does before sending it.

    The result is always eight characters. Passwords are at most eight
    characters long; the encoding is one-way. (The algorithm was published
    by Luigi Auriemma; it is the one in wchat.dat.)
    """
    data = password.encode("latin-1")
    if len(data) > 8:
        raise ValueError("Westwood passwords are at most 8 characters long")
    padded = data + b"\0" * (9 - len(data))
    out = []
    for index in range(len(data)):
        byte = padded[index]
        other = padded[len(data) - index]
        if byte & 1:
            value = ((byte << 1) & 0xff) & other
        else:
            value = byte ^ other
        out.append(value)
    out += [0] * (8 - len(out))
    return "".join(_APGAR_ALPHABET[value & 0x3f] for value in out)


class Message:
    """One line from the server: [:prefix] command param... [:text]."""

    def __init__(self, raw):
        self.raw = raw
        rest = raw
        self.prefix = ""
        if rest.startswith(":"):
            self.prefix, _, rest = rest[1:].partition(" ")
        head, sep, text = rest.partition(" :")
        self.text = text if sep else None
        words = head.split()
        self.command = words[0] if words else ""
        self.params = words[1:]
        # who sent it, for messages relayed from another user (nick!user@host)
        self.nick = self.prefix.split("!")[0]

    @property
    def numeric(self):
        return int(self.command) if self.command.isdigit() else None

    def __repr__(self):
        return "Message(%r)" % self.raw


class WolClient:
    """A Westwood Online client: an IRC-like line connection.

    Lines end in CR LF. `expect` skips lines until one matches, so tests
    state what they wait for and ignore whatever else the server says.
    """

    def __init__(self, port, timeout=10.0):
        self.text = harness.TextClient(port, timeout=timeout)
        self.sock = self.text.sock
        self.timeout = timeout
        self.nick = None
        self.seen = []

    def send(self, line):
        self.text.send(line)

    def send_raw(self, data):
        self.sock.sendall(data)

    def read_line(self, timeout=None):
        """The next line, parsed. Raises AssertionError on timeout or close."""
        raw = self.text.read_until("\n", timeout=timeout)
        message = Message(raw.rstrip("\r\n"))
        self.seen.append(message)
        return message

    def expect(self, command, timeout=None, where=None):
        """Skip lines until one has this command (a numeric or a word).

        `where`, if given, is a predicate the message must also satisfy.
        Returns the message; the skipped ones are returned by `skipped`.
        """
        wanted = "%03d" % command if isinstance(command, int) else command.upper()
        deadline = time.time() + (timeout or self.timeout)
        self._skipped = []
        while True:
            remaining = deadline - time.time()
            try:
                if remaining <= 0:
                    raise AssertionError("timed out")
                message = self.read_line(remaining)
            except AssertionError as error:
                raise AssertionError("%s while waiting for %s; skipped %r"
                                     % (error, wanted, [m.raw for m in self._skipped]))
            if message.command.upper() == wanted and (where is None or where(message)):
                return message
            self._skipped.append(message)

    def skipped(self):
        """The lines the last `expect` passed over."""
        return list(self._skipped)

    def collect(self, end, timeout=None):
        """All lines up to and including the one with command `end`."""
        last = self.expect(end, timeout)
        return self.skipped() + [last]

    def sync(self, timeout=None):
        """Wait until the server has processed everything sent so far.

        Uses GETINSIDER, which is answered at once and has no side effects.
        Only valid after login. Returns the lines that arrived meanwhile.
        """
        marker = "sync%d" % len(self.seen)
        self.send("GETINSIDER " + marker)
        self.expect(RPL_GET_INSIDER, timeout, where=lambda m: marker + "`0" in m.raw)
        return self.skipped()

    def is_closed(self, timeout=5.0):
        """True if the server closes the connection within the timeout."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.sock.settimeout(max(0.05, deadline - time.time()))
            try:
                data = self.sock.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return True
            if not data:
                return True
        return False

    def read_all(self, timeout=5.0):
        """Everything the server sends until it closes the connection."""
        data = self.text.buffer
        self.text.buffer = b""
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.sock.settimeout(max(0.05, deadline - time.time()))
            try:
                chunk = self.sock.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            data += chunk
        return data.decode("latin-1")

    # -- the login sequence ------------------------------------------------

    def send_login(self, nick, password, sku=SKU_TIBERIAN_SUN, apgar_text=None):
        """Send what a game sends to log in; does not wait for the outcome."""
        self.nick = nick
        self.send("CVERS 11015 %d" % sku)
        self.send("PASS supersecret")
        self.send("NICK " + nick)
        self.send("apgar %s 0" % (apgar(password) if apgar_text is None else apgar_text))
        self.send("SERIAL 0123456789012345678901")
        self.send("USER UserName HostName irc.westwood.com :RealName")

    def login(self, nick, password, sku=SKU_TIBERIAN_SUN):
        """Log in and wait for the end of the message of the day."""
        self.send_login(nick, password, sku)
        self.expect(RPL_ENDOFMOTD)
        return self

    def close(self):
        self.text.close()


def gameres_field(tag, datatype, data, length=None):
    """One field of a game result packet: tag, type, length, padded data."""
    if length is None:
        length = len(data)
    padded = data + b"\0" * (-len(data) % 4)
    return tag.encode("ascii") + struct.pack(">HH", datatype, length) + padded


def gameres_packet(fields, size=None):
    """A game result packet: 16 bit big-endian total size, 16 bit zero, fields."""
    body = b"".join(fields)
    if size is None:
        size = len(body) + 4
    return struct.pack(">HH", size, 0) + body


GAMERES_BYTE = 1
GAMERES_BOOL = 2
GAMERES_TIME = 5
GAMERES_INT = 6
GAMERES_STRING = 7
GAMERES_BIGINT = 20


def start_server(install_root, accounts=(), extra_config=None):
    """Start a bnetd with every Westwood Online service enabled.

    `accounts` are (username, password) or (username, password, attributes)
    tuples seeded on disk with their WOL password set. The returned server
    has the extra ports in `.ports`: "wolv1", "wolv2", "wgameres", "apireg".
    Clients of both dialects may connect to either WOL port; the server
    tells them apart by the product they announce.
    """
    # This server listens on ten ports. Another program can take one of them
    # between the moment it is picked and the moment the server opens it, so
    # a failed start is tried again with new ports.
    for attempt in range(3):
        server = harness.Server(install_root)
        for account in accounts:
            username, password = account[0], account[1]
            attributes = dict(account[2]) if len(account) > 2 else {}
            attributes.setdefault("WOL__auth__apgar", apgar(password))
            server.add_account(username, password, **attributes)
        ports = {name: harness.free_port() for name in ("wolv1", "wolv2", "wgameres", "apireg")}
        config = {
            "wolv1addrs": '"127.0.0.1:%d"' % ports["wolv1"],
            "wolv2addrs": '"127.0.0.1:%d"' % ports["wolv2"],
            "wgameresaddrs": '"127.0.0.1:%d"' % ports["wgameres"],
            "apiregaddrs": '"127.0.0.1:%d"' % ports["apireg"],
        }
        if extra_config:
            config.update(extra_config)
        try:
            server.start(extra_config=config)
        except RuntimeError as error:
            server.stop()
            server.cleanup()
            if attempt == 2:
                raise
            print("the test server did not start, trying again:\n%s" % error, file=sys.stderr)
            continue
        server.ports.update(ports)
        return server


def sanitizer_reports(log):
    """The sanitizer findings in a server log, one string per finding."""
    reports = []
    lines = log.splitlines()
    for index, line in enumerate(lines):
        if re.search(r"ERROR: (AddressSanitizer|LeakSanitizer)|runtime error:", line):
            reports.append("\n".join(lines[index:index + 14]))
    return reports
