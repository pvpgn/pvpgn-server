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

#include "common/xstr.h"
#include <string>

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

int main()
{
	t_xstr * str = xstr_alloc();
	CHECK(str != NULL);
	CHECK_EQ(xstr_get_len(str), 0);
	/* an empty string has no buffer to hand out */
	CHECK(xstr_get_str(str) == NULL);

	xstr_cpy_str(str, "hello");
	CHECK_STR_EQ(xstr_get_str(str), "hello");
	CHECK_EQ(xstr_get_len(str), 5);

	xstr_cat_str(str, ", world");
	xstr_cat_char(str, '!');
	CHECK_STR_EQ(xstr_get_str(str), "hello, world!");
	CHECK_EQ(xstr_get_len(str), 13);

	/* at most "len" characters are appended */
	xstr_ncat_str(str, " abcdef", 3);
	CHECK_STR_EQ(xstr_get_str(str), "hello, world! ab");
	xstr_ncat_str(str, "xy", 10);
	CHECK_STR_EQ(xstr_get_str(str), "hello, world! abxy");

	/* NULL sources are ignored when appending */
	xstr_cat_str(str, NULL);
	xstr_ncat_str(str, NULL, 5);
	xstr_cat_xstr(str, NULL);
	CHECK_EQ(xstr_get_len(str), 18);

	t_xstr * other = xstr_alloc();
	xstr_cpy_str(other, "-tail");
	xstr_cat_xstr(str, other);
	CHECK_STR_EQ(xstr_get_str(str), "hello, world! abxy-tail");

	/* copying replaces the content; copying NULL empties it */
	xstr_cpy_str(str, "new");
	CHECK_STR_EQ(xstr_get_str(str), "new");
	xstr_cpy_str(str, NULL);
	CHECK_EQ(xstr_get_len(str), 0);

	/* grows well past its initial allocation */
	std::string expected;
	for (int i = 0; i < 2000; i++)
	{
		xstr_cat_char(str, (char)('a' + i % 26));
		expected += (char)('a' + i % 26);
	}
	CHECK_EQ(xstr_get_len(str), 2000);
	CHECK_STR_EQ(xstr_get_str(str), expected.c_str());

	xstr_clear(str);
	CHECK_EQ(xstr_get_len(str), 0);

	xstr_free(other);
	xstr_free(str);
	return pvpgn_test::test_result();
}
