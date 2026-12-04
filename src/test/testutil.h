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
#ifndef INCLUDED_TESTUTIL_H
#define INCLUDED_TESTUTIL_H

/*
 * Minimal check macros for the unit tests. Unlike assert() they stay active
 * in release builds, report every failure rather than stopping at the first,
 * and print both values when a comparison fails.
 *
 * Usage: use the CHECK* macros, then "return test_result();" from main().
 */

#include <cstring>
#include <iostream>
#include <string>

namespace pvpgn_test
{
	static int failures = 0;

	inline std::string show(const char * s)
	{
		return s ? std::string("\"") + s + "\"" : std::string("(null)");
	}

	inline int test_result()
	{
		if (failures)
			std::cerr << failures << " check(s) failed\n";
		return failures ? 1 : 0;
	}
}

#define CHECK(cond) \
	do { \
		if (!(cond)) { \
			++pvpgn_test::failures; \
			std::cerr << __FILE__ << ":" << __LINE__ << ": CHECK failed: " << #cond << "\n"; \
		} \
	} while (0)

/* Compares integer values. */
#define CHECK_EQ(actual, expected) \
	do { \
		const long long check_a = static_cast<long long>(actual); \
		const long long check_e = static_cast<long long>(expected); \
		if (check_a != check_e) { \
			++pvpgn_test::failures; \
			std::cerr << __FILE__ << ":" << __LINE__ << ": CHECK_EQ failed: " << #actual \
				<< " is " << check_a << " (0x" << std::hex << check_a << std::dec << ")" \
				<< ", expected " << check_e << " (0x" << std::hex << check_e << std::dec << ")\n"; \
		} \
	} while (0)

/* Compares C strings; a NULL pointer only equals another NULL pointer. */
#define CHECK_STR_EQ(actual, expected) \
	do { \
		const char * check_a = (actual); \
		const char * check_e = (expected); \
		if ((!check_a || !check_e) ? (check_a != check_e) : (std::strcmp(check_a, check_e) != 0)) { \
			++pvpgn_test::failures; \
			std::cerr << __FILE__ << ":" << __LINE__ << ": CHECK_STR_EQ failed: " << #actual \
				<< " is " << pvpgn_test::show(check_a) \
				<< ", expected " << pvpgn_test::show(check_e) << "\n"; \
		} \
	} while (0)

#endif
