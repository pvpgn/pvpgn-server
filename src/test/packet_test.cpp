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

#include "common/packet.h"
#include <cstring>
#include "common/bn_type.h"
#include "common/queue.h"

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

static void test_bnet_header()
{
	t_packet * packet = packet_create(packet_class_bnet);
	CHECK(packet != NULL);
	CHECK_EQ(packet_get_class(packet), packet_class_bnet);
	CHECK_EQ(packet_get_header_size(packet), 4);

	CHECK_EQ(packet_set_size(packet, 4), 0);
	CHECK_EQ(packet_set_type(packet, 0xff50), 0);
	CHECK_EQ(packet_get_size(packet), 4);
	CHECK_EQ(packet_get_type(packet), 0xff50);

	/* on the wire the type and the size are both 16 bit little-endian, so
	 * type 0xff50 is sent as the id byte 0x50 followed by 0xff */
	const unsigned char * raw = (const unsigned char *)packet_get_raw_data_const(packet, 0);
	CHECK_EQ(raw[0], 0x50);
	CHECK_EQ(raw[1], 0xff);
	CHECK_EQ(raw[2], 0x04);
	CHECK_EQ(raw[3], 0x00);

	packet_del_ref(packet);
}

static void test_append_and_read()
{
	t_packet * packet = packet_create(packet_class_bnet);
	packet_set_size(packet, 4);
	packet_set_type(packet, 0xff0e);

	bn_int number;
	bn_int_set(&number, 0x11223344);
	/* the append functions return the number of bytes added */
	CHECK_EQ(packet_append_data(packet, &number, 4), 4);
	CHECK_EQ(packet_get_size(packet), 8);

	/* append_string includes the terminator, append_ntstring does not */
	CHECK_EQ(packet_append_string(packet, "name"), 5);
	CHECK_EQ(packet_get_size(packet), 13);
	CHECK_EQ(packet_append_ntstring(packet, "xy"), 2);
	CHECK_EQ(packet_get_size(packet), 15);

	/* the size in the header follows along */
	const unsigned char * raw = (const unsigned char *)packet_get_raw_data_const(packet, 0);
	CHECK_EQ(raw[2], 15);
	CHECK_EQ(raw[4], 0x44);
	CHECK_EQ(raw[7], 0x11);

	const void * data = packet_get_data_const(packet, 4, 4);
	CHECK(data != NULL);
	if (data)
		CHECK_EQ(std::memcmp(data, &number, 4), 0);

	CHECK_STR_EQ(packet_get_str_const(packet, 8, 32), "name");
	/* a string longer than the allowed length is refused */
	CHECK(packet_get_str_const(packet, 8, 3) == NULL);
	/* "xy" has no terminator inside the packet */
	CHECK(packet_get_str_const(packet, 13, 32) == NULL);

	/* reads past the end are refused */
	CHECK(packet_get_data_const(packet, 12, 4) == NULL);
	CHECK(packet_get_data_const(packet, 15, 1) == NULL);
	CHECK(packet_get_raw_data_const(packet, 15) == NULL);
	CHECK(packet_get_str_const(packet, 15, 32) == NULL);

	packet_del_ref(packet);
}

static void test_size_limit()
{
	t_packet * packet = packet_create(packet_class_bnet);
	packet_set_size(packet, 4);
	packet_set_type(packet, 0xff0e);

	char block[1000];
	std::memset(block, 'a', sizeof(block));
	CHECK_EQ(packet_append_data(packet, block, sizeof(block)), 1000);
	CHECK_EQ(packet_append_data(packet, block, sizeof(block)), 1000);
	CHECK_EQ(packet_append_data(packet, block, sizeof(block)), 1000);
	CHECK_EQ(packet_get_size(packet), 3004);

	/* 3072 bytes is the limit: an append that would pass it is cut short
	 * and returns how much actually fitted */
	CHECK_EQ(packet_append_data(packet, block, 100), 68);
	CHECK_EQ(packet_get_size(packet), 3072);
	/* once full, nothing more goes in */
	CHECK(packet_append_data(packet, block, 1) < 0);
	CHECK_EQ(packet_get_size(packet), 3072);
	CHECK(packet_set_size(packet, 3073) < 0);

	packet_del_ref(packet);
}

static void test_raw_and_duplicate()
{
	/* raw packets have no header */
	t_packet * raw = packet_create(packet_class_raw);
	CHECK_EQ(packet_get_header_size(raw), 0);
	CHECK_EQ(packet_get_size(raw), 0);
	CHECK_EQ(packet_append_ntstring(raw, "hello"), 5);
	CHECK_EQ(packet_get_size(raw), 5);

	t_packet * copy = packet_duplicate(raw);
	CHECK(copy != NULL);
	CHECK(copy != raw);
	if (copy)
	{
		CHECK_EQ(packet_get_class(copy), packet_class_raw);
		CHECK_EQ(packet_get_size(copy), 5);
		CHECK_EQ(std::memcmp(packet_get_raw_data_const(copy, 0), "hello", 5), 0);
		packet_del_ref(copy);
	}

	packet_set_flags(raw, 7);
	CHECK_EQ(packet_get_flags(raw), 7);
	packet_del_ref(raw);

	CHECK(packet_create(packet_class_none) == NULL);
}

static void test_queue()
{
	t_queue * queue = NULL;
	CHECK_EQ(queue_get_length((t_queue const * const *)&queue), 0);
	CHECK(queue_pull_packet(&queue) == NULL);

	/* enough packets to make the ring grow and wrap around */
	t_packet * packets[40];
	for (int i = 0; i < 40; i++)
	{
		packets[i] = packet_create(packet_class_raw);
		queue_push_packet(&queue, packets[i]);
		/* the queue holds its own reference */
		packet_del_ref(packets[i]);
	}
	CHECK_EQ(queue_get_length((t_queue const * const *)&queue), 40);
	CHECK(queue_peek_packet((t_queue const * const *)&queue) == packets[0]);

	/* first in, first out */
	for (int i = 0; i < 20; i++)
	{
		t_packet * pulled = queue_pull_packet(&queue);
		CHECK(pulled == packets[i]);
		packet_del_ref(pulled);
	}
	CHECK_EQ(queue_get_length((t_queue const * const *)&queue), 20);

	t_packet * extra = packet_create(packet_class_raw);
	queue_push_packet(&queue, extra);
	packet_del_ref(extra);
	CHECK(queue_peek_packet((t_queue const * const *)&queue) == packets[20]);

	queue_clear(&queue);
	CHECK_EQ(queue_get_length((t_queue const * const *)&queue), 0);
	CHECK(queue_pull_packet(&queue) == NULL);
}

int main()
{
	test_bnet_header();
	test_append_and_read();
	test_size_limit();
	test_raw_and_duplicate();
	test_queue();
	return pvpgn_test::test_result();
}
