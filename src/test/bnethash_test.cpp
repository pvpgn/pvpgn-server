/*
 * This program is free software; you can redistribute it and/or
 * modify it under the terms of the GNU General Public License
 * as published by the Free Software Foundation; either version 2
 * of the License, or (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 59 Temple Place - Suite 330, Boston, MA  02111-1307, USA.
 */
#include "common/setup_before.h"

#include "common/bnethash.h"

#include <cstring>

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

static const char * sha1_of(const char * text)
{
	t_hash hash;
	sha1_hash(&hash, std::strlen(text), text);
	return hash_get_str(hash);
}

static const char * bnet_hash_of(const char * text)
{
	t_hash hash;
	bnet_hash(&hash, std::strlen(text), text);
	return hash_get_str(hash);
}

/* sha1_hash() against the published SHA-1 test vectors (FIPS 180). */
static void test_sha1_standard_vectors()
{
	CHECK_STR_EQ(sha1_of("abc"), "a9993e364706816aba3e25717850c26c9cd0d89d");
	/* 56 bytes: the length no longer fits in the first block */
	CHECK_STR_EQ(sha1_of("abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"),
		"84983e441c3bd26ebaae4aa1f95129e5e54670f1");
	CHECK_STR_EQ(sha1_of("The quick brown fox jumps over the lazy dog"),
		"2fd4e1c67a2d28fced849ee1bb76e7391b93eb12");
	CHECK_STR_EQ(sha1_of(""), "da39a3ee5e6b4b0d3255bfef95601890afd80709");
}

/* Lengths around the 64 byte block size, where the padding moves between
 * blocks. Expected values are standard SHA-1 of that many 'a' characters. */
static void test_sha1_block_boundaries()
{
	static const struct { unsigned int len; const char * hash; } cases[] = {
		{ 55, "c1c8bbdc22796e28c0e15163d20899b65621d65a" },
		{ 56, "c2db330f6083854c99d4b5bfb6e8f29f201be699" },
		{ 63, "03f09f5b158a7a8cdad920bddc29b81c18a551f5" },
		{ 64, "0098ba824b5c16427bd7a1122a5a442a25ec644d" },
		{ 65, "11655326c708d70319be2610e8a57d9a5b959d3b" },
		{ 119, "ee971065aaa017e0632a8ca6c77bb3bf8b1dfc56" },
		{ 120, "f34c1488385346a55709ba056ddd08280dd4c6d6" },
		{ 128, "ad5b3fdbcb526778c2839d2f151ea753995e26a0" },
	};
	char text[129];

	for (unsigned int i = 0; i < sizeof(cases) / sizeof(cases[0]); i++)
	{
		std::memset(text, 'a', cases[i].len);
		text[cases[i].len] = '\0';
		CHECK_STR_EQ(sha1_of(text), cases[i].hash);
	}
}

/* bnet_hash() is Battle.net's own SHA-1 variant ("broken SHA-1"), used for
 * account password hashes. These values were cross-checked against an
 * independent implementation of that algorithm; they must never change or
 * existing stored password hashes stop matching. */
static void test_bnet_hash_vectors()
{
	CHECK_STR_EQ(bnet_hash_of("a"), "fe4424936dc20078a033955159f823036e513f13");
	CHECK_STR_EQ(bnet_hash_of("password"), "1d0dc8ecc058e776258cdab9ff6a10ff1629248e");
	CHECK_STR_EQ(bnet_hash_of("The quick brown fox jumps over the lazy dog"), "706edba0a733606137dafdb53fd4e2ce8802a12d");
	/* longer than one 64 byte block */
	CHECK_STR_EQ(bnet_hash_of("0123456789012345678901234567890123456789012345678901234567890123456789"),
		"42fe0d6768e658670152e8bd1c0973157bc0f2a5");
}

static void test_string_conversion()
{
	t_hash hash;
	t_hash other;

	CHECK_EQ(hash_set_str(&hash, "0123456789abcdef0123456789abcdef01234567"), 0);
	CHECK_EQ(hash[0], 0x01234567);
	CHECK_EQ(hash[1], 0x89abcdef);
	CHECK_EQ(hash[4], 0x01234567);
	CHECK_STR_EQ(hash_get_str(hash), "0123456789abcdef0123456789abcdef01234567");
	CHECK_STR_EQ(little_endian_hash_get_str(hash), "67452301efcdab8967452301efcdab8967452301");

	/* must be exactly 40 hex characters */
	CHECK(hash_set_str(&other, "0123") < 0);
	CHECK(hash_set_str(&other, NULL) < 0);
	CHECK(hash_set_str(NULL, "0123456789abcdef0123456789abcdef01234567") < 0);

	CHECK_EQ(hash_set_str(&other, "0123456789abcdef0123456789abcdef01234567"), 0);
	CHECK_EQ(hash_eq(hash, other), 1);
	other[2] ^= 1;
	CHECK_EQ(hash_eq(hash, other), 0);
}

static void test_little_endian_sha1()
{
	t_hash be;
	t_hash le;
	sha1_hash(&be, 3, "abc");
	little_endian_sha1_hash(&le, 3, "abc");
	CHECK_EQ(be[0], 0xa9993e36);
	CHECK_EQ(le[0], 0x363e99a9);
	CHECK_STR_EQ(little_endian_hash_get_str(le), "a9993e364706816aba3e25717850c26c9cd0d89d");
}

static void test_null_arguments()
{
	t_hash hash;
	CHECK(bnet_hash(NULL, 3, "abc") < 0);
	CHECK(bnet_hash(&hash, 3, NULL) < 0);
	CHECK(sha1_hash(NULL, 3, "abc") < 0);
	CHECK(sha1_hash(&hash, 3, NULL) < 0);
}

int main()
{
	test_sha1_standard_vectors();
	test_sha1_block_boundaries();
	test_bnet_hash_vectors();
	test_string_conversion();
	test_little_endian_sha1();
	test_null_arguments();
	return pvpgn_test::test_result();
}
