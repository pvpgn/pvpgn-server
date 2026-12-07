# Tests

## Unit tests

One small program per module of the `common` library, registered with CTest.
`testutil.h` provides the `CHECK` macros they use.

    cmake -S . -B build
    cmake --build build
    ctest --test-dir build --output-on-failure

With Visual Studio add `-C RelWithDebInfo` (or the configuration you built)
to the `ctest` command.

To run them under the sanitizers, configure with:

    -DCMAKE_BUILD_TYPE=Debug
    "-DCMAKE_CXX_FLAGS=-fsanitize=address,undefined,float-cast-overflow -fno-sanitize-recover=all"

## Protocol tests

The protocol tests start the real servers and talk to them over the network.
They need Python 3 and an installed server tree:

    cmake --install build --prefix /some/dir
    python3 src/test/protocol/run_all.py --install-root /some/dir

`run_all.py` runs these files, each of which can also be run on its own:

- `test_protocol.py`: `bnetd` as a game client (Starcraft style and
  Warcraft III logins, chat), over the telnet gateway and over IRC.
- `test_realm.py`: a Diablo II closed realm, with `bnetd`, `d2cs` and `d2dbs`
  running together. The game server `d2gs` cannot run without the Diablo II
  game files, so a simulated game server takes its place and speaks its side
  of the protocols. What happens inside a game is therefore not tested.
- `test_wol.py`: Westwood Online logins, lobbies, game channels, the ladder
  and game result ports.

The install tree is only read: the servers run from a temporary copy,
listen on loopback ports chosen at start-up and are not announced to any
tracker. A single test can be selected by name, for example
`python3 src/test/protocol/test_protocol.py --install-root /some/dir ChatTests.test_whisper`.

Every file also sends seeded random packets and checks that the servers
survive; `PVPGN_FUZZ_ROUNDS` sets how many rounds. This is most useful
against a sanitizer build.

With `PVPGN_TEST_STORAGE=sqlite3` the test server keeps its accounts in an
SQLite database instead of files. This needs servers built with
`-DWITH_SQLITE3=true` and exercises the SQL storage layer that the MySQL,
PostgreSQL and ODBC backends share.

`pvpgn_harness.py`, `realm_harness.py` and `wol_harness.py` hold the server
launcher and the clients.
`protocol/lsan.supp` lists the known start-up leaks for LeakSanitizer runs.
