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

#include "common/util.h"

#include <cstdio>
#include <cstring>
#include <string>

#include "common/xalloc.h"
#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

static void test_strstart()
{
	/* 0 when "full" starts with the word "part" */
	CHECK_EQ(strstart("/kick user", "/kick"), 0);
	CHECK_EQ(strstart("/kick", "/kick"), 0);
	/* a longer word is not a match */
	CHECK(strstart("/kickban user", "/kick") != 0);
	CHECK(strstart("/ki", "/kick") != 0);
	CHECK(strstart("/ban user", "/kick") != 0);
}

static void test_str_to_number()
{
	unsigned int n = 99;
	CHECK_EQ(str_to_uint("0", &n), 0);
	CHECK_EQ(n, 0);
	CHECK_EQ(str_to_uint("6112", &n), 0);
	CHECK_EQ(n, 6112);
	CHECK_EQ(str_to_uint("  +42", &n), 0);
	CHECK_EQ(n, 42);
	CHECK_EQ(str_to_uint("4294967295", &n), 0);
	CHECK(n == 4294967295U);

	n = 7;
	CHECK(str_to_uint("4294967296", &n) < 0);
	CHECK(str_to_uint("-1", &n) < 0);
	CHECK(str_to_uint("12abc", &n) < 0);
	CHECK(str_to_uint("12 ", &n) < 0);
	CHECK(str_to_uint(NULL, &n) < 0);
	CHECK(str_to_uint("1", NULL) < 0);
	/* the output is left alone on failure */
	CHECK_EQ(n, 7);

	unsigned short s = 0;
	CHECK_EQ(str_to_ushort("65535", &s), 0);
	CHECK_EQ(s, 65535);
	CHECK(str_to_ushort("65536", &s) < 0);
	CHECK(str_to_ushort("port", &s) < 0);
}

static void test_str_get_bool()
{
	CHECK_EQ(str_get_bool("true"), 1);
	CHECK_EQ(str_get_bool("TRUE"), 1);
	CHECK_EQ(str_get_bool("Yes"), 1);
	CHECK_EQ(str_get_bool("on"), 1);
	CHECK_EQ(str_get_bool("1"), 1);
	CHECK_EQ(str_get_bool("false"), 0);
	CHECK_EQ(str_get_bool("No"), 0);
	CHECK_EQ(str_get_bool("OFF"), 0);
	CHECK_EQ(str_get_bool("0"), 0);
	CHECK_EQ(str_get_bool("maybe"), -1);
	CHECK_EQ(str_get_bool(""), -1);
	CHECK_EQ(str_get_bool("2"), -1);
	CHECK_EQ(str_get_bool(NULL), -1);
}

static void test_time_strings()
{
	CHECK_STR_EQ(seconds_to_timestr(0), "0 seconds.");
	CHECK_STR_EQ(seconds_to_timestr(1), "1 second.");
	CHECK_STR_EQ(seconds_to_timestr(61), "1 minute 1 second");
	CHECK_STR_EQ(seconds_to_timestr(3600), "1 hour 0 minutes 0 seconds");
	CHECK_STR_EQ(seconds_to_timestr(2 * 86400 + 3 * 3600 + 4 * 60 + 5), "2 days 3 hours 4 minutes 5 seconds");

	unsigned int secs = 0;
	CHECK_EQ(clockstr_to_seconds("45", &secs), 0);
	CHECK_EQ(secs, 45);
	CHECK_EQ(clockstr_to_seconds("2:05", &secs), 0);
	CHECK_EQ(secs, 125);
	CHECK_EQ(clockstr_to_seconds("1:00:00", &secs), 0);
	CHECK_EQ(secs, 3600);
	CHECK(clockstr_to_seconds("1h", &secs) < 0);
	CHECK(clockstr_to_seconds(NULL, &secs) < 0);
	CHECK(clockstr_to_seconds("1:00", NULL) < 0);
}

static void test_escape()
{
	char * out;

	out = escape_chars("a\"b\\c\n\001", 7);
	CHECK_STR_EQ(out, "a\\\"b\\\\c\\n\\001");
	char * back = unescape_chars(out);
	CHECK_STR_EQ(back, "a\"b\\c\n\001");
	xfree(back);
	xfree(out);

	out = unescape_chars("tab\\there \\101 \\q");
	/* \101 is octal for 'A'; an unknown escape is kept as it is */
	CHECK_STR_EQ(out, "tab\there A \\q");
	xfree(out);

	out = escape_fs_chars("a/b\\c:d%e", 9);
	CHECK_STR_EQ(out, "a%2Fb%5Cc%3Ad%25e");
	xfree(out);

	CHECK(escape_chars(NULL, 0) == NULL);
	CHECK(escape_fs_chars(NULL, 0) == NULL);
	CHECK(unescape_chars(NULL) == NULL);
}

static void test_hex()
{
	char text[16];
	const char raw[] = { 0x00, 0x7f, (char)0xff, 0x1a };
	str_to_hex(text, raw, 4);
	CHECK_STR_EQ(text, "00 7F FF 1A ");

	char data[4];
	/* returns the number of bytes converted */
	CHECK_EQ(hex_to_str(text, data, 4), 4);
	CHECK_EQ(std::memcmp(data, raw, 4), 0);

	/* lower case digits are accepted too */
	std::memset(data, 0, sizeof(data));
	CHECK_EQ(hex_to_str("00 7f ff 1a ", data, 4), 4);
	CHECK_EQ(std::memcmp(data, raw, 4), 0);
}

static void test_misc()
{
	char word[] = "abcde";
	CHECK_STR_EQ(strreverse(word), "edcba");
	char empty[] = "";
	CHECK_STR_EQ(strreverse(empty), "");

	char line[] = " \t  first second";
	char * p = str_skip_space(line);
	CHECK_STR_EQ(p, "first second");
	p = str_skip_word(p);
	CHECK_STR_EQ(p, " second");
}

static void test_file_get_line()
{
	std::FILE * fp = std::tmpfile();
	CHECK(fp != NULL);
	if (!fp)
		return;

	/* DOS line endings, a backslash continuation, a line longer than the
	 * initial buffer, an empty line and a final line without a newline */
	std::string longline(300, 'x');
	std::fputs("first\r\n", fp);
	std::fputs("con\\\ntinued\n", fp);
	std::fputs(longline.c_str(), fp);
	std::fputs("\n\nlast", fp);
	std::rewind(fp);

	CHECK_STR_EQ(file_get_line(fp), "first");
	CHECK_STR_EQ(file_get_line(fp), "continued");
	CHECK_STR_EQ(file_get_line(fp), longline.c_str());
	CHECK_STR_EQ(file_get_line(fp), "");
	CHECK_STR_EQ(file_get_line(fp), "last");
	CHECK(file_get_line(fp) == NULL);

	std::fclose(fp);
	file_get_line(NULL); /* frees the internal buffer */
}

int main()
{
	test_strstart();
	test_str_to_number();
	test_str_get_bool();
	test_time_strings();
	test_escape();
	test_hex();
	test_misc();
	test_file_get_line();
	return pvpgn_test::test_result();
}
