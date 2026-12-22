import select
import socket

EMULATOR_PORTS = (21324, 21325)
RELAY_PORT_OFFSET = 10_000
MAX_PACKET_SIZE = 65_535


def relay_emulator_ports():
    upstream_by_public = {}
    for emulator_port in EMULATOR_PORTS:
        public_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        public_socket.bind(("0.0.0.0", emulator_port + RELAY_PORT_OFFSET))
        upstream_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        upstream_socket.connect(("127.0.0.1", emulator_port))
        upstream_by_public[public_socket] = upstream_socket

    public_by_upstream = {upstream: public for public, upstream in upstream_by_public.items()}
    client_address_by_public: dict[socket.socket, tuple[str, int]] = {}
    while True:
        readable, _, _ = select.select([*upstream_by_public, *public_by_upstream], [], [])
        for ready_socket in readable:
            packet, sender = ready_socket.recvfrom(MAX_PACKET_SIZE)
            if ready_socket in upstream_by_public:
                client_address_by_public[ready_socket] = sender
                upstream_by_public[ready_socket].send(packet)
            elif client_address := client_address_by_public.get(public_by_upstream[ready_socket]):
                public_by_upstream[ready_socket].sendto(packet, client_address)


if __name__ == "__main__":
    relay_emulator_ports()
