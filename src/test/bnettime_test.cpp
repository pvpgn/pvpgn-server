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

#include "common/bnettime.h"
#include <ctime>
#include "common/bn_type.h"

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

/* Battle.net time is the Windows FILETIME format: 100 nanosecond units since
 * 1601-01-01, held as an upper and a lower 32 bit word. The reference pairs
 * below come from the packet captures recorded in bnettime.cpp. */

static void test_epoch()
{
	/* the Unix epoch */
	t_bnettime t = time_to_bnettime(0, 0);
	CHECK_STR_EQ(bnettime_get_str(t), "27111902 3577643008");
	CHECK_EQ(bnettime_to_time(t), 0);

	/* 2001-09-09 01:46:40 UTC as a FILETIME is 0x01c138d144ff8000 */
	t = time_to_bnettime(1000000000, 0);
	CHECK_STR_EQ(bnettime_get_str(t), "29440209 1157595136");
	CHECK_EQ(bnettime_to_time(t), 1000000000);
}

static void test_string_form()
{
	t_bnettime t;
	CHECK_EQ(bnettime_set_str(&t, "29304451 3046165090"), 0);
	CHECK_STR_EQ(bnettime_get_str(t), "29304451 3046165090");
	/* 1999-11-04 05:16 GMT according to the capture notes */
	std::time_t when = bnettime_to_time(t);
	CHECK(when >= 941692560 && when < 941692620);

	CHECK(bnettime_set_str(&t, "12345") < 0);
	CHECK(bnettime_set_str(&t, NULL) < 0);
	CHECK(bnettime_set_str(NULL, "1 2") < 0);
}

static void test_wire_form()
{
	t_bnettime t;
	bnettime_set_str(&t, "27111902 3577643008");

	/* on the wire: the lower word first, each little-endian */
	bn_long wire;
	bnettime_to_bn_long(t, &wire);
	CHECK(bn_long_get(wire) == 0x019db1ded53e8000ULL);
	CHECK_EQ(wire[0], 0x00);
	CHECK_EQ(wire[7], 0x01);

	t_bnettime back;
	bn_long_to_bnettime(wire, &back);
	CHECK_STR_EQ(bnettime_get_str(back), "27111902 3577643008");
}

static void test_timezone_bias()
{
	/* The bias is in minutes and is subtracted. The conversion goes through
	 * floating point, so allow the result to be a second short. */
	t_bnettime t = time_to_bnettime(1000000000, 0);
	std::time_t shifted = bnettime_to_time(bnettime_add_tzbias(t, 60));
	CHECK(shifted == 1000000000 - 3600 || shifted == 1000000000 - 3601);
	shifted = bnettime_to_time(bnettime_add_tzbias(t, -90));
	CHECK(shifted == 1000000000 + 5400 || shifted == 1000000000 + 5399);
}

int main()
{
	test_epoch();
	test_string_form();
	test_wire_form();
	test_timezone_bias();
	return pvpgn_test::test_result();
}
