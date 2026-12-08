#!/usr/bin/env python3
"""Protocol tests for the Westwood Online (WOL) support in bnetd.

Usage:
    python3 test_wol.py --install-root <directory bnetd was installed into>

Like test_protocol.py, the server runs from a temporary copy and listens on
loopback ports picked at start-up. One server is shared by the functional
tests (setUpModule / tearDownModule); the teardown insists it shut down
cleanly, so no functional test may crash or leak it.

The tests under "RegressionTests" each start their own throw-away server and
repeat an input that used to crash it or trip a sanitizer. They are isolated
so that a crash cannot take the shared server (and every other test) down
with it.
"""

import argparse
import os
import random
import socket
import struct
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pvpgn_harness as harness  # noqa: E402
import wol_harness as wol  # noqa: E402

INSTALL_ROOT = None
SERVER = None

# accounts seeded on the shared server (passwords <= 8 chars: WOL requires it)
ACCOUNTS = [
    ("alice", "alicepw"),
    ("bob", "bobpw"),
    ("carol", "carolpw"),
]


def setUpModule():
    global SERVER
    SERVER = wol.start_server(INSTALL_ROOT, accounts=ACCOUNTS)


def tearDownModule():
    code = SERVER.stop()
    log = SERVER.log_text()
    SERVER.cleanup()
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


class WolTestCase(unittest.TestCase):
    """Base case: hands out clients on the shared server and cleans them up."""

    def setUp(self):
        self.assertTrue(SERVER.is_running(), "bnetd is not running\n" + SERVER.log_tail())
        self._clients = []

    def tearDown(self):
        for client in self._clients:
            try:
                client.send("QUIT")
            except OSError:
                pass
            client.close()
        self.assertTrue(SERVER.is_running(), "bnetd died during the test\n" + SERVER.log_tail())

    def client(self, service="wolv2"):
        client = wol.WolClient(SERVER.ports[service])
        self._clients.append(client)
        return client

    def logged_in(self, nick, password, sku=wol.SKU_TIBERIAN_SUN, service="wolv2"):
        client = self.client(service)
        client.login(nick, password, sku)
        return client


# --------------------------------------------------------------------------
# The server list handshake (WSERV / "servserv")
# --------------------------------------------------------------------------
class WservTests(WolTestCase):
    def test_verchk_lobcount_whereto_quit(self):
        c = self.client("wolv2")
        c.send("VERCHK 4608 65536")
        # no update configured for the test server
        c.expect(wol.RPL_UPDATE_NONEX)

        c.send("LOBCOUNT 4608")
        self.assertEqual(c.expect(wol.RPL_LOBCOUNT).params[-1], "1")

        c.send("WHERETO 4608 65536")
        # the chat/game server, the game-results server and the ladder server
        chat = c.expect(wol.RPL_WOLSERV)
        self.assertIn("127.0.0.1", chat.raw)
        c.expect(wol.RPL_GAMERESSERV)
        c.expect(wol.RPL_LADDERSERV)

        c.send("QUIT")
        self.assertEqual(c.expect(wol.RPL_QUIT).command, "607")
        self.assertTrue(c.is_closed())

    def test_verchk_needs_parameters(self):
        c = self.client("wolv2")
        c.send("VERCHK")
        self.assertEqual(c.expect(wol.ERR_NEEDMOREPARAMS).command, "461")


# --------------------------------------------------------------------------
# WOLv2 login (CVERS / PASS / NICK / APGAR / SERIAL / USER)
# --------------------------------------------------------------------------
class LoginTests(WolTestCase):
    def test_good_password_logs_in(self):
        c = self.logged_in("alice", "alicepw")
        self.assertEqual(c.seen[-1].command, "376")  # end of MOTD

    def test_wrong_password_is_refused(self):
        c = self.client("wolv2")
        c.send_login("bob", "wrongpw")
        reply = c.expect(wol.RPL_BAD_LOGIN)  # 378
        self.assertIn("invalid password", reply.raw.lower())

    def test_unknown_account_is_auto_created_and_bound_to_its_password(self):
        # First login to a name nobody has: the server creates it and stores
        # the apgar sent, so the login succeeds.
        c = self.client("wolv2")
        c.send_login("ghost", "ghostpw")
        c.expect(wol.RPL_ENDOFMOTD)
        c.send("QUIT")
        c.close()
        # A later login with a different password must now be rejected.
        d = self.client("wolv2")
        d.send_login("ghost", "other")
        self.assertEqual(d.expect(wol.RPL_BAD_LOGIN).command, "378")

    def test_wolv1_login(self):
        # Westwood Chat (SKU 1000) speaks the older dialect on the v1 port.
        c = self.logged_in("carol", "carolpw", sku=wol.SKU_WCHAT, service="wolv1")
        self.assertEqual(c.seen[-1].command, "376")


# --------------------------------------------------------------------------
# Listing and joining lobby channels, and chatting
# --------------------------------------------------------------------------
class ChannelTests(WolTestCase):
    def test_list_shows_lobby_channels(self):
        c = self.logged_in("alice", "alicepw")
        c.send("LIST 0 18")
        lines = c.collect(wol.RPL_LISTEND)
        channels = [m.params[1] for m in lines if m.numeric == wol.RPL_CHANNEL]
        self.assertIn("#Lob_18_0", channels)

    def test_join_lobby_and_names(self):
        c = self.logged_in("alice", "alicepw")
        c.send("JOIN #Lob_18_0 zotclot9")
        c.expect("JOIN", where=lambda m: m.nick == "alice")
        names = c.expect(wol.RPL_NAMREPLY)
        self.assertIn("alice", names.raw)
        c.expect(wol.RPL_ENDOFNAMES)

    def test_two_clients_talk_and_page(self):
        a = self.logged_in("alice", "alicepw")
        b = self.logged_in("bob", "bobpw")
        for who in (a, b):
            who.send("SETOPT 17,33")  # allow find and page
            who.send("JOIN #Lob_18_0 x")
            who.expect(wol.RPL_ENDOFNAMES)
        a.sync()

        # channel talk
        b.send("PRIVMSG #Lob_18_0 :hello lobby")
        talk = a.expect("PRIVMSG", where=lambda m: m.nick == "bob")
        self.assertEqual(talk.text, "hello lobby")

        # a private whisper to a user in the same channel
        b.send("PRIVMSG alice :psst")
        whisper = a.expect("PRIVMSG", where=lambda m: m.nick == "bob" and m.text == "psst")
        self.assertEqual(whisper.params[0], "alice")

        # PAGE
        b.send("PAGE alice :ping you")
        page = a.expect("PAGE", where=lambda m: m.nick == "bob")
        self.assertEqual(page.text, "ping you")

    def test_privmsg_without_text_is_rejected(self):
        c = self.logged_in("alice", "alicepw")
        c.send("PRIVMSG")
        self.assertEqual(c.expect(wol.ERR_NEEDMOREPARAMS).command, "461")


# --------------------------------------------------------------------------
# Creating and joining game channels
# --------------------------------------------------------------------------
class GameTests(WolTestCase):
    def test_create_join_topic_gameopt_and_start(self):
        a = self.logged_in("alice", "alicepw")
        b = self.logged_in("bob", "bobpw")

        # alice creates a game (WOLv2 create: >= 8 params)
        a.send("JOINGAME #g 2 4 18 3 1 0 2097152")
        ack = a.expect("JOINGAME", where=lambda m: m.nick == "alice")
        self.assertEqual(ack.text, "#g")
        a.expect(wol.RPL_ENDOFNAMES)

        # set and read back the topic (the game options string)
        a.send("TOPIC #g :g4N,1,2,MAP")
        a.sync()

        # bob joins the existing game (join form: 2 params)
        b.send("JOINGAME #g 2")
        join = b.expect("JOINGAME", where=lambda m: m.nick == "bob")
        self.assertEqual(join.text, "#g")
        topic = b.expect(wol.RPL_TOPIC)
        self.assertIn("g4N,1,2,MAP", topic.raw)  # topic propagated to the joiner
        names = b.expect(wol.RPL_NAMREPLY)
        self.assertIn("alice", names.raw)
        self.assertIn("bob", names.raw)

        # GAMEOPT to the channel reaches the other player
        a.send("GAMEOPT #g :OPT1 OPT2")
        opt = b.expect("GAMEOPT", where=lambda m: m.nick == "alice")
        self.assertEqual(opt.text, "OPT1 OPT2")

        # GAMEOPT whispered to one player
        b.send("GAMEOPT alice :R1,2")
        wopt = a.expect("GAMEOPT", where=lambda m: m.nick == "bob")
        self.assertEqual(wopt.text, "R1,2")

        # start the game: every listed player gets a STARTG
        a.send("STARTG #g alice,bob")
        sa = a.expect("STARTG")
        self.assertIn("127.0.0.1", sa.raw)
        sb = b.expect("STARTG")
        self.assertIn("127.0.0.1", sb.raw)

        a.send("PART #g")
        b.send("PART #g")

    def test_join_missing_game_reports_closed(self):
        c = self.logged_in("alice", "alicepw")
        c.send("JOINGAME #nope 2")
        self.assertEqual(c.expect(wol.ERR_GAMEHASCLOSED).command, "478")

    def test_join_game_with_wrong_password_is_rejected(self):
        a = self.logged_in("alice", "alicepw")
        b = self.logged_in("bob", "bobpw")
        a.send("JOINGAME #locked 2 4 18 3 1 0 2097152 secret")
        a.expect(wol.RPL_ENDOFNAMES)
        b.send("JOINGAME #locked 2 badpass")
        self.assertEqual(b.expect(wol.ERR_BADCHANNELKEY).command, "475")
        a.send("PART #locked")

    def test_joingame_needs_parameters(self):
        c = self.logged_in("alice", "alicepw")
        c.send("JOINGAME")
        self.assertEqual(c.expect(wol.ERR_NEEDMOREPARAMS).command, "461")


# --------------------------------------------------------------------------
# User info commands
# --------------------------------------------------------------------------
class UserInfoTests(WolTestCase):
    def test_finduser_and_finduserex(self):
        a = self.logged_in("alice", "alicepw")
        b = self.logged_in("bob", "bobpw")
        b.send("SETOPT 17,33")
        b.send("JOIN #Lob_18_0 x")
        b.expect(wol.RPL_ENDOFNAMES)
        b.sync()

        # numeric replies are ":server NNN nick <code> :<channel>"; params[0]
        # is the recipient nick the server inserts, params[-1] the status code
        a.send("FINDUSER bob")
        found = a.expect(wol.RPL_FIND_USER)  # 388
        self.assertTrue(found.raw.strip().endswith("#Lob_18_0"))
        self.assertEqual(found.params[-1], "0")  # 0 == found

        a.send("FINDUSEREX bob")
        self.assertEqual(a.expect(wol.RPL_FIND_USER_EX).params[-1], "0")

        a.send("FINDUSER nobody")
        self.assertEqual(a.expect(wol.RPL_FIND_USER).params[-1], "1")  # 1 == not found
        b.send("PART #Lob_18_0")

    def test_buddy_list(self):
        a = self.logged_in("alice", "alicepw")
        a.send("ADDBUDDY bob")
        self.assertEqual(a.expect(wol.RPL_ADD_BUDDY).params[-1], "bob")
        a.send("GETBUDDY")
        self.assertIn("bob", a.expect(wol.RPL_GET_BUDDY).raw)
        a.send("ADDBUDDY nobody")
        self.assertEqual(a.expect(wol.ERR_NOSUCHNICK).command, "401")
        a.send("DELBUDDY bob")
        self.assertEqual(a.expect(wol.RPL_DEL_BUDDY).params[-1], "bob")

    def test_squadinfo_without_clan(self):
        a = self.logged_in("alice", "alicepw")
        a.send("SQUADINFO 0")
        self.assertEqual(a.expect(wol.ERR_IDNOEXIST).command, "439")

    def test_codepage_and_locale(self):
        a = self.logged_in("alice", "alicepw")
        a.send("SETCODEPAGE 1252")
        self.assertEqual(a.expect(wol.RPL_SET_CODEPAGE).params[-1], "1252")
        a.send("GETCODEPAGE alice")
        self.assertIn("alice`1252", a.expect(wol.RPL_GET_CODEPAGE).raw)

        a.send("SETLOCALE 5")
        self.assertEqual(a.expect(wol.RPL_SET_LOCALE).params[-1], "5")
        a.send("GETLOCALE alice")
        self.assertIn("alice`5", a.expect(wol.RPL_GET_LOCALE).raw)

    def test_getinsider_userip_chanchk_advertr(self):
        a = self.logged_in("alice", "alicepw")
        a.send("JOIN #Lob_18_0 x")
        a.expect(wol.RPL_ENDOFNAMES)

        a.send("GETINSIDER bob")
        self.assertIn("bob`0", a.expect(wol.RPL_GET_INSIDER).raw)

        a.send("USERIP alice")
        self.assertIn("127.0.0.1", a.expect("USERIP").raw)

        a.send("CHANCHK #Lob_18_0")
        self.assertIn("#Lob_18_0", a.expect("CHANCHK").raw)

        a.send("ADVERTR #Lob_18_0")
        self.assertIn("#Lob_18_0", a.expect("ADVERTR").raw)
        a.send("PART #Lob_18_0")


# --------------------------------------------------------------------------
# The ladder service (one request per connection)
# --------------------------------------------------------------------------
class LadderTests(WolTestCase):
    def test_listsearch_reports_unranked_players(self):
        c = self.client("wolv2")
        c.send("LISTSEARCH 4608 -1 0 0 0 :alice:bob:")
        data = c.read_all()
        # unranked players come back as NOTFOUND; the connection is then closed
        self.assertIn("NOTFOUND", data)

    def test_rungsearch_for_a_name(self):
        c = self.client("wolv2")
        c.send("RUNGSEARCH alice 25 0 4608 0 0")
        # an unranked name yields an empty record; the server stays up
        c.read_all()
        self.assertTrue(SERVER.is_running())


# --------------------------------------------------------------------------
# Account registration (apireg)
# --------------------------------------------------------------------------
class ApiregTests(WolTestCase):
    def _apireg(self, lines):
        sock = socket.create_connection(("127.0.0.1", SERVER.ports["apireg"]), timeout=5)
        sock.sendall(("\n".join(lines) + "\n").encode("latin-1"))
        sock.settimeout(2)
        try:
            sock.recv(4096)
        except OSError:
            pass
        sock.close()

    def test_register_then_login(self):
        self._apireg(["SKU=4608", "NEWNICK=dave", "NEWPASS=davepw", "REQUEST=GETNICK", "END"])
        time.sleep(0.3)
        c = self.client("wolv2")
        c.send_login("dave", "davepw")
        c.expect(wol.RPL_ENDOFMOTD)  # the registered account can log in


# --------------------------------------------------------------------------
# Robustness: malformed input must not take the shared server down
# --------------------------------------------------------------------------
class RobustnessTests(WolTestCase):
    def test_logged_in_commands_before_login_are_rejected(self):
        c = self.client("wolv2")
        c.send("CVERS 11015 4608")
        for line in ("LIST", "JOIN #x", "PRIVMSG #x :hi", "JOINGAME #g 1", "TOPIC #x", "FOOBAR"):
            c.send(line)
        c.send("QUIT")
        # every one of them is answered "before login" and the server survives
        self.assertEqual(c.expect(wol.ERR_UNKNOWNCOMMAND).command, "421")
        c.close()
        self.assertEqual(self.logged_in("alice", "alicepw").seen[-1].command, "376")

    def test_binary_garbage_then_fresh_login(self):
        sock = socket.create_connection(("127.0.0.1", SERVER.ports["wolv2"]), timeout=5)
        sock.sendall(b"\x00\xff\x01\x02 garbage \r\n\xfe\xfd\x00\x01")
        sock.close()
        self.assertEqual(self.logged_in("alice", "alicepw").seen[-1].command, "376")

    def test_overlong_line_does_not_crash(self):
        c = self.client("wolv2")
        c.login("alice", "alicepw")
        try:
            c.send("PRIVMSG #Lob_18_0 :" + "A" * 5000)
        except OSError:
            pass  # the server may drop us for flooding; that is fine
        c.close()
        self.assertEqual(self.logged_in("bob", "bobpw").seen[-1].command, "376")

    def test_missing_parameters_everywhere(self):
        c = self.logged_in("alice", "alicepw")
        for line in ("FINDUSER", "FINDUSEREX", "PAGE", "ADDBUDDY", "DELBUDDY",
                     "SQUADINFO", "SETCODEPAGE", "GETCODEPAGE", "SETLOCALE",
                     "GETLOCALE", "GETINSIDER", "USERIP", "CHANCHK", "ADVERTR",
                     "GAMEOPT", "SETOPT"):
            c.send(line)
        c.send("GETINSIDER done")  # a known-good reply to sync on
        c.expect(wol.RPL_GET_INSIDER, where=lambda m: "done`0" in m.raw)
        self.assertTrue(SERVER.is_running())


# --------------------------------------------------------------------------
# Defects found by reading the source. Each runs against its own server so a
# crash does not cascade; each is left failing on purpose (see module docstring).
# --------------------------------------------------------------------------
class RegressionTests(unittest.TestCase):
    def _run(self, trigger, accounts=(("alice", "alicepw"),), extra_config=None, settle=0.6):
        """Start a private server, run `trigger(server)`, then stop it.

        Returns (was_alive_after_trigger, sanitizer_reports, log).
        """
        server = wol.start_server(INSTALL_ROOT, accounts=accounts, extra_config=extra_config)
        try:
            try:
                trigger(server)
            except (OSError, AssertionError):
                pass
            time.sleep(settle)
            alive = server.is_running()
        finally:
            server.stop()
            log = server.log_text()
            server.cleanup()
        return alive, wol.sanitizer_reports(log), log

    def _assert_clean(self, alive, reports, what):
        self.assertTrue(alive, "server crashed on %s\n%s" % (what, "\n\n".join(reports)[:4000]))
        self.assertEqual(reports, [], "sanitizer fired on %s\n%s" % (what, "\n\n".join(reports)[:4000]))

    def test_user_autocreate_without_apgar(self):
        # handle_wol.cpp:343 _handle_user_command auto-creates an account with
        # xstrdup(conn_wol_get_apgar(conn)); when no APGAR was sent the apgar
        # is NULL and xstrdup(NULL) is undefined (and strtolower then follows).
        def trigger(server):
            c = wol.WolClient(server.ports["wolv2"])
            c.send("CVERS 11015 4608")
            c.send("NICK brandnew")
            c.send("USER a b c :d")
        alive, reports, _ = self._run(trigger)
        self._assert_clean(alive, reports, "USER auto-create without APGAR")

    def test_matchbot_privmsg_overflow(self):
        # anongame_wol.cpp:556: tokenize copies text into xmalloc(strlen+2),
        # then strcat(temp, ",") writes one past the buffer.
        def trigger(server):
            c = wol.WolClient(server.ports["wolv2"])
            c.login("alice", "alicepw")
            c.send("PRIVMSG matchbot :Match COU=1, COL=2, LOC=3, RAT=0")
            # the request a Red Alert 2 client sent in the crash report
            c.send("PRIVMSG matchbot :Match COU=-2, COL=-2, MBR=1, LOC=21, RAT=1, RES=800, "
                   "ADR=-507200742, NAT=1, PRT=1264")
            other = wol.WolClient(server.ports["wolv2"])
            other.login("bob", "bobpw")
            other.send("PRIVMSG matchbot :Match COU=-2, COL=-2, MBR=1, LOC=21, RAT=1, RES=800, "
                       "ADR=-507200742, NAT=1, PRT=1265")
            time.sleep(1.0)
        alive, reports, _ = self._run(trigger)
        self._assert_clean(alive, reports, "PRIVMSG matchbot")

    def test_startg_many_targets_overflow(self):
        # handle_wol.cpp:1317: STARTG builds the reply with strcat into a fixed
        # MAX_IRC_MESSAGE_LEN buffer with no bound; a long target list overflows.
        def trigger(server):
            c = wol.WolClient(server.ports["wolv2"])
            c.login("alice", "alicepw")
            c.send("JOINGAME #g 1 4 18 3 1 0 2097152")
            c.expect(wol.RPL_ENDOFNAMES)
            # many short targets: the input line fits in 512 bytes but the
            # reply ("nick addr " per target) is far larger
            c.send("STARTG #g " + ",".join(["a"] * 200))
        alive, reports, _ = self._run(trigger)
        self._assert_clean(alive, reports, "STARTG with many targets")

    def test_listsearch_many_names_overflow(self):
        # handle_wol.cpp:1717: LISTSEARCH strcat's each result into a fixed
        # data[MAX_IRC_MESSAGE_LEN] buffer; a long name list overflows it.
        def trigger(server):
            c = wol.WolClient(server.ports["wolv2"])
            # many short names: each missing name appends "NOTFOUND\r", so the
            # reply overruns the fixed data buffer though the input line is short
            c.send("LISTSEARCH 4608 -1 0 0 0 :" + ":".join(["a"] * 200) + ":")
        alive, reports, _ = self._run(trigger)
        self._assert_clean(alive, reports, "LISTSEARCH with many names")

    def test_rungsearch_rank_zero(self):
        # handle_wol.cpp:1787 -> ladder.cpp:1252: a standard RUNGSEARCH starting
        # at 0 calls getReferencedObject(0), which indexes ladder[0-1] (rank is
        # 1-based) and dereferences out of bounds.
        def trigger(server):
            c = wol.WolClient(server.ports["wolv2"])
            c.send("RUNGSEARCH 0 25 0 4608 0 0")  # SKU 4608 = Tiberian Sun (ranked)
        alive, reports, _ = self._run(trigger)
        self._assert_clean(alive, reports, "RUNGSEARCH starting at rank 0")

    def test_topic_without_text_fatal(self):
        # handle_wol.cpp _handle_topic_command: for a WOL client on a channel it
        # calls channel_set_topic(channel, text) with text==NULL, and building a
        # std::string from NULL throws, which is fatal for the server.
        def trigger(server):
            c = wol.WolClient(server.ports["wolv2"])
            c.login("alice", "alicepw")
            c.send("JOIN #Lob_18_0 x")
            c.expect(wol.RPL_ENDOFNAMES)
            c.send("TOPIC #Lob_18_0")
        alive, reports, log = self._run(trigger)
        self.assertNotIn("basic_string: construction from null", log,
                         "TOPIC with no text killed the server")
        self._assert_clean(alive, reports, "TOPIC with no text")

    def test_gameres_result_leak(self):
        # handle_wol_gameres.cpp:707 allocates a gameres_result that is never
        # freed on the early "return -1" paths (no game / account / results),
        # so every game-result packet that does not fully resolve leaks it.
        def trigger(server):
            sock = socket.create_connection(("127.0.0.1", server.ports["wgameres"]), timeout=5)
            body = b"IDNO" + struct.pack(">HH", wol.GAMERES_INT, 4) + struct.pack(">I", 999)
            sock.sendall(struct.pack(">HH", len(body) + 4, 0) + body)
            sock.close()
        alive, reports, _ = self._run(trigger)
        self._assert_clean(alive, reports, "game-result packet for an unknown game")

    def test_gameres_random_garbage_keeps_server_alive(self):
        # Robustness of the binary game-results port. The server must survive;
        # the leak above is a separate, dedicated test.
        def trigger(server):
            rng = random.Random(1234)
            for _ in range(20):
                sock = socket.create_connection(("127.0.0.1", server.ports["wgameres"]), timeout=5)
                size = rng.choice((0, 1, 2, 4, 8, 20, 64, 300, 3000))
                kind = rng.randrange(3)
                if kind == 0:
                    payload = bytes(rng.getrandbits(8) for _ in range(size))
                elif kind == 1:
                    payload = struct.pack(">HH", rng.randrange(65536), rng.randrange(65536)) \
                        + bytes(rng.getrandbits(8) for _ in range(size))
                else:
                    payload = b"\xff" * size
                try:
                    sock.sendall(payload)
                finally:
                    sock.close()
        alive, reports, _ = self._run(trigger, settle=1.0)
        # The crash/overflow part: the server must still be alive. (It may still
        # leak result structs at shutdown; that is covered by the leak test.)
        self.assertTrue(alive, "server died on random game-result packets\n"
                        + "\n\n".join(reports)[:4000])
        crashes = [r for r in reports if "LeakSanitizer" not in r]
        self.assertEqual(crashes, [], "sanitizer crash on random game-result packets\n"
                         + "\n\n".join(crashes)[:4000])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install-root", required=True, help="directory the server was installed into")
    options, remaining = parser.parse_known_args()
    INSTALL_ROOT = options.install_root
    unittest.main(argv=[sys.argv[0]] + remaining, verbosity=2)
