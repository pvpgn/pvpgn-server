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

#include "common/addr.h"
#include "common/list.h"
#include <cstring>

#include "testutil.h"

#include "common/setup_after.h"

using namespace pvpgn;

static void test_number_formatting()
{
	CHECK_STR_EQ(addr_num_to_addr_str(0x01020304, 6112), "1.2.3.4:6112");
	CHECK_STR_EQ(addr_num_to_ip_str(0xc0a80001), "192.168.0.1");
	CHECK_STR_EQ(addr_num_to_ip_str(0), "0.0.0.0");
	CHECK_STR_EQ(addr_num_to_addr_str(0xffffffff, 65535), "255.255.255.255:65535");
}

static void test_addr()
{
	char buf[64];

	t_addr * addr = addr_create_num(0x7f000001, 6112);
	CHECK(addr != NULL);
	CHECK_EQ(addr_get_ip(addr), 0x7f000001);
	CHECK_EQ(addr_get_port(addr), 6112);
	CHECK_STR_EQ(addr_get_addr_str(addr, buf, sizeof(buf)), "127.0.0.1:6112");
	CHECK_EQ(addr_destroy(addr), 0);

	addr = addr_create_str("10.1.2.3:4000", 0, 6112);
	CHECK(addr != NULL);
	if (addr)
	{
		CHECK_EQ(addr_get_ip(addr), 0x0a010203);
		CHECK_EQ(addr_get_port(addr), 4000);
		CHECK_STR_EQ(addr_get_addr_str(addr, buf, sizeof(buf)), "10.1.2.3:4000");
		addr_destroy(addr);
	}

	/* no port: the default port is used */
	addr = addr_create_str("10.1.2.3", 0, 6112);
	CHECK(addr != NULL);
	if (addr)
	{
		CHECK_EQ(addr_get_ip(addr), 0x0a010203);
		CHECK_EQ(addr_get_port(addr), 6112);
		addr_destroy(addr);
	}

	/* no host: the default address is used */
	addr = addr_create_str(":4000", 0xc0a80001, 6112);
	CHECK(addr != NULL);
	if (addr)
	{
		CHECK_EQ(addr_get_ip(addr), 0xc0a80001);
		CHECK_EQ(addr_get_port(addr), 4000);
		addr_destroy(addr);
	}

	CHECK(addr_create_str(NULL, 0, 6112) == NULL);
	CHECK(addr_create_str("10.1.2.3:99999", 0, 6112) == NULL);
	CHECK(addr_destroy(NULL) < 0);
}

static void test_netaddr()
{
	char buf[64];

	/* mask given as a bit count */
	t_netaddr * net = netaddr_create_str("192.168.0.0/16");
	CHECK(net != NULL);
	if (net)
	{
		CHECK_EQ(netaddr_contains_addr_num(net, 0xc0a80001), 1);
		CHECK_EQ(netaddr_contains_addr_num(net, 0xc0a8ffff), 1);
		CHECK_EQ(netaddr_contains_addr_num(net, 0xc0a90001), 0);
		CHECK_STR_EQ(netaddr_get_addr_str(net, buf, sizeof(buf)), "192.168.0.0/0xffff0000");
		netaddr_destroy(net);
	}

	/* mask given as a dotted quad; host bits in the address are dropped */
	net = netaddr_create_str("10.1.2.3/255.255.255.0");
	CHECK(net != NULL);
	if (net)
	{
		CHECK_EQ(netaddr_contains_addr_num(net, 0x0a0102fe), 1);
		CHECK_EQ(netaddr_contains_addr_num(net, 0x0a010301), 0);
		netaddr_destroy(net);
	}

	net = netaddr_create_str("1.2.3.4/32");
	CHECK(net != NULL);
	if (net)
	{
		CHECK_EQ(netaddr_contains_addr_num(net, 0x01020304), 1);
		CHECK_EQ(netaddr_contains_addr_num(net, 0x01020305), 0);
		netaddr_destroy(net);
	}

	net = netaddr_create_str("192.168.77.1/1");
	CHECK(net != NULL);
	if (net)
	{
		CHECK_EQ(netaddr_contains_addr_num(net, 0x80000001), 1);
		CHECK_EQ(netaddr_contains_addr_num(net, 0x7fffffff), 0);
		netaddr_destroy(net);
	}

	net = netaddr_create_str("0.0.0.0/0");
	CHECK(net != NULL);
	if (net)
	{
		CHECK_EQ(netaddr_contains_addr_num(net, 0x01020304), 1);
		netaddr_destroy(net);
	}

	/* a mask is required */
	CHECK(netaddr_create_str("192.168.0.0") == NULL);
	CHECK(netaddr_create_str("192.168.0.0/33") == NULL);
	CHECK(netaddr_create_str(NULL) == NULL);
	CHECK(netaddr_contains_addr_num(NULL, 0) < 0);
}

static void test_addrlist()
{
	t_addrlist * list = addrlist_create("10.0.0.1:1000,10.0.0.2,:3000", 0x7f000001, 6112);
	CHECK(list != NULL);
	if (!list)
		return;
	CHECK_EQ(addrlist_get_length(list), 3);

	t_addr * addr = (t_addr *)list_get_data_by_pos(list, 0);
	CHECK_EQ(addr_get_ip(addr), 0x0a000001);
	CHECK_EQ(addr_get_port(addr), 1000);
	addr = (t_addr *)list_get_data_by_pos(list, 1);
	CHECK_EQ(addr_get_ip(addr), 0x0a000002);
	CHECK_EQ(addr_get_port(addr), 6112);
	addr = (t_addr *)list_get_data_by_pos(list, 2);
	CHECK_EQ(addr_get_ip(addr), 0x7f000001);
	CHECK_EQ(addr_get_port(addr), 3000);

	CHECK_EQ(addrlist_append(list, "10.0.0.4:4000", 0, 6112), 0);
	CHECK_EQ(addrlist_get_length(list), 4);

	CHECK_EQ(addrlist_destroy(list), 0);
	CHECK(addrlist_create(NULL, 0, 6112) == NULL);
}

int main()
{
	test_number_formatting();
	test_addr();
	test_netaddr();
	test_addrlist();
	return pvpgn_test::test_result();
}
