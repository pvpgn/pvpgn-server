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

#include "common/xstring.h"

#include <cstring>
#include <string>

#include "common/xalloc.h"
#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

static void test_case_and_hex_digits()
{
	char mixed[] = "MiXeD 123 CaSe";
	CHECK_STR_EQ(strtolower(mixed), "mixed 123 case");
	CHECK(strtolower(NULL) == NULL);

	CHECK_EQ(xtoi('0'), 0);
	CHECK_EQ(xtoi('9'), 9);
	CHECK_EQ(xtoi('a'), 10);
	CHECK_EQ(xtoi('F'), 15);
}

static void test_strip_affix()
{
	char a[] = "  \tpadded text \t ";
	CHECK_STR_EQ(str_strip_affix(a, " \t"), "padded text");
	char b[] = "nothing";
	CHECK_STR_EQ(str_strip_affix(b, " \t"), "nothing");
	char c[] = "    ";
	CHECK_STR_EQ(str_strip_affix(c, " "), "");
	char d[] = "\"quoted\"";
	CHECK_STR_EQ(str_strip_affix(d, "\""), "quoted");
	char e[] = " keep ";
	CHECK_STR_EQ(str_strip_affix(e, NULL), " keep ");
	CHECK(str_strip_affix(NULL, " ") == NULL);
}

static void test_hexstr()
{
	char * out = hexstrdup((const unsigned char *)"a\\x41\\n\\\\b\\x7");
	CHECK_STR_EQ(out, "aA\n\\b\007");
	xfree(out);
	CHECK(hexstrdup(NULL) == NULL);

	char raw[4];
	/* stops when the destination is full */
	CHECK_EQ(hexstrtoraw((const unsigned char *)"\\x01\\x02\\x03\\x04\\x05", raw, sizeof(raw)), 4);
	CHECK_EQ(raw[0], 1);
	CHECK_EQ(raw[3], 4);
}

static void test_strtoargv()
{
	unsigned int count = 0;
	char ** argv = strtoargv("  one \"two words\" \tthree \"with \\\" quote\"", &count);
	CHECK(argv != NULL);
	CHECK_EQ(count, 4);
	if (argv && count == 4)
	{
		CHECK_STR_EQ(argv[0], "one");
		CHECK_STR_EQ(argv[1], "two words");
		CHECK_STR_EQ(argv[2], "three");
		CHECK_STR_EQ(argv[3], "with \" quote");
	}
	if (argv)
		xfree(argv);

	/* nothing but whitespace gives no array at all */
	count = 5;
	CHECK(strtoargv("   \t ", &count) == NULL);
	CHECK_EQ(count, 0);
	CHECK(strtoargv(NULL, &count) == NULL);
	CHECK(strtoargv("a b", NULL) == NULL);
}

static void test_arraytostr()
{
	char one[] = "one";
	char three[] = "three";
	char * parts[] = { one, NULL, three };
	char * joined = arraytostr(parts, ", ", 3);
	/* NULL entries are skipped */
	CHECK_STR_EQ(joined, "one, three");
	xfree(joined);

	joined = arraytostr(parts, ", ", 0);
	CHECK_STR_EQ(joined, "");
	xfree(joined);

	CHECK(arraytostr(NULL, ",", 1) == NULL);
	CHECK(arraytostr(parts, NULL, 1) == NULL);
}

static void test_replace()
{
	char orig[] = "a-b-c";
	char rep[] = "-";
	char with[] = "<>";
	char * out = str_replace(orig, rep, with);
	CHECK_STR_EQ(out, "a<>b<>c");
	xfree(out);

	char none[] = "+";
	out = str_replace(orig, none, with);
	CHECK_STR_EQ(out, "a-b-c");
	xfree(out);

	CHECK(str_replace(NULL, rep, with) == NULL);

	/* nothing to search for gives an unchanged copy */
	char nothing[] = "";
	out = str_replace(orig, nothing, with);
	CHECK_STR_EQ(out, "a-b-c");
	xfree(out);
	out = str_replace(orig, NULL, with);
	CHECK_STR_EQ(out, "a-b-c");
	xfree(out);

	/* a NULL replacement removes the matches */
	out = str_replace(orig, rep, NULL);
	CHECK_STR_EQ(out, "abc");
	xfree(out);

	CHECK(str_replace_nl("line one\\nline two\\n") == "line one\nline two\n");
	CHECK(str_replace_nl("no newline") == "no newline");

	CHECK(std_to_string(6112) == "6112");
}

static void test_find_substr()
{
	char name[] = "DarkTemplar";
	CHECK(find_substr(name, "Dark"));
	CHECK(find_substr(name, "templar"));
	CHECK(find_substr(name, "KTEM"));
	CHECK(find_substr(name, "DarkTemplar"));
	CHECK(find_substr(name, ""));

	/* shares letters at the same positions, but is not a substring */
	CHECK(!find_substr(name, "Dork"));
	CHECK(!find_substr(name, "xaxx"));
	CHECK(!find_substr(name, "Templars"));
	CHECK(!find_substr(name, "DarkTemplarX"));

	char empty[] = "";
	CHECK(!find_substr(empty, "a"));
	CHECK(!find_substr(NULL, "a"));
	CHECK(!find_substr(name, NULL));
}

int main()
{
	test_case_and_hex_digits();
	test_strip_affix();
	test_hexstr();
	test_strtoargv();
	test_arraytostr();
	test_replace();
	test_find_substr();
	return pvpgn_test::test_result();
}
