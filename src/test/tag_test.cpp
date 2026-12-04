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

#include "common/tag.h"

#include <string>

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

static void test_conversion()
{
	char buf[5];

	CHECK_EQ(tag_str_to_uint("STAR"), 0x53544152);
	CHECK_EQ(tag_str_to_uint("STAR"), CLIENTTAG_STARCRAFT_UINT);
	CHECK_EQ(tag_str_to_uint(NULL), 0);

	CHECK_STR_EQ(tag_uint_to_str(buf, 0x53544152), "STAR");
	CHECK_STR_EQ(tag_uint_to_revstr(buf, 0x53544152), "RATS");
	CHECK(tag_uint_to_str2(0x53544152) == "STAR");

	/* zero means "unknown" */
	CHECK_STR_EQ(tag_uint_to_str(buf, 0), "UNKN");
	CHECK_STR_EQ(tag_uint_to_revstr(buf, 0), "UNKN");
	CHECK(tag_uint_to_str2(0) == "UNKN");

	/* the case-insensitive variant upper-cases first */
	CHECK_EQ(tag_case_str_to_uint("star"), CLIENTTAG_STARCRAFT_UINT);
	CHECK_EQ(tag_case_str_to_uint("W3xp"), CLIENTTAG_WAR3XP_UINT);
}

static void test_clienttags()
{
	CHECK_EQ(clienttag_str_to_uint("SEXP"), CLIENTTAG_BROODWARS_UINT);
	CHECK_EQ(clienttag_str_to_uint("D2XP"), CLIENTTAG_DIABLO2XP_UINT);
	CHECK_EQ(clienttag_str_to_uint(NULL), CLIENTTAG_UNKNOWN_UINT);

	CHECK_STR_EQ(clienttag_uint_to_str(CLIENTTAG_STARCRAFT_UINT), "STAR");
	CHECK_STR_EQ(clienttag_uint_to_str(CLIENTTAG_WARCRAFT3_UINT), "WAR3");
	CHECK_STR_EQ(clienttag_uint_to_str(CLIENTTAG_DIABLO2DV_UINT), "D2DV");

	CHECK_EQ(tag_check_client(CLIENTTAG_STARCRAFT_UINT), 1);
	CHECK_EQ(tag_check_client(CLIENTTAG_WAR3XP_UINT), 1);
	CHECK_EQ(tag_check_client(tag_str_to_uint("ZZZZ")), 0);

	CHECK_EQ(tag_check_arch(ARCHTAG_WINX86_UINT), 1);
	CHECK_EQ(tag_check_arch(tag_str_to_uint("IX86")), 1);
	CHECK_EQ(tag_check_arch(tag_str_to_uint("ZZZZ")), 0);
}

static void test_allow_list()
{
	/* 0 means allowed, -1 means not allowed */
	CHECK_EQ(tag_check_in_list(CLIENTTAG_STARCRAFT_UINT, NULL), 0);
	CHECK_EQ(tag_check_in_list(CLIENTTAG_STARCRAFT_UINT, "all"), 0);
	CHECK_EQ(tag_check_in_list(CLIENTTAG_STARCRAFT_UINT, "ALL"), 0);
	CHECK_EQ(tag_check_in_list(CLIENTTAG_STARCRAFT_UINT, "STAR"), 0);
	CHECK_EQ(tag_check_in_list(CLIENTTAG_STARCRAFT_UINT, "SEXP,STAR,W3XP"), 0);
	CHECK_EQ(tag_check_in_list(CLIENTTAG_STARCRAFT_UINT, "SEXP,W3XP"), -1);
	CHECK_EQ(tag_check_in_list(CLIENTTAG_STARCRAFT_UINT, ""), -1);
}

int main()
{
	test_conversion();
	test_clienttags();
	test_allow_list();
	return pvpgn_test::test_result();
}
