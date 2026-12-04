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

#include "common/hashtable.h"

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

/* hashtable_destroy() does not free entries that are still in the table, so
 * a table has to be emptied first. */
static void empty_and_destroy(t_hashtable * table)
{
	t_entry * curr;
	HASHTABLE_TRAVERSE(table, curr)
		hashtable_remove_entry(table, curr);
	CHECK_EQ(hashtable_get_length(table), 0);
	CHECK_EQ(hashtable_destroy(table), 0);
}

static void test_insert_and_lookup()
{
	int a = 1, b = 2, c = 3, other = 4;
	CHECK(hashtable_create(0) == NULL);

	t_hashtable * table = hashtable_create(4);
	CHECK(table != NULL);
	CHECK_EQ(hashtable_get_length(table), 0);
	CHECK(hashtable_get_first(table) == NULL);

	/* hashes 1 and 5 land in the same row of a 4 row table */
	CHECK_EQ(hashtable_insert_data(table, &a, 1), 0);
	CHECK_EQ(hashtable_insert_data(table, &b, 5), 0);
	CHECK_EQ(hashtable_insert_data(table, &c, 2), 0);
	CHECK_EQ(hashtable_get_length(table), 3);

	t_entry * entry = hashtable_get_entry_by_data(table, &b, 5);
	CHECK(entry != NULL);
	CHECK(entry_get_data(entry) == &b);
	hashtable_entry_release(entry);

	CHECK(hashtable_get_entry_by_data(table, &other, 1) == NULL);
	/* looking in the wrong row does not find it */
	CHECK(hashtable_get_entry_by_data(table, &c, 3) == NULL);

	empty_and_destroy(table);
}

static void test_traverse()
{
	int values[10];
	t_hashtable * table = hashtable_create(3);
	for (int i = 0; i < 10; i++)
	{
		values[i] = i;
		hashtable_insert_data(table, &values[i], (unsigned int)i);
	}

	/* every entry is visited exactly once */
	int seen[10] = { 0 };
	int count = 0;
	t_entry * curr;
	HASHTABLE_TRAVERSE(table, curr)
	{
		int * value = (int *)entry_get_data(curr);
		seen[*value]++;
		count++;
	}
	CHECK_EQ(count, 10);
	for (int i = 0; i < 10; i++)
		CHECK_EQ(seen[i], 1);

	/* only the entries sharing a row with hash 1: values 1, 4 and 7 */
	int sum = 0;
	count = 0;
	HASHTABLE_TRAVERSE_MATCHING(table, curr, 1)
	{
		sum += *(int *)entry_get_data(curr);
		count++;
	}
	CHECK_EQ(count, 3);
	CHECK_EQ(sum, 12);

	empty_and_destroy(table);
}

static void test_remove()
{
	int a = 1, b = 2, c = 3;
	t_hashtable * table = hashtable_create(2);
	hashtable_insert_data(table, &a, 0);
	hashtable_insert_data(table, &b, 0);
	hashtable_insert_data(table, &c, 1);

	CHECK_EQ(hashtable_remove_data(table, &b, 0), 0);
	CHECK_EQ(hashtable_get_length(table), 2);
	CHECK(hashtable_get_entry_by_data(table, &b, 0) == NULL);
	/* already gone */
	CHECK(hashtable_remove_data(table, &b, 0) < 0);

	/* a removed entry is skipped by traversal even before a purge */
	int count = 0;
	t_entry * curr;
	HASHTABLE_TRAVERSE(table, curr)
	{
		CHECK(entry_get_data(curr) != &b);
		count++;
	}
	CHECK_EQ(count, 2);

	CHECK_EQ(hashtable_purge(table), 0);
	CHECK_EQ(hashtable_get_length(table), 2);

	/* removing during a traversal is allowed */
	HASHTABLE_TRAVERSE(table, curr)
		hashtable_remove_entry(table, curr);
	CHECK_EQ(hashtable_get_length(table), 0);
	CHECK(hashtable_get_first(table) == NULL);

	hashtable_destroy(table);
}

static void test_null_arguments()
{
	int a = 1;
	CHECK(hashtable_destroy(NULL) < 0);
	CHECK(hashtable_purge(NULL) < 0);
	CHECK(hashtable_insert_data(NULL, &a, 0) < 0);
	CHECK(hashtable_get_entry_by_data(NULL, &a, 0) == NULL);
	CHECK(hashtable_remove_data(NULL, &a, 0) < 0);
	CHECK(hashtable_entry_release(NULL) < 0);
	CHECK(entry_get_data(NULL) == NULL);
}

int main()
{
	test_insert_and_lookup();
	test_traverse();
	test_remove();
	test_null_arguments();
	return pvpgn_test::test_result();
}
