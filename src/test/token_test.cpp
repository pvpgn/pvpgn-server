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

#include "common/token.h"

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

int main()
{
	unsigned int pos = 0;
	char line[] = "  first \"second token\"\tthird";

	CHECK_STR_EQ(next_token(line, &pos), "first");
	/* quotes group words into one token */
	CHECK_STR_EQ(next_token(line, &pos), "second token");
	CHECK_STR_EQ(next_token(line, &pos), "third");
	CHECK(next_token(line, &pos) == NULL);
	/* stays at the end */
	CHECK(next_token(line, &pos) == NULL);

	pos = 0;
	char blank[] = "   \t ";
	CHECK(next_token(blank, &pos) == NULL);

	pos = 0;
	char empty[] = "";
	CHECK(next_token(empty, &pos) == NULL);

	/* an unterminated quote runs to the end of the line */
	pos = 0;
	char open[] = "a \"b c";
	CHECK_STR_EQ(next_token(open, &pos), "a");
	CHECK_STR_EQ(next_token(open, &pos), "b c");
	CHECK(next_token(open, &pos) == NULL);

	pos = 0;
	CHECK(next_token(NULL, &pos) == NULL);
	CHECK(next_token(line, NULL) == NULL);

	return pvpgn_test::test_result();
}
