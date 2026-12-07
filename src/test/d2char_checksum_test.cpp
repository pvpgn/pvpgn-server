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

#include "common/d2char_checksum.h"

#include <cstring>

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

/* The Diablo II character save checksum: for every byte,
 * checksum = rotate_left(checksum, 1) + byte, where the 4 bytes holding the
 * stored checksum itself (at "offset") count as zero. */

int main()
{
	const unsigned char small[] = { 1, 2, 3 };
	/* offset beyond the data: ((1 * 2) + 2) * 2 + 3 */
	CHECK_EQ(d2charsave_checksum(small, 3, 100), 11);

	/* the checksum field is skipped whatever it contains */
	const unsigned char with_field_a[] = { 9, 9, 9, 9, 1, 2 };
	const unsigned char with_field_b[] = { 0, 0, 0, 0, 1, 2 };
	CHECK_EQ(d2charsave_checksum(with_field_a, 6, 0), 4);
	CHECK_EQ(d2charsave_checksum(with_field_b, 6, 0), 4);

	/* field in the middle, as in a real save (offset 12) */
	unsigned char save[20];
	std::memset(save, 1, sizeof(save));
	const int clean = d2charsave_checksum(save, sizeof(save), 12);
	save[12] = 0xaa;
	save[15] = 0x55;
	CHECK_EQ(d2charsave_checksum(save, sizeof(save), 12), clean);
	/* ...but a change anywhere else is detected */
	save[16] ^= 1;
	CHECK(d2charsave_checksum(save, sizeof(save), 12) != clean);

	/* the top bit wraps around into the bottom bit */
	unsigned char ones[33];
	std::memset(ones, 1, sizeof(ones));
	CHECK_EQ(d2charsave_checksum(ones, 31, 1000), 0x7fffffff);
	CHECK_EQ(d2charsave_checksum(ones, 32, 1000), -1);
	CHECK_EQ(d2charsave_checksum(ones, 33, 1000), 0);

	CHECK_EQ(d2charsave_checksum(NULL, 10, 0), 0);
	CHECK_EQ(d2charsave_checksum(small, 0, 0), 0);

	return pvpgn_test::test_result();
}
