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

#include "common/conf.h"
#include <cstdio>
#include <cstring>
#include "common/util.h"
#include "common/xalloc.h"

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

/* A small configuration table, built the same way the servers build theirs. */
static unsigned conf_port;
static unsigned conf_enabled;
static const char * conf_name;
static const char * conf_motd;

static int set_port(const char * val) { return conf_set_int(&conf_port, val, 0); }
static int setdef_port() { return conf_set_int(&conf_port, NULL, 6112); }
static const char * get_port() { return conf_get_int(conf_port); }

static int set_enabled(const char * val) { return conf_set_bool(&conf_enabled, val, 0); }
static int setdef_enabled() { return conf_set_bool(&conf_enabled, NULL, 1); }
static const char * get_enabled() { return conf_get_bool(conf_enabled); }

static int set_name(const char * val) { return conf_set_str(&conf_name, val, NULL); }
static int setdef_name() { return conf_set_str(&conf_name, NULL, "default name"); }
static const char * get_name() { return conf_name; }

static int set_motd(const char * val) { return conf_set_str(&conf_motd, val, NULL); }
static int setdef_motd() { return conf_set_str(&conf_motd, NULL, NULL); }
static const char * get_motd() { return conf_motd; }

static t_conf_entry conf_table[] = {
	{ "port", set_port, get_port, setdef_port },
	{ "enabled", set_enabled, get_enabled, setdef_enabled },
	{ "name", set_name, get_name, setdef_name },
	{ "motd", set_motd, get_motd, setdef_motd },
	{ NULL, NULL, NULL, NULL }
};

static void test_value_helpers()
{
	unsigned value = 5;
	CHECK_EQ(conf_set_int(&value, "42", 0), 0);
	CHECK_EQ(value, 42);
	CHECK_EQ(conf_set_int(&value, NULL, 7), 0);
	CHECK_EQ(value, 7);
	/* a bad number is rejected and the value is left alone */
	CHECK(conf_set_int(&value, "seven", 0) < 0);
	CHECK_EQ(value, 7);

	CHECK_EQ(conf_set_bool(&value, "yes", 0), 0);
	CHECK_EQ(value, 1);
	CHECK_EQ(conf_set_bool(&value, "off", 1), 0);
	CHECK_EQ(value, 0);
	CHECK_EQ(conf_set_bool(&value, NULL, 1), 0);
	CHECK_EQ(value, 1);
	CHECK(conf_set_bool(&value, "maybe", 0) < 0);

	CHECK_STR_EQ(conf_get_int(6112), "6112");
	CHECK_STR_EQ(conf_get_bool(1), "true");
	CHECK_STR_EQ(conf_get_bool(0), "false");

	const char * str = NULL;
	CHECK_EQ(conf_set_str(&str, "value", "default"), 0);
	CHECK_STR_EQ(str, "value");
	CHECK_EQ(conf_set_str(&str, NULL, "default"), 0);
	CHECK_STR_EQ(str, "default");
	CHECK_EQ(conf_set_str(&str, NULL, NULL), 0);
	CHECK(str == NULL);
}

static void test_load_file()
{
	std::FILE * fp = std::tmpfile();
	CHECK(fp != NULL);
	if (!fp)
		return;

	std::fputs(
		"# a comment line\r\n"
		"\r\n"
		"port = 4000   # trailing comment\r\n"
		"   enabled = false\r\n"
		"port=5000\r\n"
		"name = \"quoted # not a comment\"\r\n"
		"unknown = ignored\r\n"
		"motd = too many words\r\n"
		"no_equals_sign\r\n", fp);
	std::rewind(fp);

	CHECK_EQ(conf_load_file(fp, conf_table), 0);
	std::fclose(fp);

	/* "port=5000" is ignored: the '=' has to be surrounded by whitespace */
	CHECK_EQ(conf_port, 4000);
	CHECK_EQ(conf_enabled, 0);
	CHECK_STR_EQ(conf_name, "quoted # not a comment");
	/* an unquoted value of several words is rejected, leaving the default */
	CHECK(conf_motd == NULL);
	CHECK_STR_EQ(get_port(), "4000");

	/* loading again starts from the defaults, not from the previous values */
	fp = std::tmpfile();
	CHECK(fp != NULL);
	if (!fp)
		return;
	std::fputs("motd = hello\n", fp);
	std::rewind(fp);
	CHECK_EQ(conf_load_file(fp, conf_table), 0);
	std::fclose(fp);

	CHECK_EQ(conf_port, 6112);
	CHECK_EQ(conf_enabled, 1);
	CHECK_STR_EQ(conf_name, "default name");
	CHECK_STR_EQ(conf_motd, "hello");

	CHECK(conf_load_file(NULL, conf_table) < 0);
}

static void test_load_cmdline()
{
	char arg0[] = "prog";
	char arg1[] = "--port=7000";
	char arg2[] = "-name";
	char arg3[] = "cmdline";
	char arg4[] = "positional";
	char arg5[] = "--enabled";
	char * argv[] = { arg0, arg1, arg2, arg3, arg4, arg5 };

	conf_set_bool(&conf_enabled, "false", 0);
	CHECK_EQ(conf_load_cmdline(6, argv, conf_table), 0);

	CHECK_EQ(conf_port, 7000);
	CHECK_STR_EQ(conf_name, "cmdline");
	/* an option without a value acts as a boolean switch */
	CHECK_EQ(conf_enabled, 1);
	CHECK(conf_motd == NULL);

	CHECK(conf_load_cmdline(6, argv, NULL) < 0);
}

int main()
{
	test_value_helpers();
	test_load_file();
	test_load_cmdline();

	/* unloading releases every string value */
	conf_unload(conf_table);
	CHECK(conf_name == NULL);
	CHECK(conf_motd == NULL);
	file_get_line(NULL);

	return pvpgn_test::test_result();
}
