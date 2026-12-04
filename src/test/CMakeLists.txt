# Unit tests for the "common" library. Run them with "ctest" from the build
# directory (add "-C <config>" with multi-config generators such as Visual Studio).

function(pvpgn_add_test name)
	add_executable(${name} ${ARGN} testutil.h)
	target_link_libraries(${name} PRIVATE common)
	add_test(NAME ${name} COMMAND ${name})
endfunction()

pvpgn_add_test(bigint bigint.cpp)
pvpgn_add_test(bnetsrp3_test bnetsrp3_test.cpp)
pvpgn_add_test(bn_type_test bn_type_test.cpp)
pvpgn_add_test(bnethash_test bnethash_test.cpp)
pvpgn_add_test(d2char_checksum_test d2char_checksum_test.cpp)
pvpgn_add_test(tag_test tag_test.cpp)
pvpgn_add_test(util_test util_test.cpp)
pvpgn_add_test(xstring_test xstring_test.cpp)
