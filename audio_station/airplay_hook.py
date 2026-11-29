"""Notifie le lecteur lorsqu’une session Shairport prend ou libère la sortie."""
import socket
import sys


def main():
    endpoint, generation, event = sys.argv[1:]
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(6)
        connection.connect(endpoint)
        connection.sendall(f"{generation} {event}\n".encode("ascii"))
        connection.recv(1)


if __name__ == "__main__":
    main()
