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

#include "common/elist.h"

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

struct t_item
{
	int value;
	t_elist link;
};

static int digits(t_elist * head)
{
	int result = 0;
	t_elist * curr;
	elist_for_each(curr, head)
		result = result * 10 + elist_entry(curr, t_item, link)->value;
	return result;
}

int main()
{
	t_elist head;
	elist_init(&head);
	CHECK(elist_empty(&head));

	t_item one = { 1, { NULL, NULL } };
	t_item two = { 2, { NULL, NULL } };
	t_item three = { 3, { NULL, NULL } };

	/* elist_add puts the item first, elist_add_tail puts it last */
	elist_add_tail(&head, &two.link);
	elist_add_tail(&head, &three.link);
	elist_add(&head, &one.link);
	CHECK(!elist_empty(&head));
	CHECK_EQ(digits(&head), 123);

	int reversed = 0;
	t_elist * curr;
	elist_for_each_rev(curr, &head)
		reversed = reversed * 10 + elist_entry(curr, t_item, link)->value;
	CHECK_EQ(reversed, 321);

	elist_del(&two.link);
	CHECK_EQ(digits(&head), 13);

	/* the "safe" form allows deleting the current item */
	t_elist * save;
	elist_for_each_safe(curr, &head, save)
		elist_del(curr);
	CHECK(elist_empty(&head));

	return pvpgn_test::test_result();
}
