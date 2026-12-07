import socket
import struct

from plantstar_shared.convert_bytes_to_object import convert_bytes_to_object
from plantstar_shared.convert_object_to_bytes import convert_object_to_bytes
from plantstar_shared.errors import MessageReadTimeoutError, MessageSendTimeoutError, SocketConnectionError, SysconProgrammingError

SIZE_OF_UNSIGNED_INT_FOR_HUSKY = 2  # size of the integer value that precedes data coming from Husky OIs
SIZE_OF_UNSIGNED_INT_STRUCT = 4  # size of the integer value that precedes data coming from most sockets (DeviceController, DCM, etc)


class _MessageReader:
    """Reads one message; a timeout before its first byte is re-raised as socket.timeout, and one after it as MessageReadTimeoutError."""

    def __init__(self, *, remote_socket, message_timeout_in_seconds=None):
        self.remote_socket = remote_socket
        self.message_timeout_in_seconds = message_timeout_in_seconds
        self.waiting_timeout = remote_socket.gettimeout()
        self.has_started_message = False
        self.has_changed_timeout = False

    def receive_exact_number_of_bytes(self, number_of_bytes):
        packets = []
        bytes_received = 0

        while bytes_received < number_of_bytes:
            buffer_size = number_of_bytes - bytes_received

            try:
                packet = self.remote_socket.recv(buffer_size)
            except socket.timeout:
                if not self.has_started_message:
                    raise

                raise MessageReadTimeoutError(f"Timed out with {bytes_received} of {number_of_bytes} bytes read partway through a message")

            if not packet:
                raise SocketConnectionError

            if not self.has_started_message:
                self._start_message()

            packets.append(packet)
            bytes_received = bytes_received + len(packet)

        return b''.join(packets)

    def _start_message(self):
        self.has_started_message = True

        if self.message_timeout_in_seconds is not None:
            self.remote_socket.settimeout(self.message_timeout_in_seconds)
            self.has_changed_timeout = True

    def restore_waiting_timeout(self):
        if self.has_changed_timeout:
            self.remote_socket.settimeout(self.waiting_timeout)


def read_size_value_from_socket(
    *, remote_socket, is_big_endian, number_of_bytes_for_size_prefix, size_value_includes_size_prefix_bytes=False, message_reader=None
):
    if not message_reader:
        message_reader = _MessageReader(remote_socket=remote_socket)

    if number_of_bytes_for_size_prefix not in (SIZE_OF_UNSIGNED_INT_FOR_HUSKY, SIZE_OF_UNSIGNED_INT_STRUCT):
        raise SysconProgrammingError("A size prefix was set to something other than 2 or 4")

    size_bytes = message_reader.receive_exact_number_of_bytes(number_of_bytes_for_size_prefix)
    byte_order = "big" if is_big_endian else "little"
    size_for_message = int.from_bytes(size_bytes, byte_order)

    if size_value_includes_size_prefix_bytes:
        size_for_message = size_for_message - number_of_bytes_for_size_prefix

    return size_for_message, size_bytes


# A timeout before a message's first byte raises socket.timeout, so callers can keep polling an idle socket. A timeout after it raises MessageReadTimeoutError
#     (a SocketConnectionError), because the rest of the message is still on the socket and the stream must be reconnected.
def get_bytes_from_socket(
    *, remote_socket, number_of_bytes_to_read=None, is_big_endian=True, number_of_bytes_for_size_prefix=0, size_value_includes_size_prefix_bytes=False,
    size_value_should_be_included_in_final_message=False, message_timeout_in_seconds=None, maximum_message_size_in_bytes=None
):
    """Obtains a number of bytes from a provided socket, with options for different configurations and situations.
    Returns byte sequence, and the size value that was obtained from the prefix bytes.

    Keywords / Example Configurations:
        remote_socket -- the connection that bytes will be read from

        number_of_bytes_to_read -- the number of bytes to read on the socket, if this is known, this is the only optional parameter needed (default: 0)

        is_big_endian -- bool: what format string should be used for unpacking the size value (default: True)

        number_of_bytes_for_size_prefix -- the number of bytes to read to determine the total size of the message to pass (default: 0)

        size_value_includes_size_prefix_bytes -- bool: if size value includes the size_prefix_bytes based on the systems implementation

        size_value_should_be_included_in_final_message  -- bool: if size value should be prepended to the byte sequence, likely only Husky logic wants this (default: False)

        message_timeout_in_seconds -- the socket timeout used after the first byte of the message is read; the original timeout is restored afterward (default: None, unchanged)

        maximum_message_size_in_bytes -- a message size above this raises SocketConnectionError, since it was likely read from the middle of a message (default: None, no limit)

        -----

        get_bytes_from_socket(remote_socket=conn, number_of_bytes_to_read=100) - likely would not be called directly, in most cases

        get_bytes_from_socket(remote_socket=conn, is_big_endian=True, number_of_bytes_for_size_prefix=4) - reads 4 bytes to get the size, then reads that amount (DCM socket, etc)

        get_bytes_from_socket(remote_socket=conn, is_big_endian=False, number_of_bytes_for_size_prefix=2, should_remove_prefix_size_from_read=True) - reads 2 bytes to get the size,
        then reads that calculated amount minus 2 (Husky socket, etc)

    """

    has_no_read_size = not number_of_bytes_to_read and not number_of_bytes_for_size_prefix

    if has_no_read_size:
        raise SysconProgrammingError("get_bytes_from_socket was called with no parameters for number_of_bytes_to_read or number_of_bytes_for_size_prefix")

    message_reader = _MessageReader(remote_socket=remote_socket, message_timeout_in_seconds=message_timeout_in_seconds)
    packets = []

    try:
        if not number_of_bytes_to_read:
            number_of_bytes_to_read, size_bytes = read_size_value_from_socket(
                remote_socket=remote_socket, is_big_endian=is_big_endian, number_of_bytes_for_size_prefix=number_of_bytes_for_size_prefix,
                size_value_includes_size_prefix_bytes=size_value_includes_size_prefix_bytes, message_reader=message_reader
            )

            if number_of_bytes_to_read <= 0:
                raise SocketConnectionError(f"Read an invalid message size of {number_of_bytes_to_read} bytes")

            if size_value_should_be_included_in_final_message:
                packets.append(size_bytes)

        message_is_too_large = maximum_message_size_in_bytes is not None and number_of_bytes_to_read > maximum_message_size_in_bytes

        if message_is_too_large:
            raise SocketConnectionError(f"Read a message size of {number_of_bytes_to_read} bytes, above the maximum of {maximum_message_size_in_bytes} bytes")

        message_bytes = message_reader.receive_exact_number_of_bytes(number_of_bytes_to_read)
    finally:
        message_reader.restore_waiting_timeout()

    packets.append(message_bytes)
    data = b''.join(packets)
    return data, number_of_bytes_to_read


def send_message_on_socket(*, remote_socket, dumpsable_object, message_timeout_in_seconds=None):
    message_encoded_as_bytes = convert_object_to_bytes(dumpsable_object)
    send_encoded_message_on_socket(remote_socket=remote_socket, encoded_message=message_encoded_as_bytes, message_timeout_in_seconds=message_timeout_in_seconds)


# A timeout before any byte is sent raises socket.timeout, so the caller can retry the same message on the same connection. A timeout after it raises
#     MessageSendTimeoutError (a SocketConnectionError), because the receiver now holds part of a message and the stream must be reconnected.
def send_encoded_message_on_socket(*, remote_socket, encoded_message, message_timeout_in_seconds=None):
    encoded_message_with_size = struct.pack('>I', len(encoded_message)) + encoded_message
    message_size = len(encoded_message_with_size)
    waiting_timeout = remote_socket.gettimeout()
    has_changed_timeout = False
    bytes_sent = 0

    try:
        while bytes_sent < message_size:
            try:
                bytes_sent += remote_socket.send(encoded_message_with_size[bytes_sent:])
            except socket.timeout:
                if not bytes_sent:
                    raise

                raise MessageSendTimeoutError(f"Timed out with {bytes_sent} of {message_size} bytes sent partway through a message")

            should_change_timeout = message_timeout_in_seconds is not None and not has_changed_timeout

            if should_change_timeout:
                remote_socket.settimeout(message_timeout_in_seconds)
                has_changed_timeout = True
    finally:
        if has_changed_timeout:
            remote_socket.settimeout(waiting_timeout)


def get_object_from_socket(
    *, remote_socket, number_of_bytes_to_read=None, is_big_endian=True, number_of_bytes_for_size_prefix=SIZE_OF_UNSIGNED_INT_STRUCT,
    size_value_includes_size_prefix_bytes=False, message_timeout_in_seconds=None, maximum_message_size_in_bytes=None
):
    """Function that is used between the APU and DCM to send dictionaries. Returns a tuple of the object and its size in bytes."""
    object_from_interface_as_bytes, size_of_object_in_bytes = get_bytes_from_socket(
        remote_socket=remote_socket, number_of_bytes_to_read=number_of_bytes_to_read, is_big_endian=is_big_endian, number_of_bytes_for_size_prefix=number_of_bytes_for_size_prefix,
        size_value_includes_size_prefix_bytes=size_value_includes_size_prefix_bytes, message_timeout_in_seconds=message_timeout_in_seconds,
        maximum_message_size_in_bytes=maximum_message_size_in_bytes
    )

    if not object_from_interface_as_bytes:
        raise SocketConnectionError

    object_from_interface = convert_bytes_to_object(object_from_interface_as_bytes)
    return object_from_interface, size_of_object_in_bytes
