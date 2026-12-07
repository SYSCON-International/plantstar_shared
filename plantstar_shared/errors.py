class InvalidApiRequest(Exception):
    pass


class SocketConnectionError(Exception):
    pass


class MessageReadTimeoutError(SocketConnectionError):
    """A socket timed out after part of a message was read, so the stream is no longer aligned to a message boundary."""


class MessageSendTimeoutError(SocketConnectionError):
    """A socket timed out after part of a message was sent, so the receiver's stream is no longer aligned to a message boundary."""



class SysconProgrammingError(Exception):
    pass

    @staticmethod
    def get_invalid_type_error(the_type, invalid_type_supplied):
        return SysconProgrammingError(f"Invalid \"{the_type.__name__}\" type: \"{invalid_type_supplied}\"")
