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

#include "common/bn_type.h"

#include <cstdint>
#include <cstring>

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

/* bn_* types are raw byte arrays as they appear on the wire: the plain
 * set/get functions are little-endian, the "n" variants are big-endian. */

static void test_byte_order()
{
	bn_short s;
	bn_short_set(&s, 0x1234);
	CHECK_EQ(s[0], 0x34);
	CHECK_EQ(s[1], 0x12);
	CHECK_EQ(bn_short_get(s), 0x1234);
	CHECK_EQ(bn_short_nget(s), 0x3412);

	bn_short_nset(&s, 0x1234);
	CHECK_EQ(s[0], 0x12);
	CHECK_EQ(s[1], 0x34);
	CHECK_EQ(bn_short_nget(s), 0x1234);

	bn_int i;
	bn_int_set(&i, 0x12345678);
	CHECK_EQ(i[0], 0x78);
	CHECK_EQ(i[1], 0x56);
	CHECK_EQ(i[2], 0x34);
	CHECK_EQ(i[3], 0x12);
	CHECK_EQ(bn_int_get(i), 0x12345678);
	CHECK_EQ(bn_int_nget(i), 0x78563412);

	bn_int_nset(&i, 0x12345678);
	CHECK_EQ(i[0], 0x12);
	CHECK_EQ(i[3], 0x78);
	CHECK_EQ(bn_int_nget(i), 0x12345678);

	bn_byte b;
	bn_byte_set(&b, 0xab);
	CHECK_EQ(b[0], 0xab);
	CHECK_EQ(bn_byte_get(b), 0xab);
}

static void test_long()
{
	bn_long l;
	bn_long_set(&l, 0x0123456789abcdefULL);
	CHECK_EQ(l[0], 0xef);
	CHECK_EQ(l[7], 0x01);
	CHECK(bn_long_get(l) == 0x0123456789abcdefULL);
	/* "a" is the high 32 bits, "b" the low 32 bits */
	CHECK_EQ(bn_long_get_a(l), 0x01234567);
	CHECK_EQ(bn_long_get_b(l), 0x89abcdef);

	bn_long_set_a_b(&l, 0xdeadbeef, 0x00c0ffee);
	CHECK(bn_long_get(l) == 0xdeadbeef00c0ffeeULL);

	bn_long_nset(&l, 0x0123456789abcdefULL);
	CHECK_EQ(l[0], 0x01);
	CHECK_EQ(l[7], 0xef);

	bn_long_nset_a_b(&l, 0x01234567, 0x89abcdef);
	CHECK_EQ(l[0], 0x01);
	CHECK_EQ(l[3], 0x67);
	CHECK_EQ(l[4], 0x89);
	CHECK_EQ(l[7], 0xef);
}

static void test_tags()
{
	/* tags are stored reversed, so "STAR" goes over the wire as "RATS" */
	bn_int i;
	CHECK_EQ(bn_int_tag_set(&i, "STAR"), 0);
	CHECK_EQ(i[0], 'R');
	CHECK_EQ(i[1], 'A');
	CHECK_EQ(i[2], 'T');
	CHECK_EQ(i[3], 'S');
	CHECK_EQ(bn_int_get(i), 0x53544152);

	CHECK_EQ(bn_int_tag_eq(i, "STAR"), 0);
	CHECK(bn_int_tag_eq(i, "SEXP") != 0);

	char buf[8];
	std::memset(buf, 'x', sizeof(buf));
	CHECK_EQ(bn_int_tag_get(&i, buf, sizeof(buf)), 0);
	CHECK_STR_EQ(buf, "STAR");

	/* a short destination gets a truncated, still terminated, tag */
	std::memset(buf, 'x', sizeof(buf));
	CHECK_EQ(bn_int_tag_get(&i, buf, 4), 0);
	CHECK_STR_EQ(buf, "STA");
	CHECK(bn_int_tag_get(&i, buf, 0) < 0);

	bn_short s;
	CHECK_EQ(bn_short_tag_set(&s, "AB"), 0);
	CHECK_EQ(s[0], 'B');
	CHECK_EQ(s[1], 'A');
	CHECK_EQ(bn_short_tag_eq(s, "AB"), 0);
	CHECK_EQ(bn_short_tag_get(&s, buf, sizeof(buf)), 0);
	CHECK_STR_EQ(buf, "AB");

	bn_long l;
	CHECK_EQ(bn_long_tag_set(&l, "ABCDEFGH"), 0);
	CHECK_EQ(l[0], 'H');
	CHECK_EQ(l[7], 'A');
	CHECK_EQ(bn_long_tag_eq(l, "ABCDEFGH"), 0);
}

static void test_null_arguments()
{
	bn_int i;
	CHECK(bn_int_set(NULL, 1) < 0);
	CHECK(bn_int_tag_set(&i, NULL) < 0);
	CHECK(bn_int_tag_set(NULL, "STAR") < 0);
	CHECK(bn_raw_set(NULL, "abc", 3) < 0);
}

static void test_raw()
{
	unsigned char dst[4] = { 0, 0, 0, 0 };
	const unsigned char src[4] = { 1, 2, 3, 4 };
	CHECK_EQ(bn_raw_set(dst, src, 3), 0);
	CHECK_EQ(dst[0], 1);
	CHECK_EQ(dst[2], 3);
	CHECK_EQ(dst[3], 0);
}

int main()
{
	test_byte_order();
	test_long();
	test_tags();
	test_null_arguments();
	test_raw();
	return pvpgn_test::test_result();
}
