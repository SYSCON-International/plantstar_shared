# COPYRIGHT 2026, SYSCON International
# NO LICENSE FOR ANY OTHER USE

"""The contract PlantStar and QMS must hold identically for a push to succeed: how a request is signed, its routes, and the keys and values of its messages."""
import hashlib
import hmac

from django.core.signing import Signer

from plantstar_shared.SysconType import SysconType

# The signature travels in headers, since a signature inside the body could not cover the body
QMS_SIGNED_STRING_HEADER_NAME = "X-PlantStar-Signed-String"
QMS_SIGNER_TIMESTAMP_HEADER_NAME = "X-PlantStar-Signer-Timestamp"

# The one unsigned route: PlantStar has no token until QMS answers it, so the one-time connection code is its credential
QMS_CONNECT_ROUTE_PATH = "api/plantstar/connect"

# QMS starts a refused message's reason with this, and PlantStar abandons such a message on the first attempt instead of retrying it
QMS_REFUSED_REASON_PREFIX = "refused:"


def get_qms_unsigned_string(*, route_path, body_bytes):
    # A signature over the route alone would let a captured one carry any body, so the signed value pairs the route with the body's hash
    body_sha256_string = hashlib.sha256(body_bytes).hexdigest()

    return f"{route_path}:{body_sha256_string}"


def get_qms_signed_string(*, route_path, body_bytes, connection_token, signer_timestamp_string):
    unsigned_string = get_qms_unsigned_string(route_path=route_path, body_bytes=body_bytes)

    return Signer(key=connection_token, salt=signer_timestamp_string).sign(unsigned_string)


def get_qms_signed_string_is_valid(*, route_path, body_bytes, connection_token, signer_timestamp_string, signed_string):
    expected_signed_string = get_qms_signed_string(
        route_path=route_path, body_bytes=body_bytes, connection_token=connection_token, signer_timestamp_string=signer_timestamp_string
    )

    # Compared as bytes, since compare_digest refuses a str holding anything outside ASCII and a header can hold such characters
    return hmac.compare_digest(expected_signed_string.encode("utf-8"), signed_string.encode("utf-8"))


# The route path is the string the signature covers. Each tuple is (route_path, display_name, should_sign), as in api_types.py.
class QmsApiTypes(SysconType):
    MACHINES = ("api/plantstar/machines", "api/plantstar/machines", True)
    PRODUCTS = ("api/plantstar/products", "api/plantstar/products", True)
    PRODUCT_GROUPS = ("api/plantstar/product_groups", "api/plantstar/product_groups", True)
    JOBS = ("api/plantstar/jobs", "api/plantstar/jobs", True)
    SHIFTS = ("api/plantstar/shifts", "api/plantstar/shifts", True)
    JOB_EVENT_REASONS = ("api/plantstar/job_event_reasons", "api/plantstar/job_event_reasons", True)
    JOB_EVENTS = ("api/plantstar/job_events", "api/plantstar/job_events", True)
    USERS = ("api/plantstar/users", "api/plantstar/users", True)
    VERSION = ("api/plantstar/version", "api/plantstar/version", True)


class QmsMessageKeys(SysconType):
    CONTRACT_VERSION = "contract_version"
    MESSAGES = "messages"
    PLANTSTAR_ID = "plantstar_id"
    OPERATION = "operation"
    MODIFIED_AT = "modified_at"
    FIELDS = "fields"
    RESULTS = "results"
    STATUS = "status"
    REASON = "reason"


class QmsMessageOperations(SysconType):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"


class QmsMessageResultStatuses(SysconType):
    APPLIED = "applied"
    IGNORED = "ignored"
    FAILED = "failed"


class QmsSubscriptionStatuses(SysconType):
    CONNECTED = "connected"
    DISABLED = "disabled"


class QmsMachineFieldNames(SysconType):
    NAME = "name"
    UNIQUE_IDENTIFIER = "unique_identifier"
    IS_ENABLED = "is_enabled"


class QmsProductFieldNames(SysconType):
    NAME = "name"
    DESCRIPTION = "description"


class QmsProductGroupFieldNames(SysconType):
    NAME = "name"
    UNIQUE_IDENTIFIER = "unique_identifier"
    COMMENTS = "comments"
    PRODUCT_IDS = "product_ids"


class QmsJobFieldNames(SysconType):
    NAME = "name"
    UNIQUE_IDENTIFIER = "unique_identifier"
    PRODUCT_ID = "product_id"
    MACHINE_ID = "machine_id"
    START_DATETIME = "start_datetime"
    END_DATETIME = "end_datetime"
    ESTIMATED_END_DATETIME = "estimated_end_datetime"


class QmsShiftFieldNames(SysconType):
    NAME = "name"
    MACHINE_ID = "machine_id"
    DATETIME_RANGE = "datetime_range"


class QmsJobEventReasonFieldNames(SysconType):
    NAME = "name"
    REASON_TYPE = "reason_type"
    COMMENTS = "comments"


class QmsJobEventFieldNames(SysconType):
    MACHINE_ID = "machine_id"
    JOB_ID = "job_id"
    EVENT_TYPE = "event_type"
    REASON_NAME = "reason_name"
    START_EVENT_DATETIME = "start_event_datetime"
    END_EVENT_DATETIME = "end_event_datetime"
    HAS_BEEN_OVERWRITTEN = "has_been_overwritten"


class QmsUserFieldNames(SysconType):
    USERNAME = "username"
    FIRST_NAME = "first_name"
    LAST_NAME = "last_name"
    EMAIL = "email"
    IS_ACTIVE = "is_active"
    IS_ADMIN = "is_admin"
    IS_OPERATOR = "is_operator"


class QmsConnectRequestKeys(SysconType):
    CONNECTION_CODE = "connection_code"
    CONTRACT_VERSION = "contract_version"
    PLANTSTAR_URL = "plantstar_url"
    PLANTSTAR_VERSION = "plantstar_version"
    TIME_ZONE = "time_zone"
    PLANT_IDENTIFIER = "plant_identifier"


class QmsConnectReplyKeys(SysconType):
    CONNECTION_TOKEN = "connection_token"
    CONTRACT_VERSION = "contract_version"
    QMS_URL = "qms_url"
    QMS_VERSION = "qms_version"
    PLANT_NAME = "plant_name"
    STATUS = "status"


class QmsVersionKeys(SysconType):
    PLANTSTAR_VERSION = "plantstar_version"
    SUBSCRIPTION_STATUS = "subscription_status"
    TIME_ZONE = "time_zone"
    PLANT_IDENTIFIER = "plant_identifier"
