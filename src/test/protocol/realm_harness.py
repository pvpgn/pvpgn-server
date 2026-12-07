"""Helpers for the Diablo II realm tests.

A closed realm is three servers: bnetd, the realm server d2cs (characters and
the game list) and the database server d2dbs (character saves and ladder).
Games themselves run on a game server, d2gs, which needs the Diablo II game
files and so cannot be part of these tests. GameServer below stands in for
it: it speaks the game server's side of the protocols to d2cs and d2dbs.
"""

import socket
import struct
import time

import pvpgn_harness as harness

SID_LOGONREALMEX = 0x3e
SID_QUERYREALMS2 = 0x40

# realm server packets, as seen from the game client
MCP_STARTUP = 0x01
MCP_CHARCREATE = 0x02
MCP_CREATEGAME = 0x03
MCP_JOINGAME = 0x04
MCP_GAMELIST = 0x05
MCP_GAMEINFO = 0x06
MCP_CHARLOGON = 0x07
MCP_CHARDELETE = 0x0a
MCP_LADDER = 0x11
MCP_MOTD = 0x12
MCP_CANCELGAMECREATE = 0x13
MCP_CREATEQUEUE = 0x14
MCP_CHARRANK = 0x16
MCP_CHARLIST = 0x17
MCP_CHARUPGRADE = 0x18
MCP_CHARLIST2 = 0x19

# between the realm server and a game server
GS_AUTHREQ = 0x10
GS_AUTHREPLY = 0x11
GS_SETGSINFO = 0x12
GS_ECHO = 0x13
GS_CONTROL = 0x14
GS_SETINITINFO = 0x15
GS_SETCONFFILE = 0x16
GS_CREATEGAME = 0x20
GS_JOINGAME = 0x21
GS_UPDATEGAMEINFO = 0x22
GS_CLOSEGAME = 0x23

# between the database server and a game server
DBS_SAVE_DATA = 0x30
DBS_GET_DATA = 0x31
DBS_UPDATE_LADDER = 0x32
DBS_CHAR_LOCK = 0x33
DBS_ECHO = 0x34

DATA_CHARSAVE = 1
DATA_PORTRAIT = 2


def cstring(text):
    if isinstance(text, str):
        text = text.encode("latin-1")
    return text + b"\0"


def split_cstrings(data, count):
    """Split off count NUL terminated strings; return them and the rest."""
    strings = []
    for _ in range(count):
        end = data.index(b"\0")
        strings.append(data[:end].decode("latin-1"))
        data = data[end + 1:]
    return strings, data


def realm_list(client):
    """Ask bnetd for its realms; return a list of (name, description)."""
    client.send(SID_QUERYREALMS2)
    reply = client.expect(SID_QUERYREALMS2)
    _unknown, count = struct.unpack("<II", reply[:8])
    rest = reply[8:]
    realms = []
    for _ in range(count):
        (name, description), rest = split_cstrings(rest[4:], 2)
        realms.append((name, description))
    return realms


def realm_logon(client, realm):
    """Ask bnetd to hand us over to a realm.

    Returns None if it refuses, else (port, startup data): the realm server's
    port and the block that proves to it who we are.
    """
    client.send(SID_LOGONREALMEX, struct.pack("<I", 1) + bytes(20) + cstring(realm))
    reply = client.expect(SID_LOGONREALMEX)
    if len(reply) < 72:
        return None
    port = struct.unpack(">H", reply[20:22])[0]
    if port == 0:
        return None
    # the client passes most of the reply on untouched, minus address and port
    return port, reply[:16] + reply[24:72] + reply[72:]


class _PacketSocket:
    """A connection with length prefixed packets and a little-endian header."""

    header = "<HH"
    first_byte = b""

    def __init__(self, port, timeout=10.0):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.timeout = timeout
        self.buffer = b""
        if self.first_byte:
            self.sock.sendall(self.first_byte)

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
            except OSError:
                data = b""
            if not data:
                raise AssertionError("the server closed the connection")
            self.buffer += data

    def _recv_raw(self, timeout=None):
        deadline = time.time() + (self.timeout if timeout is None else timeout)
        size = struct.calcsize(self.header)
        self._fill(size, deadline)
        fields = struct.unpack(self.header, self.buffer[:size])
        self._fill(fields[0], deadline)
        payload = self.buffer[size:fields[0]]
        self.buffer = self.buffer[fields[0]:]
        return fields[1:], payload

    def is_closed(self, timeout=3.0):
        """True if the server closes the connection within the timeout."""
        try:
            while True:
                self._recv_raw(timeout)
        except AssertionError as error:
            return "closed" in str(error)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class RealmClient(_PacketSocket):
    """A Diablo II client connected to the realm server d2cs."""

    header = "<HB"
    first_byte = b"\x01"

    def send(self, packet_type, payload=b""):
        self.sock.sendall(struct.pack("<HB", len(payload) + 3, packet_type) + payload)

    def recv(self, timeout=None):
        (packet_type,), payload = self._recv_raw(timeout)
        return packet_type, payload

    def expect(self, packet_type, timeout=None):
        deadline = time.time() + (self.timeout if timeout is None else timeout)
        while True:
            got, payload = self.recv(max(0.01, deadline - time.time()))
            if got == packet_type:
                return payload

    def startup(self, startup_data):
        self.send(MCP_STARTUP, startup_data)
        return struct.unpack("<I", self.expect(MCP_STARTUP)[:4])[0]

    def create_character(self, name, character_class=1, status=0x20):
        self.send(MCP_CHARCREATE, struct.pack("<HHH", character_class, 0, status) + cstring(name))
        return struct.unpack("<I", self.expect(MCP_CHARCREATE)[:4])[0]

    def characters(self, wanted=8, with_expiry=True):
        """Return (number the server says it sent, list of (name, portrait))."""
        packet_type = MCP_CHARLIST2 if with_expiry else MCP_CHARLIST
        self.send(packet_type, struct.pack("<HH", wanted, 0))
        reply = self.expect(packet_type)
        _maxchar, count, _zero, _count2 = struct.unpack("<HHHH", reply[:8])
        rest = reply[8:]
        result = []
        for _ in range(count):
            if with_expiry:
                rest = rest[4:]
            (name, portrait), rest = split_cstrings(rest, 2)
            result.append((name, portrait))
        return count, result

    def logon_character(self, name):
        self.send(MCP_CHARLOGON, cstring(name))
        return struct.unpack("<I", self.expect(MCP_CHARLOGON)[:4])[0]

    def delete_character(self, name):
        self.send(MCP_CHARDELETE, struct.pack("<H", 0) + cstring(name))
        return struct.unpack("<I", self.expect(MCP_CHARDELETE)[2:6])[0]

    def motd(self):
        self.send(MCP_MOTD)
        reply = self.expect(MCP_MOTD)
        return reply[1:].split(b"\0")[0].decode("latin-1")

    def create_game(self, name, password="", description="", seqno=2, flags=0, level_difference=0, players=8):
        self.send(MCP_CREATEGAME, struct.pack("<HIBBB", seqno, flags, 1, level_difference, players)
                  + cstring(name) + cstring(password) + cstring(description))

    def create_game_reply(self, timeout=None):
        """Return (seqno, game id, status)."""
        reply = self.expect(MCP_CREATEGAME, timeout)
        seqno, game_id, _zero, status = struct.unpack("<HHHI", reply[:10])
        return seqno, game_id, status

    def join_game(self, name, password="", seqno=3):
        self.send(MCP_JOINGAME, struct.pack("<H", seqno) + cstring(name) + cstring(password))

    def join_game_reply(self, timeout=None):
        """Return (game id, address, token, status)."""
        reply = self.expect(MCP_JOINGAME, timeout)
        _seqno, game_id, _zero, address, token, status = struct.unpack("<HHHIII", reply[:18])
        return game_id, address, token, status

    def game_list(self, seqno=4, flags=0, timeout=1.0):
        """Return the listed games as (name, players, description).

        The server ends a list with an empty entry, but sends nothing at all
        when there is no game to list.
        """
        self.send(MCP_GAMELIST, struct.pack("<HI", seqno, flags) + cstring(""))
        games = []
        while True:
            try:
                reply = self.expect(MCP_GAMELIST, timeout)
            except AssertionError as error:
                if games or "timed out" not in str(error):
                    raise
                return games
            _seqno, token, players, _flags = struct.unpack("<HIBI", reply[:11])
            (name, description), _rest = split_cstrings(reply[11:], 2)
            if not name:
                return games
            games.append((name, players, description))

    def game_info(self, name, seqno=5):
        """Return (maximum players, current players, names of the characters)."""
        self.send(MCP_GAMEINFO, struct.pack("<H", seqno) + cstring(name))
        reply = self.expect(MCP_GAMEINFO)
        _seqno, _flags, _elapsed, _level, _difference, maximum, current = struct.unpack("<HIIBBBB", reply[:14])
        rest = reply[14 + 32:]
        (_description,), rest = split_cstrings(rest, 1)
        names, _rest = split_cstrings(rest, current)
        return maximum, current, names


class GameServer(_PacketSocket):
    """The game server's connection to the realm server d2cs."""

    header = "<HHI"
    first_byte = b"\x64"

    def __init__(self, port, timeout=10.0):
        super().__init__(port, timeout)
        self.seqno = 100
        self.realm = None
        self.auth_status = None

    def send(self, packet_type, payload=b"", seqno=None):
        if seqno is None:
            self.seqno += 1
            seqno = self.seqno
        self.sock.sendall(struct.pack("<HHI", len(payload) + 8, packet_type, seqno) + payload)

    def recv(self, timeout=None):
        """Return (type, seqno, payload); keep-alive requests are answered."""
        while True:
            (packet_type, seqno), payload = self._recv_raw(timeout)
            if packet_type == GS_ECHO:
                self.send(GS_ECHO, seqno=seqno)
                continue
            return packet_type, seqno, payload

    def expect(self, packet_type, timeout=None):
        deadline = time.time() + (self.timeout if timeout is None else timeout)
        while True:
            got, seqno, payload = self.recv(max(0.01, deadline - time.time()))
            if got == packet_type:
                return seqno, payload

    def authenticate(self, version=0, checksum=0, max_games=10):
        """Log on as a game server and announce how many games we can run."""
        seqno, payload = self.expect(GS_AUTHREQ)
        self.realm = payload[8:].split(b"\0")[0].decode("latin-1")
        self.send(GS_AUTHREPLY, struct.pack("<IIII", version, checksum, 0, 0) + bytes(128), seqno=seqno)
        _seqno, payload = self.expect(GS_AUTHREPLY)
        self.auth_status = struct.unpack("<I", payload[:4])[0]
        if self.auth_status == 0:
            self.send(GS_SETGSINFO, struct.pack("<II", max_games, 0))
        return self.auth_status

    def accept_game(self, game_id, result=0, timeout=None):
        """Wait for a request to create a game and answer it.

        Returns the request: flags (ladder, expansion, difficulty, hardcore)
        and the strings name, password, description, account, character, ip.
        """
        seqno, payload = self.expect(GS_CREATEGAME, timeout)
        flags = struct.unpack("<BBBB", payload[:4])
        strings, _rest = split_cstrings(payload[4:], 6)
        self.send(GS_CREATEGAME, struct.pack("<II", result, game_id), seqno=seqno)
        return flags, strings

    def accept_player(self, result=0, timeout=None):
        """Wait for a request to let a player in and answer it.

        Returns (game id, token, character, account, ip).
        """
        seqno, payload = self.expect(GS_JOINGAME, timeout)
        game_id, token = struct.unpack("<II", payload[:8])
        strings, _rest = split_cstrings(payload[8:], 3)
        self.send(GS_JOINGAME, struct.pack("<II", result, game_id), seqno=seqno)
        return (game_id, token) + tuple(strings)

    def player_entered(self, game_id, character, level=1, character_class=1):
        self.send(GS_UPDATEGAMEINFO, struct.pack("<IIII", 1, game_id, level, character_class) + cstring(character))

    def player_left(self, game_id, character, level=1, character_class=1):
        self.send(GS_UPDATEGAMEINFO, struct.pack("<IIII", 2, game_id, level, character_class) + cstring(character))

    def close_game(self, game_id):
        self.send(GS_CLOSEGAME, struct.pack("<I", game_id))


class DatabaseLink(_PacketSocket):
    """The game server's connection to the database server d2dbs."""

    header = "<HHI"
    first_byte = b"\x65"

    def __init__(self, port, realm, timeout=10.0):
        super().__init__(port, timeout)
        self.realm = realm
        self.seqno = 500

    def send(self, packet_type, payload=b"", seqno=None):
        if seqno is None:
            self.seqno += 1
            seqno = self.seqno
        self.sock.sendall(struct.pack("<HHI", len(payload) + 8, packet_type, seqno) + payload)
        return seqno

    def expect(self, packet_type, timeout=None):
        deadline = time.time() + (self.timeout if timeout is None else timeout)
        while True:
            (got, seqno), payload = self._recv_raw(max(0.01, deadline - time.time()))
            if got == DBS_ECHO:
                self.send(DBS_ECHO, seqno=seqno)
            elif got == packet_type:
                return payload

    def _who(self, account, character):
        return cstring(account) + cstring(character) + cstring(self.realm)

    def save(self, account, character, data, kind=DATA_CHARSAVE):
        """Store a character save or portrait; return the status (0 is success)."""
        self.send(DBS_SAVE_DATA, struct.pack("<HH", kind, len(data)) + self._who(account, character) + data)
        return struct.unpack("<I", self.expect(DBS_SAVE_DATA)[:4])[0]

    def load(self, account, character, kind=DATA_CHARSAVE):
        """Fetch a character save; return (status, data)."""
        self.send(DBS_GET_DATA, struct.pack("<H", kind) + self._who(account, character))
        reply = self.expect(DBS_GET_DATA)
        status, _created, _ladder, _kind, length = struct.unpack("<IIIHH", reply[:16])
        (_name,), data = split_cstrings(reply[16:], 1)
        return status, data[:length]

    def lock(self, account, character, locked):
        self.send(DBS_CHAR_LOCK, struct.pack("<I", 1 if locked else 0) + self._who(account, character))

    def update_ladder(self, character, level, experience, character_class=1, status=0):
        self.send(DBS_UPDATE_LADDER, struct.pack("<IIIHH", level, experience, 0, character_class, status)
                  + cstring(character) + cstring(self.realm))
