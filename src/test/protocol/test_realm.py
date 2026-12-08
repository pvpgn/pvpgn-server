#!/usr/bin/env python3
"""Diablo II realm tests: bnetd, d2cs and d2dbs running together.

Usage:
    python3 test_realm.py --install-root <directory the servers were installed into>

A simulated game server takes the place of d2gs, which cannot run without
the Diablo II game files. See realm_harness.py.
"""

import argparse
import os
import random
import struct
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pvpgn_harness as harness  # noqa: E402
import realm_harness as realm  # noqa: E402

INSTALL_ROOT = None
SERVER = None
REALM = "Sanctuary"

CREATED, FAILED, NAME_TAKEN, NAME_REJECTED = 0x00, 0x01, 0x14, 0x15
GAME_NAME_TAKEN, NO_GAME_SERVER = 0x1f, 0x20
WRONG_GAME_PASSWORD, NO_SUCH_GAME = 0x29, 0x2a


def setUpModule():
    global SERVER
    SERVER = harness.Server(INSTALL_ROOT)
    SERVER.add_account("fuzzer", "fuzzpass")
    SERVER.start(realm=REALM)


def tearDownModule():
    code = SERVER.stop()
    log = SERVER.log_text()
    SERVER.cleanup()
    # On Windows the servers are stopped with TerminateProcess, which always
    # reports exit code 1.
    expected = 1 if os.name == "nt" else 0
    problems = ["%s exit code %s" % (name, value)
                for name, value in dict(SERVER.exit_codes, bnetd=code).items() if value != expected]
    markers = ("[fatal]", "ERROR: AddressSanitizer", "ERROR: LeakSanitizer", "runtime error:")
    problems += ["log contains %r" % marker for marker in markers if marker in log]
    if problems:
        lines = log.splitlines()
        first = next((i for i, line in enumerate(lines) if any(m in line for m in markers)), len(lines) - 40)
        raise AssertionError("the servers did not run or shut down cleanly: %s\n%s"
                             % (", ".join(problems), "\n".join(lines[max(first - 5, 0):first + 60])))


def save_checksum(data):
    """The checksum a Diablo II character save carries at offset 12."""
    checksum = 0
    for index, byte in enumerate(data):
        if 12 <= index < 16:
            byte = 0
        checksum = (((checksum << 1) | (checksum >> 31)) + byte) & 0xffffffff
    return checksum


def with_checksum(data):
    return data[:12] + struct.pack("<I", save_checksum(data)) + data[16:]


class RealmTestCase(unittest.TestCase):
    def setUp(self):
        self._open = []
        self.assertEqual(SERVER.stopped_servers(), [], SERVER.log_tail())

    def tearDown(self):
        for connection in self._open:
            connection.close()
        self.assertEqual(SERVER.stopped_servers(), [], SERVER.log_tail())

    def track(self, connection):
        self._open.append(connection)
        return connection

    def chat_client(self, account, password="secret1", product="D2XP", create=True):
        """A Diablo II client logged in to bnetd."""
        client = self.track(harness.BnetClient(SERVER.ports["bnet"], product))
        self.assertEqual(client.handshake(), 0)
        if create:
            self.assertEqual(client.create_account(account, password), 0)
        self.assertEqual(client.login(account, password), 0)
        return client

    def realm_client(self, account, **options):
        """A Diablo II client that went through bnetd to the realm server."""
        client = self.chat_client(account, **options)
        handover = realm.realm_logon(client, REALM)
        self.assertIsNotNone(handover, "bnetd refused the realm logon")
        port, startup = handover
        self.assertEqual(port, SERVER.ports["d2cs"])
        connection = self.track(realm.RealmClient(port))
        self.assertEqual(connection.startup(startup), 0)
        return connection

    def game_server(self):
        server = self.track(realm.GameServer(SERVER.ports["d2cs"]))
        self.assertEqual(server.authenticate(), 0)
        self.assertEqual(server.realm, REALM)
        return server

    def database(self):
        return self.track(realm.DatabaseLink(SERVER.ports["d2dbs"], REALM))

    def player(self, account, character):
        """A client that has picked a (new) character, ready to play."""
        client = self.realm_client(account)
        self.assertEqual(client.create_character(character), CREATED)
        self.assertEqual(client.logon_character(character), 0)
        return client

    def wait_for(self, condition, what, timeout=20.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if condition():
                return
            time.sleep(0.1)
        self.fail("timed out waiting for " + what)


class RealmLogonTests(RealmTestCase):
    def test_realm_is_listed(self):
        client = self.chat_client("Deckard")
        self.assertEqual(realm.realm_list(client), [(REALM, "test realm")])

    def test_unknown_realm_is_refused(self):
        client = self.chat_client("Wirt")
        self.assertIsNone(realm.realm_logon(client, "Nowhere"))

    def test_realm_server_checks_the_handover(self):
        client = self.chat_client("Griswold")
        port, startup = realm.realm_logon(client, REALM)
        # the last 20 bytes before the account name are the proof from bnetd
        forged = startup[:44] + bytes(20) + startup[64:]
        connection = self.track(realm.RealmClient(port))
        self.assertNotEqual(connection.startup(forged), 0)

    def test_handover_is_for_one_account(self):
        client = self.chat_client("Farnham")
        self.chat_client("Ogden")
        port, startup = realm.realm_logon(client, REALM)
        stolen = startup[:64] + b"Ogden\0"
        connection = self.track(realm.RealmClient(port))
        try:
            self.assertNotEqual(connection.startup(stolen), 0)
        except AssertionError as error:
            # dropping the connection is as good as a refusal
            if "closed" not in str(error):
                raise

    def test_nothing_works_before_logon(self):
        connection = self.track(realm.RealmClient(SERVER.ports["d2cs"]))
        connection.send(realm.MCP_CHARCREATE, struct.pack("<HHH", 1, 0, 0x20) + b"Sneaky\0")
        self.assertTrue(connection.is_closed())

    def test_ladder_request_for_unknown_type(self):
        # The ladder type indexed a table without a bounds check.
        client = self.player("Kashya", "Rogue")
        for ladder_type in (0xff, 0x7f, 36, 35, 34, 0):
            client.send(realm.MCP_LADDER, struct.pack("<BH", ladder_type, 0xffff))
        self.assertEqual(client.motd(), "No Message Of The Day Set")

    def test_message_of_the_day(self):
        client = self.player("Pepin", "Healer")
        self.assertEqual(client.motd(), "No Message Of The Day Set")


class CharacterTests(RealmTestCase):
    def test_create_list_and_delete(self):
        client = self.realm_client("Adria")
        self.assertEqual(client.characters(), (0, []))
        self.assertEqual(client.create_character("Witch", character_class=1), CREATED)
        self.assertEqual(client.create_character("Hermit", character_class=4), CREATED)
        for with_expiry in (True, False):
            count, characters = client.characters(with_expiry=with_expiry)
            self.assertEqual(count, 2)
            self.assertEqual(sorted(name for name, _portrait in characters), ["Hermit", "Witch"])
            self.assertTrue(all(portrait for _name, portrait in characters))
        self.assertEqual(client.delete_character("Witch"), 0)
        self.assertEqual([name for name, _portrait in client.characters()[1]], ["Hermit"])
        self.assertNotEqual(client.delete_character("Witch"), 0)

    def test_characters_survive_a_new_session(self):
        self.realm_client("Gillian").create_character("Barmaid")
        again = self.realm_client("Gillian", create=False)
        self.assertEqual([name for name, _portrait in again.characters()[1]], ["Barmaid"])
        self.assertEqual(again.logon_character("Barmaid"), 0)

    def test_name_is_unique_in_the_realm(self):
        first = self.realm_client("Celia")
        second = self.realm_client("Lester")
        self.assertEqual(first.create_character("Cow"), CREATED)
        self.assertEqual(first.create_character("Cow"), NAME_TAKEN)
        self.assertEqual(second.create_character("cow"), NAME_TAKEN)
        self.assertEqual(second.characters(), (0, []))

    def test_bad_names_are_rejected(self):
        client = self.realm_client("Tremain")
        for name in ("has space", "semi;colon", "../../etc", "..", ".hidden", "sla/sh", "back\\slash", "", "1digit"):
            self.assertNotEqual(client.create_character(name), CREATED, name)
        self.assertEqual(client.characters(), (0, []))

    def test_only_own_characters_can_be_used(self):
        owner = self.realm_client("Lachdanan")
        thief = self.realm_client("Leoric")
        self.assertEqual(owner.create_character("Knight"), CREATED)
        try:
            self.assertNotEqual(thief.logon_character("Knight"), 0)
            self.assertNotEqual(thief.delete_character("Knight"), 0)
        except AssertionError as error:
            if "closed" not in str(error):
                raise
        self.assertEqual([name for name, _portrait in owner.characters()[1]], ["Knight"])

    def test_character_limit(self):
        client = self.realm_client("Hoarder")
        for number in range(8):
            self.assertEqual(client.create_character("Mule" + "abcdefgh"[number]), CREATED)
        self.assertNotEqual(client.create_character("Mulei"), CREATED)
        self.assertEqual(client.characters()[0], 8)


class GameTests(RealmTestCase):
    def test_create_join_list_and_close(self):
        game_server = self.game_server()
        host = self.player("Tyrael", "Angel")
        guest = self.player("Marius", "Wanderer")

        host.create_game("Tristram", "", "to the cathedral")
        flags, strings = game_server.accept_game(7)
        self.assertEqual(strings, ["Tristram", "", "to the cathedral", "Tyrael", "Angel", "127.0.0.1"])
        _seqno, _game, status = host.create_game_reply()
        self.assertEqual(status, 0)

        host.join_game("Tristram")
        game_id, token, character, account, _address = game_server.accept_player()
        self.assertEqual((game_id, character, account), (7, "Angel", "Tyrael"))
        reply_game, _address, reply_token, status = host.join_game_reply()
        self.assertEqual((reply_game, reply_token, status), (7, token, 0))
        game_server.player_entered(7, "Angel", level=12)

        # the guest sees the game once somebody is in it
        self.wait_for(lambda: guest.game_list() == [("Tristram", 1, "to the cathedral")], "the game to be listed")
        self.assertEqual(guest.game_info("Tristram"), (8, 1, ["Angel"]))

        guest.join_game("Tristram")
        self.assertEqual(game_server.accept_player()[2:4], ("Wanderer", "Marius"))
        self.assertEqual(guest.join_game_reply()[3], 0)
        game_server.player_entered(7, "Wanderer")
        third = self.player("Baal", "Destroyer")
        self.wait_for(lambda: third.game_info("Tristram")[1] == 2, "both players to be counted")

        game_server.player_left(7, "Wanderer")
        game_server.close_game(7)
        self.wait_for(lambda: third.game_list() == [], "the game to disappear")
        third.join_game("Tristram")
        self.assertEqual(third.join_game_reply()[3], NO_SUCH_GAME)

    def test_game_password_and_duplicate_name(self):
        game_server = self.game_server()
        host = self.player("Natalya", "Assassin")
        guest = self.player("Fara", "Smith")
        host.create_game("Lut Gholein", "sesame")
        game_server.accept_game(8)
        self.assertEqual(host.create_game_reply()[2], 0)

        guest.create_game("lut gholein")
        self.assertEqual(guest.create_game_reply()[2], GAME_NAME_TAKEN)
        guest.join_game("Lut Gholein", "wrong")
        self.assertEqual(guest.join_game_reply()[3], WRONG_GAME_PASSWORD)
        guest.join_game("Lut Gholein", "sesame")
        game_server.accept_player()
        self.assertEqual(guest.join_game_reply()[3], 0)
        game_server.close_game(8)

    def test_game_server_refuses_the_game(self):
        game_server = self.game_server()
        host = self.player("Drognan", "Mage")
        host.create_game("Arcane")
        game_server.accept_game(0, result=1)
        self.assertNotEqual(host.create_game_reply()[2], 0)
        self.assertEqual(host.game_list(), [])

    def test_no_game_server(self):
        # without a game server the request waits in a queue
        host = self.player("Meshif", "Sailor")
        host.create_game("Kurast")
        position = struct.unpack("<I", host.expect(realm.MCP_CREATEQUEUE)[:4])[0]
        self.assertGreaterEqual(position, 1)
        # and is served as soon as one arrives
        game_server = self.game_server()
        self.assertEqual(game_server.accept_game(11)[1][0], "Kurast")
        self.assertEqual(host.create_game_reply()[2], 0)
        game_server.close_game(11)

    def test_games_end_when_the_game_server_goes_away(self):
        game_server = self.game_server()
        host = self.player("Ormus", "Sage")
        watcher = self.player("Hratli", "Smithy")
        host.create_game("Docks")
        game_server.accept_game(9)
        self.assertEqual(host.create_game_reply()[2], 0)
        game_server.close()
        def gone():
            watcher.join_game("Docks")
            return watcher.join_game_reply()[3] == NO_SUCH_GAME
        self.wait_for(gone, "the game to be dropped")

    def test_unknown_address_may_not_be_a_game_server(self):
        # only addresses in gameservlist are game servers; ours is, so check
        # the other half: a game server has to answer the challenge first
        impostor = self.track(realm.GameServer(SERVER.ports["d2cs"]))
        impostor.expect(realm.GS_AUTHREQ)
        impostor.send(realm.GS_CREATEGAME, struct.pack("<II", 0, 1))
        host = self.player("Alkor", "Potion")
        host.create_game("Flayer")
        host.expect(realm.MCP_CREATEQUEUE)
        host.send(realm.MCP_CANCELGAMECREATE)


class DatabaseTests(RealmTestCase):
    def test_save_and_load_a_character(self):
        self.player("Anya", "Frozen")
        database = self.database()
        status, original = database.load("Anya", "Frozen")
        self.assertEqual(status, 0)
        self.assertGreater(len(original), 16)

        # a character is locked to the game server that loaded it
        self.assertEqual(database.load("Anya", "Frozen")[0], 2)
        changed = with_checksum(original + bytes(range(200)))
        self.assertEqual(database.save("Anya", "Frozen", changed), 0)
        database.lock("Anya", "Frozen", False)
        self.assertEqual(database.load("Anya", "Frozen"), (0, changed))

    def test_save_and_load_a_large_character(self):
        # a character with a full inventory takes several kilobytes
        self.player("Halbu", "Anvil")
        database = self.database()
        _status, original = database.load("Halbu", "Anvil")
        for size in (3000, 4000, 7000):
            padding = bytes(index % 251 for index in range(size - len(original)))
            changed = with_checksum(original + padding)
            self.assertEqual(database.save("Halbu", "Anvil", changed), 0, "saving %d bytes" % size)
            database.lock("Halbu", "Anvil", False)
            self.assertEqual(database.load("Halbu", "Anvil"), (0, changed), "loading %d bytes" % size)

    def test_corrupt_save_is_refused(self):
        self.player("Nihlathak", "Traitor")
        database = self.database()
        _status, original = database.load("Nihlathak", "Traitor")
        broken = original[:12] + struct.pack("<I", save_checksum(original) ^ 1) + original[16:]
        self.assertNotEqual(database.save("Nihlathak", "Traitor", broken), 0)
        database.lock("Nihlathak", "Traitor", False)
        self.assertEqual(database.load("Nihlathak", "Traitor"), (0, original))

    def test_unknown_character(self):
        database = self.database()
        self.assertNotEqual(database.load("Nobody", "Missing")[0], 0)

    def test_names_cannot_leave_the_save_directory(self):
        # a refused request gets an error or no answer at all, never success
        def refused(request):
            database = self.track(realm.DatabaseLink(SERVER.ports["d2dbs"], REALM, timeout=1.5))
            try:
                return request(database) != 0
            except AssertionError as error:
                return "timed out" in str(error) or "closed" in str(error)

        for account, character in (("..", "passwd"), ("../../etc", "passwd"), ("a/b", "c"), ("ok", "../x"),
                                   ("ok", ".."), ("a\\b", "c"), (".hidden", "x")):
            self.assertTrue(refused(lambda database: database.load(account, character)[0]), (account, character))
            self.assertTrue(refused(lambda database: database.save(account, character, with_checksum(bytes(100)))),
                            (account, character))
        escaped = [path for path in ("x", "passwd") if os.path.exists(os.path.join(SERVER.root, "var", "pvpgn", path))]
        self.assertEqual(escaped, [])

    def test_ladder_update_and_lock(self):
        self.player("Larzuk", "Socket")
        database = self.database()
        database.lock("Larzuk", "Socket", True)
        database.update_ladder("Socket", level=42, experience=1234567)
        self.assertEqual(database.load("Larzuk", "Socket")[0], 2)
        database.lock("Larzuk", "Socket", False)
        self.assertEqual(database.load("Larzuk", "Socket")[0], 0)


class RandomPacketTests(RealmTestCase):
    """Seeded random packets on every realm protocol. The servers may drop
    the connection, but all three must keep running. Most useful against a
    sanitizer build. Set PVPGN_FUZZ_ROUNDS to change the number of rounds."""

    SIZES = (0, 1, 2, 3, 4, 7, 8, 16, 20, 24, 33, 64, 200, 1000, 3000)

    def payload(self, rng):
        kind = rng.randrange(7)
        size = rng.choice(self.SIZES)
        if kind == 0:
            return bytes(rng.getrandbits(8) for _ in range(size))
        if kind == 1:
            return b"\xff" * size
        if kind == 2:
            return b"\0" * size
        if kind == 3:
            return b"A" * size
        if kind == 4:
            return struct.pack("<I", rng.choice((0, 1, 0xffffffff, 0x7fffffff, 0x80000000))) * max(1, size // 4)
        if kind == 5:
            # a plausible fixed part followed by strings
            head = bytes(rng.getrandbits(8) for _ in range(rng.choice((0, 2, 4, 6, 8, 16))))
            return head + b"".join(rng.choice((b"name\0", b"\0", b"../x\0", b"A" * 40 + b"\0", b"%s%n\0", b"fuzzer\0"))
                                   for _ in range(rng.randrange(1, 7)))
        return bytes(rng.getrandbits(8) for _ in range(size // 2)) + b"name\0%s%n%x\0"

    def drain(self, connection):
        connection.sock.settimeout(0.05)
        try:
            connection.sock.recv(65536)
        except OSError:
            pass

    def rounds(self):
        return int(os.environ.get("PVPGN_FUZZ_ROUNDS", "60"))

    def fuzz(self, seed, open_connection, types, header):
        """open_connection(rng) returns a connection; header(type, payload) the bytes to send."""
        rng = random.Random(seed)
        last = None
        for round_number in range(self.rounds()):
            connection = None
            try:
                connection = open_connection(rng)
                for _ in range(rng.randrange(1, 12)):
                    packet_type = rng.choice(types) if rng.randrange(4) else rng.randrange(256)
                    payload = self.payload(rng)
                    last = (packet_type, len(payload), payload[:24])
                    data = header(packet_type, payload)
                    if rng.randrange(10) == 0:
                        # a length field that disagrees with the payload
                        data = struct.pack("<H", rng.choice((0, 1, 2, 3, 7, 8, 0xffff, len(data) + 5))) + data[2:]
                    connection.sock.sendall(data)
                self.drain(connection)
            except (AssertionError, OSError):
                pass
            finally:
                if connection:
                    connection.close()
            self.assertEqual(SERVER.stopped_servers(), [],
                             "a server died (seed %d, round %d, last packet %r)\n%s"
                             % (seed, round_number, last, SERVER.log_tail()))

    @staticmethod
    def client_header(packet_type, payload):
        return struct.pack("<HB", len(payload) + 3, packet_type) + payload

    @staticmethod
    def server_header(packet_type, payload):
        return struct.pack("<HHI", len(payload) + 8, packet_type, 1) + payload

    def test_realm_client_packets(self):
        client_types = list(range(0x00, 0x1a))
        character = ["Fuzzy"]

        def open_connection(rng):
            stage = rng.randrange(3)
            if stage == 0:
                return realm.RealmClient(SERVER.ports["d2cs"])
            connection = self.realm_client("fuzzer", password="fuzzpass", create=False)
            if stage == 2:
                if connection.create_character(character[0]) not in (CREATED, NAME_TAKEN):
                    return connection
                connection.logon_character(character[0])
            return connection

        self.fuzz(11, open_connection, client_types, self.client_header)
        self.assertEqual(self.realm_client("fuzzer", password="fuzzpass", create=False).characters()[0] >= 0, True)

    def test_game_server_packets_to_realm_server(self):
        types = [0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x20, 0x21, 0x22, 0x23]
        host = self.player("Qual-Kehk", "Captain")

        def open_connection(rng):
            connection = realm.GameServer(SERVER.ports["d2cs"])
            stage = rng.randrange(3)
            if stage >= 1:
                connection.authenticate()
            if stage == 2:
                host.create_game("Fuzz%d" % rng.randrange(10 ** 6))
                connection.accept_game(rng.randrange(1, 50))
            return connection

        self.fuzz(12, open_connection, types, self.server_header)
        # still serving: a new game server can log on and host a game
        game_server = self.game_server()
        host = self.player("Malah", "Elder")
        host.create_game("AfterFuzz")
        game_server.accept_game(60)
        self.assertEqual(host.create_game_reply()[2], 0)

    def test_game_server_packets_to_database_server(self):
        types = [0x30, 0x31, 0x32, 0x33, 0x34]
        self.fuzz(13, lambda rng: realm.DatabaseLink(SERVER.ports["d2dbs"], REALM), types, self.server_header)
        # Still serving. d2dbs keeps one connection per game server address and
        # drops the others when a new one logs on, so a connection made while
        # the last random one is still being processed can be closed: retry.
        def answers():
            try:
                link = self.track(realm.DatabaseLink(SERVER.ports["d2dbs"], REALM, timeout=3))
                return link.load("Nobody", "Missing")[0] != 0
            except AssertionError:
                return False
        self.wait_for(answers, "d2dbs to answer after the random packets", timeout=20)

    def test_realm_server_packets_to_bnetd(self):
        # bnetd accepts realm servers on its game port; class 0x65 selects that protocol
        class RealmServerLink(realm.GameServer):
            first_byte = b"\x65"

        types = list(range(0x00, 0x20))
        self.fuzz(14, lambda rng: RealmServerLink(SERVER.ports["bnet"]), types, self.server_header)
        # the real realm server is still connected and working
        client = self.chat_client("Atma")
        self.assertEqual(realm.realm_list(client), [(REALM, "test realm")])
        self.assertIsNotNone(realm.realm_logon(client, REALM))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install-root", required=True, help="directory the servers were installed into")
    options, remaining = parser.parse_known_args()
    INSTALL_ROOT = options.install_root
    unittest.main(argv=[sys.argv[0]] + remaining, verbosity=2)
