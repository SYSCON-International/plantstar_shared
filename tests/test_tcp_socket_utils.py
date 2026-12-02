import socket
import struct
import threading

import pytest

from plantstar_shared.convert_object_to_bytes import convert_object_to_bytes
from plantstar_shared.errors import MessageReadTimeoutError, SocketConnectionError
from plantstar_shared.tcp_socket_utils import get_bytes_from_socket, get_object_from_socket, SIZE_OF_UNSIGNED_INT_FOR_HUSKY, SIZE_OF_UNSIGNED_INT_STRUCT

WAITING_TIMEOUT_IN_SECONDS = 0.05
SLOW_SENDER_DELAY_IN_SECONDS = WAITING_TIMEOUT_IN_SECONDS * 2
MESSAGE_TIMEOUT_IN_SECONDS = WAITING_TIMEOUT_IN_SECONDS * 10
MESSAGE_DICTIONARY = {"action_name": "get_input_signal_dictionaries", "event_unix_timestamp": 1_000.0, "raw_data_processor_return_value": []}
HUSKY_MESSAGE_BODY_BYTES = b"\x01\x02\x03\x04\x05\x06"


@pytest.fixture
def receiving_and_sending_socket_tuple():
    receiving_socket, sending_socket = socket.socketpair()
    receiving_socket.settimeout(WAITING_TIMEOUT_IN_SECONDS)

    yield receiving_socket, sending_socket

    receiving_socket.close()
    sending_socket.close()


def _get_framed_message_bytes(message_dictionary):
    message_bytes = convert_object_to_bytes(message_dictionary)
    return struct.pack(">I", len(message_bytes)) + message_bytes


def _get_husky_framed_message_bytes(message_body_bytes):
    size_including_prefix = len(message_body_bytes) + SIZE_OF_UNSIGNED_INT_FOR_HUSKY
    return struct.pack("<H", size_including_prefix) + message_body_bytes


def _send_in_two_parts(sending_socket, message_bytes, split_index):
    sending_socket.sendall(message_bytes[:split_index])
    remaining_bytes = message_bytes[split_index:]
    timer = threading.Timer(SLOW_SENDER_DELAY_IN_SECONDS, sending_socket.sendall, args=[remaining_bytes])
    timer.start()
    return timer


def _get_object(receiving_socket, **keyword_arguments):
    output_object, _size_of_object_in_bytes = get_object_from_socket(remote_socket=receiving_socket, **keyword_arguments)
    return output_object


def _get_husky_bytes(receiving_socket):
    message_bytes, _size = get_bytes_from_socket(
        remote_socket=receiving_socket, is_big_endian=False, number_of_bytes_for_size_prefix=SIZE_OF_UNSIGNED_INT_FOR_HUSKY, size_value_includes_size_prefix_bytes=True,
        size_value_should_be_included_in_final_message=True
    )
    return message_bytes


class TestGetObjectFromSocket:
    """A timeout before a message starts is an idle socket; a timeout or a bad size prefix partway through one is a broken stream that needs a reconnect."""

    def test_a_complete_message_is_returned(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        sending_socket.sendall(_get_framed_message_bytes(MESSAGE_DICTIONARY))

        assert _get_object(receiving_socket) == MESSAGE_DICTIONARY

    def test_an_idle_socket_times_out_without_consuming_anything(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple

        with pytest.raises(socket.timeout) as exception_info:
            _get_object(receiving_socket)

        assert not isinstance(exception_info.value, SocketConnectionError)
        sending_socket.sendall(_get_framed_message_bytes(MESSAGE_DICTIONARY))
        assert _get_object(receiving_socket) == MESSAGE_DICTIONARY

    def test_a_message_that_stops_partway_raises_a_message_read_timeout_error(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        framed_message_bytes = _get_framed_message_bytes(MESSAGE_DICTIONARY)
        sending_socket.sendall(framed_message_bytes[:len(framed_message_bytes) - 3])

        with pytest.raises(MessageReadTimeoutError):
            _get_object(receiving_socket)

    def test_a_message_read_timeout_error_is_a_socket_connection_error(self):
        assert issubclass(MessageReadTimeoutError, SocketConnectionError)

    def test_a_size_prefix_that_stops_partway_raises_a_message_read_timeout_error(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        sending_socket.sendall(b"\x00\x00")

        with pytest.raises(MessageReadTimeoutError):
            _get_object(receiving_socket)

    def test_a_size_prefix_that_arrives_in_two_parts_is_read_whole(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        timer = _send_in_two_parts(sending_socket, _get_framed_message_bytes(MESSAGE_DICTIONARY), split_index=2)

        output_object = _get_object(receiving_socket, message_timeout_in_seconds=MESSAGE_TIMEOUT_IN_SECONDS)

        timer.join()
        assert output_object == MESSAGE_DICTIONARY

    def test_a_slow_message_completes_within_the_message_timeout(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        framed_message_bytes = _get_framed_message_bytes(MESSAGE_DICTIONARY)
        timer = _send_in_two_parts(sending_socket, framed_message_bytes, split_index=len(framed_message_bytes) - 3)

        output_object = _get_object(receiving_socket, message_timeout_in_seconds=MESSAGE_TIMEOUT_IN_SECONDS)

        timer.join()
        assert output_object == MESSAGE_DICTIONARY

    def test_a_slow_message_without_a_message_timeout_raises_a_message_read_timeout_error(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        framed_message_bytes = _get_framed_message_bytes(MESSAGE_DICTIONARY)
        timer = _send_in_two_parts(sending_socket, framed_message_bytes, split_index=len(framed_message_bytes) - 3)

        with pytest.raises(MessageReadTimeoutError):
            _get_object(receiving_socket)

        timer.join()

    def test_the_waiting_timeout_is_restored_after_a_message(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        sending_socket.sendall(_get_framed_message_bytes(MESSAGE_DICTIONARY))

        _get_object(receiving_socket, message_timeout_in_seconds=MESSAGE_TIMEOUT_IN_SECONDS)

        assert receiving_socket.gettimeout() == WAITING_TIMEOUT_IN_SECONDS

    def test_the_waiting_timeout_is_restored_after_a_message_read_timeout_error(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        sending_socket.sendall(b"\x00\x00")

        with pytest.raises(MessageReadTimeoutError):
            _get_object(receiving_socket, message_timeout_in_seconds=WAITING_TIMEOUT_IN_SECONDS * 2)

        assert receiving_socket.gettimeout() == WAITING_TIMEOUT_IN_SECONDS

    def test_an_empty_size_prefix_raises_a_connection_error(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        sending_socket.sendall(struct.pack(">I", 0) + b"\x80")

        with pytest.raises(SocketConnectionError):
            _get_object(receiving_socket)

    def test_a_size_above_the_maximum_raises_a_connection_error(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        message_bytes = convert_object_to_bytes(MESSAGE_DICTIONARY)
        sending_socket.sendall(_get_framed_message_bytes(MESSAGE_DICTIONARY))

        with pytest.raises(SocketConnectionError):
            _get_object(receiving_socket, maximum_message_size_in_bytes=len(message_bytes) - 1)

    def test_a_size_at_the_maximum_is_returned(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        message_bytes = convert_object_to_bytes(MESSAGE_DICTIONARY)
        sending_socket.sendall(_get_framed_message_bytes(MESSAGE_DICTIONARY))

        assert _get_object(receiving_socket, maximum_message_size_in_bytes=len(message_bytes)) == MESSAGE_DICTIONARY

    def test_a_closed_sending_socket_raises_a_connection_error(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        sending_socket.close()

        with pytest.raises(SocketConnectionError):
            _get_object(receiving_socket)

    def test_a_known_size_is_read_with_the_number_of_bytes_to_read_keyword(self, receiving_and_sending_socket_tuple):
        # The APU reads the size prefix itself and then passes number_of_bytes_to_read to both functions, so that keyword must keep working.
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        sending_socket.sendall(_get_framed_message_bytes(MESSAGE_DICTIONARY))

        size_prefix_bytes, _number_of_bytes_read = get_bytes_from_socket(remote_socket=receiving_socket, number_of_bytes_to_read=SIZE_OF_UNSIGNED_INT_STRUCT)
        message_size_in_bytes = struct.unpack(">I", size_prefix_bytes)[0]
        output_object = _get_object(receiving_socket, number_of_bytes_to_read=message_size_in_bytes)

        assert output_object == MESSAGE_DICTIONARY


class TestGetBytesFromSocketWithTwoByteSizePrefix:
    """Husky and Euromap readers use a little-endian 2-byte prefix that counts itself; no maximum size is applied unless one is passed."""

    def test_a_complete_message_is_returned_with_its_size_prefix(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        husky_framed_message_bytes = _get_husky_framed_message_bytes(HUSKY_MESSAGE_BODY_BYTES)
        sending_socket.sendall(husky_framed_message_bytes)

        assert _get_husky_bytes(receiving_socket) == husky_framed_message_bytes

    def test_the_returned_size_excludes_the_size_prefix(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        sending_socket.sendall(_get_husky_framed_message_bytes(HUSKY_MESSAGE_BODY_BYTES))

        _message_bytes, size = get_bytes_from_socket(
            remote_socket=receiving_socket, is_big_endian=False, number_of_bytes_for_size_prefix=SIZE_OF_UNSIGNED_INT_FOR_HUSKY, size_value_includes_size_prefix_bytes=True
        )

        assert size == len(HUSKY_MESSAGE_BODY_BYTES)

    def test_a_size_prefix_that_arrives_in_two_parts_is_read_whole(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        receiving_socket.settimeout(MESSAGE_TIMEOUT_IN_SECONDS)
        husky_framed_message_bytes = _get_husky_framed_message_bytes(HUSKY_MESSAGE_BODY_BYTES)
        timer = _send_in_two_parts(sending_socket, husky_framed_message_bytes, split_index=1)

        message_bytes = _get_husky_bytes(receiving_socket)

        timer.join()
        assert message_bytes == husky_framed_message_bytes

    def test_a_message_that_stops_partway_raises_a_message_read_timeout_error(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        husky_framed_message_bytes = _get_husky_framed_message_bytes(HUSKY_MESSAGE_BODY_BYTES)
        sending_socket.sendall(husky_framed_message_bytes[:len(husky_framed_message_bytes) - 2])

        with pytest.raises(MessageReadTimeoutError):
            _get_husky_bytes(receiving_socket)

    def test_an_idle_socket_times_out(self, receiving_and_sending_socket_tuple):
        receiving_socket, _sending_socket = receiving_and_sending_socket_tuple

        with pytest.raises(socket.timeout) as exception_info:
            _get_husky_bytes(receiving_socket)

        assert not isinstance(exception_info.value, SocketConnectionError)

    @pytest.mark.parametrize("size_value", [0, 1, 2], ids=["zero", "smaller_than_the_prefix", "prefix_only"])
    def test_a_size_with_no_message_body_raises_a_connection_error(self, receiving_and_sending_socket_tuple, size_value):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        sending_socket.sendall(struct.pack("<H", size_value) + b"\x80")

        with pytest.raises(SocketConnectionError):
            _get_husky_bytes(receiving_socket)

    def test_the_largest_two_byte_size_is_not_capped_by_default(self, receiving_and_sending_socket_tuple):
        receiving_socket, sending_socket = receiving_and_sending_socket_tuple
        receiving_socket.settimeout(MESSAGE_TIMEOUT_IN_SECONDS)
        largest_message_body_bytes = b"\x00" * (0xFFFF - SIZE_OF_UNSIGNED_INT_FOR_HUSKY)
        husky_framed_message_bytes = _get_husky_framed_message_bytes(largest_message_body_bytes)
        sender_thread = threading.Thread(target=sending_socket.sendall, args=[husky_framed_message_bytes])
        sender_thread.start()

        message_bytes = _get_husky_bytes(receiving_socket)

        sender_thread.join()
        assert message_bytes == husky_framed_message_bytes
