#!/usr/bin/env python3
"""Protocol tests: start a real bnetd and drive it over its network protocols.

Usage:
    python3 test_protocol.py --install-root <directory bnetd was installed into>

The install root is only read. The server runs from a temporary copy,
listens on loopback ports picked at start-up, and is not announced to
any tracker.
"""

import argparse
import os
import random
import socket
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pvpgn_harness as harness  # noqa: E402

INSTALL_ROOT = None
SERVER = None


def raw_attribute(data):
    """The way the server stores binary account attributes."""
    return "".join("%02X " % byte for byte in data)


def hash_text(words):
    return "".join("%08x" % word for word in words)


def old_warcraft3_accounts():
    """Accounts as older servers stored them: name -> (password, salt, verifier, passhash1)."""
    accounts = {}
    nothing = hash_text(harness.xsha1(b""))

    def verifier_for(name, password, wanted):
        for counter in range(1, 200000):
            salt = counter.to_bytes(32, "little")
            verifier = harness.Srp(name, password).verifier(salt)
            if wanted(verifier):
                return salt, verifier
        raise RuntimeError("no suitable salt found")

    # the usual case: no NUL among the first 17 bytes of the verifier
    salt, verifier = verifier_for("oldhero", "Kingslayer", lambda v: 0 not in v[:17])
    accounts["oldhero"] = ("Kingslayer", salt, verifier, nothing)
    # an early NUL: the bytes before it were hashed as if they were the password
    salt, verifier = verifier_for("oldmage", "Fireball", lambda v: 0 in v[1:4] and 0 != v[0]
                                  and all(32 < byte < 127 for byte in v[:v.index(0)]))
    accounts["oldmage"] = ("Fireball", salt, verifier, hash_text(harness.xsha1(verifier[:verifier.index(0)].lower())))
    salt, verifier = verifier_for("bothgames", "Shared1", lambda v: True)
    accounts["bothgames"] = ("Shared1", salt, verifier, hash_text(harness.xsha1(b"shared1")))
    return accounts


def setUpModule():
    global SERVER
    SERVER = harness.Server(INSTALL_ROOT)
    # accounts that need rights a client cannot give itself
    SERVER.add_account("robot", "botpass", BNET__auth__botlogin="true")
    SERVER.add_account("ircfan", "ircpass")
    SERVER.add_account("fuzzer", "fuzzpass")
    SERVER.add_account("boss", "bosspass", BNET__auth__admin="true", BNET__auth__command_groups="255")
    for name, (password, salt, verifier, passhash) in old_warcraft3_accounts().items():
        SERVER.add_account(name, password, BNET__acct__passhash1=passhash,
                           BNET__acct__salt=raw_attribute(salt), BNET__acct__verifier=raw_attribute(verifier))
    SERVER.start()


def tearDownModule():
    code = SERVER.stop()
    log = SERVER.log_text()
    SERVER.cleanup()
    # The server must survive everything the tests threw at it and then shut
    # down cleanly. On Windows it is stopped with TerminateProcess, which
    # always reports exit code 1.
    problems = []
    if code != (1 if os.name == "nt" else 0):
        problems.append("exit code %s" % code)
    for marker in ("[fatal]", "ERROR: AddressSanitizer", "ERROR: LeakSanitizer", "runtime error:"):
        if marker in log:
            problems.append("log contains %r" % marker)
    if problems:
        lines = log.splitlines()
        first = next((i for i, line in enumerate(lines) if any(m in line for m in
                      ("AddressSanitizer", "LeakSanitizer", "runtime error:", "[fatal]"))), len(lines) - 40)
        raise AssertionError("bnetd did not run or shut down cleanly: %s\n%s"
                             % (", ".join(problems), "\n".join(lines[max(first - 5, 0):first + 60])))


class ProtocolTestCase(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SERVER.is_running(), "bnetd is not running\n" + SERVER.log_tail())
        self._clients = []

    def tearDown(self):
        for client in self._clients:
            client.close()
        self.assertTrue(SERVER.is_running(), "bnetd died during the test\n" + SERVER.log_tail())

    def game_client(self, product="STAR"):
        client = harness.BnetClient(SERVER.ports["bnet"], product)
        self._clients.append(client)
        return client

    def text_client(self, service):
        client = harness.TextClient(SERVER.ports[service])
        self._clients.append(client)
        return client

    def logged_in(self, username, password="secret", product="STAR", create=True):
        """A game client that has created (optionally) and logged in to an account."""
        client = self.game_client(product)
        self.assertEqual(client.handshake(), 0, "version check was refused")
        if create:
            self.assertEqual(client.create_account(username, password), 0)
        self.assertEqual(client.login(username, password), 0)
        return client


class AccountTests(ProtocolTestCase):
    def test_create_account_and_login(self):
        client = self.game_client()
        self.assertEqual(client.handshake(), 0)
        self.assertEqual(client.create_account("alice", "Wonderland"), 0)
        self.assertEqual(client.login("alice", "Wonderland"), 0)
        self.assertEqual(client.enter_chat("alice"), "alice")

    def test_password_is_not_case_sensitive(self):
        self.logged_in("casey", "MixedCase")
        again = self.game_client()
        again.handshake()
        self.assertEqual(again.login("casey", "mixedcase"), 0)

    def test_wrong_password_is_refused(self):
        self.logged_in("bob", "right")
        other = self.game_client()
        other.handshake()
        self.assertEqual(other.login("bob", "wrong"), 2)

    def test_unknown_account_is_refused(self):
        client = self.game_client()
        client.handshake()
        self.assertEqual(client.login("nobody-here", "whatever"), 1)

    def test_duplicate_account_is_refused(self):
        self.logged_in("carol")
        other = self.game_client()
        other.handshake()
        self.assertNotEqual(other.create_account("carol", "another"), 0)
        # names differing only in case are the same account
        self.assertNotEqual(other.create_account("CAROL", "another"), 0)

    def test_invalid_account_name_is_refused(self):
        client = self.game_client()
        client.handshake()
        self.assertNotEqual(client.create_account("bad name!", "secret"), 0)

    def test_account_survives_reconnect(self):
        first = self.logged_in("dave", "persist")
        first.close()
        second = self.logged_in("dave", "persist", create=False)
        self.assertEqual(second.enter_chat("dave"), "dave")


class Warcraft3LoginTests(ProtocolTestCase):
    """The Warcraft III login: the password is proven, never sent."""

    # 0 is plain success; 14 is success plus "please register an e-mail address"
    LOGGED_IN = (0, 14)

    def w3_client(self, product="W3XP"):
        client = self.game_client(product)
        self.assertEqual(client.handshake(), 0)
        return client

    def test_create_account_and_login(self):
        client = self.w3_client()
        self.assertEqual(client.create_account_srp("Arthas", "Frostmourne"), 0)
        status, server_proof_ok = client.login_srp("Arthas", "Frostmourne")
        self.assertIn(status, self.LOGGED_IN)
        # the server proved in turn that it holds the right verifier
        self.assertTrue(server_proof_ok)
        self.assertEqual(client.enter_chat("Arthas"), "Arthas")

    def test_name_and_password_are_not_case_sensitive(self):
        client = self.w3_client()
        self.assertEqual(client.create_account_srp("Jaina", "Proudmoore"), 0)
        again = self.w3_client("WAR3")
        status, server_proof_ok = again.login_srp("JAINA", "proudmoore")
        self.assertIn(status, self.LOGGED_IN)
        self.assertTrue(server_proof_ok)

    def test_wrong_password_is_refused(self):
        client = self.w3_client()
        self.assertEqual(client.create_account_srp("Thrall", "Doomhammer"), 0)
        other = self.w3_client()
        status, _server_proof_ok = other.login_srp("Thrall", "doomhammer2")
        self.assertEqual(status, 2)

    def test_unknown_account_is_refused(self):
        client = self.w3_client()
        status, _server_proof_ok = client.login_srp("NoSuchHero", "whatever")
        self.assertEqual(status, 1)

    def test_duplicate_account_is_refused(self):
        client = self.w3_client()
        self.assertEqual(client.create_account_srp("Uther", "Lightbringer"), 0)
        self.assertNotEqual(client.create_account_srp("uther", "another"), 0)

    def test_long_password(self):
        # name, ':' and password together are exactly one 64 byte hash block
        client = self.w3_client()
        password = "p" * 55
        self.assertEqual(client.create_account_srp("Illidan8", password), 0)
        status, server_proof_ok = client.login_srp("Illidan8", password)
        self.assertIn(status, self.LOGGED_IN)
        self.assertTrue(server_proof_ok)

    def test_chat_with_a_legacy_client(self):
        hero = self.w3_client()
        self.assertEqual(hero.create_account_srp("Tyrande", "Whisperwind"), 0)
        self.assertIn(hero.login_srp("Tyrande", "Whisperwind")[0], self.LOGGED_IN)
        hero.enter_chat("Tyrande")
        marine = self.logged_in("marine")
        marine.enter_chat("marine")
        marine.say("/w Tyrande hello from another game")
        who, text = hero.wait_event(harness.EID_WHISPER, "marine")
        self.assertEqual(text, "hello from another game")


class Warcraft3LegacyPasswordTests(ProtocolTestCase):
    """An account made by a Warcraft III client has no password that the older
    games could check, so those logins must be refused. Older servers stored
    a hash for them that was not derived from the password."""

    def legacy_login(self, username, password):
        client = self.game_client("STAR")
        self.assertEqual(client.handshake(), 0)
        return client.login(username, password)

    def login_with_stored_hash(self, username, words):
        """Warcraft III login that answers the challenge with a password hash."""
        client = self.game_client("W3XP")
        self.assertEqual(client.handshake(), 0)
        client.send(harness.SID_AUTH_ACCOUNTLOGON, bytes(32) + username.encode("latin-1") + b"\0")
        self.assertEqual(struct.unpack("<I", client.expect(harness.SID_AUTH_ACCOUNTLOGON)[:4])[0], 0)
        client.send(harness.SID_AUTH_ACCOUNTLOGONPROOF, struct.pack("<5I", *words))
        return struct.unpack("<I", client.expect(harness.SID_AUTH_ACCOUNTLOGONPROOF)[:4])[0]

    def assert_srp_login(self, username, password):
        client = self.game_client("W3XP")
        self.assertEqual(client.handshake(), 0)
        status, server_proof_ok = client.login_srp(username, password)
        self.assertIn(status, Warcraft3LoginTests.LOGGED_IN)
        self.assertTrue(server_proof_ok)

    def test_new_account_has_no_legacy_password(self):
        client = self.game_client("W3XP")
        self.assertEqual(client.handshake(), 0)
        self.assertEqual(client.create_account_srp("Sylvanas", "Windrunner"), 0)
        client.close()
        self.assertEqual(self.legacy_login("Sylvanas", ""), 2)
        self.assertEqual(self.legacy_login("Sylvanas", "Windrunner"), 2)
        self.assertEqual(self.login_with_stored_hash("Sylvanas", harness.xsha1(b"")), 2)
        self.assert_srp_login("Sylvanas", "Windrunner")

    def test_old_account_with_hash_of_nothing(self):
        password = old_warcraft3_accounts()["oldhero"][0]
        self.assertEqual(self.legacy_login("oldhero", ""), 2)
        self.assertEqual(self.login_with_stored_hash("oldhero", harness.xsha1(b"")), 2)
        self.assert_srp_login("oldhero", password)
        self.assertEqual(self.legacy_login("oldhero", ""), 2)

    def test_old_account_with_hash_of_verifier_bytes(self):
        password, _salt, verifier, _passhash = old_warcraft3_accounts()["oldmage"]
        leftover = verifier[:verifier.index(0)].lower()
        self.assertEqual(self.legacy_login("oldmage", leftover.decode("ascii")), 2)
        self.assertEqual(self.login_with_stored_hash("oldmage", harness.xsha1(leftover)), 2)
        self.assert_srp_login("oldmage", password)

    def test_account_with_a_real_legacy_password_keeps_it(self):
        # an account that has both a verifier and a hash of its password,
        # as created by a client that sent the password itself
        password = old_warcraft3_accounts()["bothgames"][0]
        self.assertEqual(self.legacy_login("bothgames", password), 0)
        self.assert_srp_login("bothgames", password)
        self.assertEqual(self.legacy_login("bothgames", "wrong"), 2)


class ChatTests(ProtocolTestCase):
    def in_channel(self, username, channel):
        client = self.logged_in(username)
        client.enter_chat(username)
        client.join_channel(channel)
        _who, text = client.wait_event(harness.EID_CHANNEL)
        self.assertEqual(text, channel)
        return client

    def test_talk_reaches_others_in_the_channel(self):
        erin = self.in_channel("erin", "Test Channel 1")
        frank = self.in_channel("frank", "Test Channel 1")
        # erin sees frank arrive
        erin.wait_event(harness.EID_JOIN, "frank")

        frank.say("hello from frank")
        who, text = erin.wait_event(harness.EID_TALK, "frank")
        self.assertEqual(text, "hello from frank")

    def test_talk_stays_inside_the_channel(self):
        gina = self.in_channel("gina", "Test Channel 2")
        hank = self.in_channel("hank", "Test Channel 3")
        heidi = self.in_channel("heidi", "Test Channel 2")
        gina.wait_event(harness.EID_JOIN, "heidi")

        heidi.say("only for channel 2")
        gina.wait_event(harness.EID_TALK, "heidi")
        heidi.say("/w hank marker")
        # the whisper is the first thing hank hears from heidi
        hank_event = hank.wait_event(harness.EID_WHISPER, "heidi")
        self.assertEqual(hank_event[1], "marker")

    def test_whisper(self):
        ivan = self.in_channel("ivan", "Test Channel 4")
        judy = self.in_channel("judy", "Test Channel 5")
        ivan.say("/w judy psst")
        who, text = judy.wait_event(harness.EID_WHISPER, "ivan")
        self.assertEqual(text, "psst")
        ivan.wait_event(harness.EID_WHISPERSENT, "judy")

    def test_whisper_to_missing_user_is_an_error(self):
        kim = self.in_channel("kim", "Test Channel 6")
        kim.say("/w not-online hello")
        kim.wait_event(harness.EID_ERROR)

    def test_leaving_is_announced(self):
        leo = self.in_channel("leo", "Test Channel 7")
        mia = self.in_channel("mia", "Test Channel 7")
        leo.wait_event(harness.EID_JOIN, "mia")
        mia.join_channel("Test Channel 8")
        leo.wait_event(harness.EID_LEAVE, "mia")

    def test_find_command_matches_substrings(self):
        self.logged_in("findable-zebra")
        boss = self.logged_in("boss", "bosspass", create=False)
        boss.enter_chat("boss")
        # a case-insensitive match in the middle of the name
        boss.say("/find ABLE-ZEB")
        boss.wait_text("findable-zebra")

    def test_admin_command_is_refused_for_ordinary_users(self):
        nina = self.in_channel("nina", "Test Channel 9")
        nina.say("/find nina")
        nina.wait_text("This command is reserved for admins.")

    def test_gameinfo_for_another_client(self):
        host = self.logged_in("gamehost", product="STAR")
        host.enter_chat("gamehost")
        self.assertEqual(host.create_game("Arena One", host="gamehost"), 0)

        # a client of another game does not see it by name alone ...
        other = self.logged_in("onlooker", product="D2XP")
        other.enter_chat("onlooker")
        other.texts(0.5)
        other.say("/gameinfo Arena One")
        self.assertIn("That game does not exist.", other.texts())
        # ... but can ask for the games of that client
        other.say("/gameinfo Arena One STAR")
        answer = other.texts()
        self.assertTrue(any(text.startswith("Name: Arena One ") for text in answer), answer)
        # a name that only looks like it ends in a client tag still fails
        other.say("/gameinfo Arena STAR")
        self.assertIn("That game does not exist.", other.texts())

        # the host keeps finding its own game without a tag
        host.say("/gameinfo Arena One")
        answer = host.texts()
        self.assertTrue(any(text.startswith("Name: Arena One ") for text in answer), answer)

    def test_connections_lists_users(self):
        # a connection that never logs in
        idle = self.game_client("STAR")
        self.assertEqual(idle.handshake(), 0)
        ursula = self.in_channel("ursula", "Test Channel 11")
        ursula.texts(0.5)

        ursula.say("/con")
        short = ursula.texts()
        self.assertTrue(any("ursula" in text for text in short), short)
        self.assertFalse(any("(none)" in text for text in short), short)

        ursula.say("/con all")
        full = ursula.texts()
        self.assertTrue(any("ursula" in text for text in full), full)
        self.assertTrue(any("(none)" in text for text in full), full)

    def test_unknown_command_is_an_error(self):
        olga = self.in_channel("olga", "Test Channel 10")
        olga.say("/this-is-not-a-command")
        olga.wait_event(harness.EID_ERROR)

    def test_two_products_share_a_channel(self):
        pat = self.logged_in("pat", product="STAR")
        pat.enter_chat("pat")
        pat.join_channel("Mixed Channel")
        pat.wait_event(harness.EID_CHANNEL)
        quinn = self.logged_in("quinn", product="W2BN")
        quinn.enter_chat("quinn")
        quinn.join_channel("Mixed Channel")
        quinn.wait_event(harness.EID_CHANNEL)
        pat.wait_event(harness.EID_JOIN, "quinn")
        quinn.say("different game, same room")
        who, text = pat.wait_event(harness.EID_TALK, "quinn")
        self.assertEqual(text, "different game, same room")


class TelnetTests(ProtocolTestCase):
    def telnet_login(self, username, password):
        telnet = self.text_client("telnet")
        telnet.send("")
        telnet.read_until("Username: ")
        telnet.send(username)
        telnet.read_until("Password: ")
        telnet.send(password)
        return telnet

    def test_bot_account_can_log_in_and_chat(self):
        telnet = self.telnet_login("robot", "botpass")
        telnet.read_until("robot")

        listener = self.logged_in("listener")
        listener.enter_chat("listener")
        telnet.send("/w listener beep")
        who, text = listener.wait_event(harness.EID_WHISPER, "robot")
        self.assertEqual(text, "beep")

    def test_ordinary_account_may_not_use_telnet(self):
        # telnet access has to be granted per account (BNET\auth\botlogin)
        self.logged_in("telnet-user", "telnetpass")
        telnet = self.telnet_login("telnet-user", "telnetpass")
        telnet.read_until("Login failed")

    def test_bad_login_is_refused(self):
        telnet = self.text_client("telnet")
        telnet.send("")
        telnet.read_until("Username: ")
        telnet.send("no-such-user")
        telnet.read_until("Password: ")
        telnet.send("nope")
        telnet.read_until("Login failed")


class IrcTests(ProtocolTestCase):
    def irc_login(self, nick, password):
        irc = self.text_client("irc")
        irc.send("PASS " + password)
        irc.send("NICK " + nick)
        irc.send("USER %s 0 * :protocol test" % nick)
        return irc

    def test_login_join_and_talk_to_a_game_client(self):
        irc = self.irc_login("ircfan", "ircpass")
        irc.read_until(" 001 ircfan ")
        irc.read_until("Authentication successful")

        irc.send("JOIN #Bridge")
        irc.read_until("JOIN #Bridge")
        irc.read_until(" 366 ircfan #Bridge ")

        # a game client in the same channel sees the IRC user and can talk both ways
        gamer = self.logged_in("gamer")
        gamer.enter_chat("gamer")
        gamer.join_channel("Bridge")
        gamer.wait_event(harness.EID_CHANNEL)
        gamer.wait_event(harness.EID_SHOWUSER, "ircfan")

        irc.send("PRIVMSG #Bridge :hello from irc")
        who, text = gamer.wait_event(harness.EID_TALK, "ircfan")
        self.assertEqual(text, "hello from irc")

        gamer.say("hello from the game")
        line = irc.read_until("hello from the game")
        self.assertIn("PRIVMSG #Bridge", line)

        irc.send("PING :still-there")
        irc.read_until("PONG")

    def test_wrong_password_is_not_authenticated(self):
        irc = self.irc_login("ircfan", "not-the-password")
        irc.read_until(" 001 ircfan ")
        text = irc.read_until("NOTICE ircfan :Trying to authenticate with PASS")
        irc.send("PING :done")
        text = irc.read_until("PONG")
        self.assertNotIn("Authentication successful", text)


class RobustnessTests(ProtocolTestCase):
    """Malformed input must be rejected without taking the server down."""

    def test_garbage_on_the_game_port(self):
        for junk in (b"\x01" + b"\xff" * 64, b"\x01\xff\x50\x04\x00", b"\x01\xff\x0e\xff\xff" + b"A" * 200,
                     b"\x7f" * 32, b"\x01\xff\x50\x00\x00"):
            sock = socket.create_connection(("127.0.0.1", SERVER.ports["bnet"]), timeout=5)
            sock.sendall(junk)
            sock.close()
        # still serving
        client = self.game_client()
        self.assertEqual(client.handshake(), 0)

    def test_chat_before_login_is_ignored(self):
        client = self.game_client()
        client.handshake()
        client.say("I have not logged in")
        client.join_channel("Sneaky")
        self.assertEqual(client.create_account("late-login", "secret"), 0)
        self.assertEqual(client.login("late-login", "secret"), 0)

    def test_truncated_strings(self):
        client = self.game_client()
        client.handshake()
        # an account name with no terminator
        client.send(harness.SID_CREATEACCOUNT2, b"\0" * 20 + b"no-terminator")
        client.send(harness.SID_LOGONRESPONSE2, b"\0" * 8)
        other = self.game_client()
        self.assertEqual(other.handshake(), 0)


class RegressionTests(ProtocolTestCase):
    """One test per bug found by sending malformed packets."""

    def test_ladder_request_with_huge_count(self):
        # The count used to drive a loop of up to 2^32 iterations, which
        # froze the whole server for every logged in client that asked.
        client = self.logged_in("ladderfan")
        client.send(harness.SID_GETLADDERDATA,
                    harness.tag("STAR") + struct.pack("<IIII", 1, 0, 0, 0xffffffff))
        reply = client.expect(harness.SID_GETLADDERDATA, timeout=10)
        count = struct.unpack("<I", reply[16:20])[0]
        # the reply holds as many entries as fit in one packet, and says so:
        # every entry of this empty ladder has the same size
        self.assertGreater(count, 0)
        self.assertLess(count, 100)
        self.assertEqual((len(reply) - 20) % count, 0)

        # and the server is still answering other clients
        other = self.game_client()
        self.assertEqual(other.handshake(), 0)

    def test_extrawork_data_without_terminator(self):
        # The data was read as a C string, running past the end of the
        # packet when it had no terminator. Visible under AddressSanitizer.
        client = self.logged_in("extraworker")
        client.send(harness.SID_EXTRAWORK, struct.pack("<hh", 1, 4) + b"ABCD")
        client.send(harness.SID_EXTRAWORK, struct.pack("<hh", 1, -1) + b"A" * 3000)
        client.send(harness.SID_EXTRAWORK, struct.pack("<hh", 1, 0x7fff))
        self.assertEqual(client.enter_chat("extraworker"), "extraworker")


class RandomPacketTests(ProtocolTestCase):
    """Throw seeded random packets at the server at every stage of a session.

    The server may drop the connection, but it must keep running and stay
    responsive. This is most useful against a sanitizer build, where any
    out-of-bounds access it provokes is reported when the server stops.
    Set PVPGN_FUZZ_ROUNDS to run more (or fewer) connections per seed.
    """

    PRODUCTS = ("STAR", "SEXP", "W2BN", "D2DV", "D2XP", "WAR3", "W3XP", "DRTL", "JSTR")
    SIZES = (0, 1, 2, 3, 4, 7, 8, 16, 20, 24, 33, 64, 200, 1000, 3000)

    def payload(self, rng):
        kind = rng.randrange(6)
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
        return bytes(rng.getrandbits(8) for _ in range(size // 2)) + b"name\0%s%n%x\0"

    def run_seed(self, seed, rounds):
        rng = random.Random(seed)
        last = None
        for round_number in range(rounds):
            stage = rng.randrange(4)
            try:
                client = harness.BnetClient(SERVER.ports["bnet"], rng.choice(self.PRODUCTS), timeout=10)
            except OSError as error:
                self.fail("server stopped accepting connections (seed %d, round %d, last packet %r): %s"
                          % (seed, round_number, last, error))
            try:
                if stage >= 1:
                    client.handshake()
                if stage >= 2:
                    client.login("fuzzer", "fuzzpass")
                if stage >= 3:
                    client.enter_chat("fuzzer")
                    client.join_channel("Fuzz")
                for _ in range(rng.randrange(1, 12)):
                    packet_id = rng.randrange(256)
                    payload = self.payload(rng)
                    last = (stage, packet_id, len(payload), payload[:24])
                    if rng.randrange(10) == 0:
                        # a header whose length disagrees with the payload
                        length = rng.choice((0, 3, 4, 5, 0xffff, max(0, len(payload) + 4 + rng.randrange(-4, 5))))
                        client.sock.sendall(struct.pack("<BBH", 0xff, packet_id, length) + payload)
                    else:
                        client.send(packet_id, payload)
                client.sock.settimeout(0.05)
                try:
                    client.sock.recv(65536)
                except OSError:
                    pass
            except (AssertionError, OSError):
                # being disconnected for sending rubbish is fine
                pass
            finally:
                client.close()
            self.assertTrue(SERVER.is_running(),
                            "bnetd died (seed %d, round %d, last packet %r)\n%s"
                            % (seed, round_number, last, SERVER.log_tail()))

        # still able to serve a well behaved client
        client = self.game_client()
        self.assertEqual(client.handshake(), 0)

    def test_random_packets(self):
        rounds = int(os.environ.get("PVPGN_FUZZ_ROUNDS", "60"))
        for seed in (1, 2, 3):
            self.run_seed(seed, rounds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install-root", required=True, help="directory the server was installed into")
    options, remaining = parser.parse_known_args()
    INSTALL_ROOT = options.install_root
    unittest.main(argv=[sys.argv[0]] + remaining, verbosity=2)
