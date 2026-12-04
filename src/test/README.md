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

`protocol/test_protocol.py` starts a real `bnetd` and talks to it as a game
client, over the telnet gateway and over IRC. It needs Python 3 and an
installed server tree:

    cmake --install build --prefix /some/dir
    python3 src/test/protocol/test_protocol.py --install-root /some/dir

The install tree is only read: the server runs from a temporary copy,
listens on loopback ports chosen at start-up and is not announced to any
tracker. A single test can be selected by name, for example
`ChatTests.test_whisper`.

`protocol/pvpgn_harness.py` holds the server launcher and the clients.
`protocol/lsan.supp` lists the known start-up leaks for LeakSanitizer runs.
