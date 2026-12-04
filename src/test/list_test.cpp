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

#include "common/list.h"

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

static void test_append_and_prepend()
{
	int a = 1, b = 2, c = 3;
	t_list * list = list_create();
	CHECK(list != NULL);
	CHECK_EQ(list_get_length(list), 0);
	CHECK(list_get_first(list) == NULL);
	CHECK(list_get_data_by_pos(list, 0) == NULL);

	CHECK_EQ(list_append_data(list, &b), 0);
	CHECK_EQ(list_append_data(list, &c), 0);
	CHECK_EQ(list_prepend_data(list, &a), 0);
	CHECK_EQ(list_get_length(list), 3);

	CHECK(list_get_data_by_pos(list, 0) == &a);
	CHECK(list_get_data_by_pos(list, 1) == &b);
	CHECK(list_get_data_by_pos(list, 2) == &c);
	CHECK(list_get_data_by_pos(list, 3) == NULL);

	/* traversal visits the elements in order */
	int sum = 0, count = 0;
	t_elem * curr;
	LIST_TRAVERSE(list, curr)
	{
		int * value = (int *)elem_get_data(curr);
		sum = sum * 10 + *value;
		count++;
	}
	CHECK_EQ(count, 3);
	CHECK_EQ(sum, 123);

	t_elem * elem = list_get_elem_by_data(list, &b);
	CHECK(elem != NULL);
	CHECK(elem_get_data(elem) == &b);
	CHECK_EQ(elem_set_data(elem, &a), 0);
	CHECK(list_get_data_by_pos(list, 1) == &a);
	CHECK(list_get_elem_by_data(list, &b) == NULL);

	while ((elem = list_get_first(list)))
		list_remove_elem(list, &elem);
	CHECK_EQ(list_destroy(list), 0);
}

static void test_remove()
{
	int a = 1, b = 2, c = 3, other = 4;
	t_elem * elem = NULL;
	t_list * list = list_create();
	list_append_data(list, &a);
	list_append_data(list, &b);
	list_append_data(list, &c);

	/* not in the list */
	CHECK(list_remove_data(list, &other, &elem) < 0);
	CHECK_EQ(list_get_length(list), 3);

	/* middle, then head, then the last one */
	CHECK_EQ(list_remove_data(list, &b, &elem), 0);
	CHECK_EQ(list_get_length(list), 2);
	CHECK(list_get_data_by_pos(list, 0) == &a);
	CHECK(list_get_data_by_pos(list, 1) == &c);

	CHECK_EQ(list_remove_data(list, &a, &elem), 0);
	CHECK(list_get_data_by_pos(list, 0) == &c);

	CHECK_EQ(list_remove_data(list, &c, &elem), 0);
	CHECK_EQ(list_get_length(list), 0);
	CHECK(list_get_first(list) == NULL);

	/* still usable once emptied */
	list_append_data(list, &a);
	CHECK_EQ(list_get_length(list), 1);
	CHECK(list_get_data_by_pos(list, 0) == &a);
	CHECK_EQ(list_remove_data(list, &a, &elem), 0);

	CHECK_EQ(list_destroy(list), 0);
}

static void test_remove_while_traversing()
{
	int values[] = { 1, 2, 3, 4, 5, 6 };
	t_list * list = list_create();
	for (int i = 0; i < 6; i++)
		list_append_data(list, &values[i]);

	/* removing the current element must not break the traversal */
	t_elem * curr;
	int visited = 0;
	LIST_TRAVERSE(list, curr)
	{
		int * value = (int *)elem_get_data(curr);
		visited++;
		if (*value % 2 == 0)
			list_remove_elem(list, &curr);
	}
	CHECK_EQ(visited, 6);
	CHECK_EQ(list_get_length(list), 3);
	CHECK(list_get_data_by_pos(list, 0) == &values[0]);
	CHECK(list_get_data_by_pos(list, 1) == &values[2]);
	CHECK(list_get_data_by_pos(list, 2) == &values[4]);

	while ((curr = list_get_first(list)))
		list_remove_elem(list, &curr);
	list_destroy(list);
}

static void test_null_arguments()
{
	CHECK_EQ(list_get_length(NULL), 0);
	CHECK(list_destroy(NULL) < 0);
	CHECK(elem_get_data(NULL) == NULL);
	CHECK(elem_set_data(NULL, NULL) < 0);
}

int main()
{
	test_append_and_prepend();
	test_remove();
	test_remove_while_traversing();
	test_null_arguments();
	return pvpgn_test::test_result();
}
