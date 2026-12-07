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

#include "common/proginfo.h"
#include <cstdint>

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

int main()
{
	std::uint32_t vernum = 0;

	/* dotted versions: the first part ends up in the top byte */
	CHECK_EQ(verstr_to_vernum("1.16.1.1", &vernum), 0);
	CHECK_EQ(vernum, 0x01100101);
	CHECK(vernum_to_verstr(0x01100101) == "1.16.1.1");

	/* missing trailing parts count as zero */
	CHECK_EQ(verstr_to_vernum("1.9", &vernum), 0);
	CHECK_EQ(vernum, 0x01090000);
	CHECK_EQ(verstr_to_vernum("1.9.2", &vernum), 0);
	CHECK_EQ(vernum, 0x01090200);

	/* the old undotted form: "109" means 1.0.9 */
	CHECK_EQ(verstr_to_vernum("109", &vernum), 0);
	CHECK_EQ(vernum, 0x01000900);

	/* each part has to fit in a byte */
	CHECK(verstr_to_vernum("1.256.0.0", &vernum) < 0);
	CHECK(verstr_to_vernum("1.2.3.4", NULL) < 0);

	CHECK(vernum_to_verstr(0) == "0.0.0.0");
	CHECK(vernum_to_verstr(0xffffffff) == "255.255.255.255");

	/* verparts are given lowest part first */
	CHECK_EQ(verparts_to_vernum(1, 1, 16, 1, &vernum), 0);
	CHECK_EQ(vernum, 0x01100101);
	CHECK(verparts_to_vernum(1, 2, 3, 4, NULL) < 0);

	return pvpgn_test::test_result();
}
