"""Owner-process delivery coordinator. Not an agent API or a network transport."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re

from sportsedge.control_center import RunRegistry
from sportsedge.control_center_pipeline import IntakeError, _pack, prepare_owner_card


@dataclass(frozen=True)
class OwnerRoute:
    account_user_id: str
    room_id: str

    def __post_init__(self):
        if not all(_identifier(v) for v in (self.account_user_id, self.room_id)):
            raise ValueError("OWNER_ROUTE_INVALID")


def _identifier(v):
    return isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_.:~-]{1,256}", v) is not None


def deliver_owner_card(registry: RunRegistry, run_id: str, root: Path, *,
                       configured_owner: OwnerRoute, verified_private_context: OwnerRoute,
                       upload, send, _final_pins=None) -> dict:
    """Call only inside an authorized owner adapter, never from a command payload.

    The adapter resolves the configured owner and current private context from
    trusted channel metadata, uploads to that owner's private file store, and
    returns a send-acceptance id only after the channel accepts the attachment.
    A nonfinal claim never auto-retries an external effect. The operator must
    reconcile unknown results with the provider in that exact owner room.
    """
    if not isinstance(configured_owner, OwnerRoute) or configured_owner != verified_private_context:
        return {"status": "OWNER_ROUTE_DENIED"}
    try:
        card = prepare_owner_card(registry, run_id, root)
    except IntakeError:
        return {"status": "CARD_NOT_READY"}
    if _final_pins is not None and _final_pins != (card.receipt_sha256, card.card_sha256):
        return {"status": "FINAL_CARD_PIN_MISMATCH"}
    key = sha256(_pack([card.run_id, card.receipt_sha256, configured_owner.account_user_id,
                        configured_owner.room_id])).hexdigest()
    with registry._transaction() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS owner_card_deliveries (
            delivery_key TEXT PRIMARY KEY,
            state TEXT NOT NULL CHECK(state IN ('UPLOADING','SENDING','ACCEPTED','BLOCKED')),
            library_id TEXT, message_id TEXT
        )""")
        inserted = con.execute(
            "INSERT OR IGNORE INTO owner_card_deliveries VALUES (?, 'UPLOADING', NULL, NULL)",
            (key,)).rowcount
        if not inserted:
            row = con.execute(
                "SELECT * FROM owner_card_deliveries WHERE delivery_key=?", (key,)).fetchone()
            if row["state"] == "ACCEPTED":
                return {"status": "DELIVERY_ACCEPTED", "message_id": row["message_id"]}
            if row["state"] == "BLOCKED":
                return {"status": "CARD_CHANGED_BEFORE_SEND"}
            return {"status": "DELIVERY_UNCERTAIN"}

    try:
        library_id = upload(card)
    except Exception:
        return {"status": "DELIVERY_UNCERTAIN"}
    if not _identifier(library_id):
        return {"status": "DELIVERY_UNCERTAIN"}

    # Keep the privately uploaded object, but withhold delivery if the registry
    # or accepted artifact has drifted. Do not silently submit a newer card.
    try:
        current = prepare_owner_card(registry, run_id, root)
        ready = (current.receipt_sha256, current.card_sha256) == (card.receipt_sha256, card.card_sha256)
    except IntakeError:
        ready = False
    with registry._transaction() as con:
        advanced = con.execute(
            "UPDATE owner_card_deliveries SET state=?, library_id=? WHERE delivery_key=? AND state='UPLOADING'",
            ("SENDING" if ready else "BLOCKED", library_id, key)).rowcount
    if advanced != 1:
        return {"status": "DELIVERY_UNCERTAIN"}
    if not ready:
        return {"status": "CARD_CHANGED_BEFORE_SEND"}

    try:
        message_id = send(configured_owner, library_id)
    except Exception:
        return {"status": "DELIVERY_UNCERTAIN"}
    if not _identifier(message_id):
        return {"status": "DELIVERY_UNCERTAIN"}
    with registry._transaction() as con:
        advanced = con.execute(
            "UPDATE owner_card_deliveries SET state='ACCEPTED', message_id=? WHERE delivery_key=? AND state='SENDING'",
            (message_id, key)).rowcount
    if advanced != 1:
        return {"status": "DELIVERY_UNCERTAIN"}
    return {"status": "DELIVERY_ACCEPTED", "message_id": message_id}


def deliver_final_owner_card(registry: RunRegistry, run_id: str, root: Path, *,
                             expected_receipt_sha256: str, expected_card_sha256: str,
                             configured_owner: OwnerRoute, verified_private_context: OwnerRoute,
                             upload, send) -> dict:
    """Deliver a run-of-record explicitly selected by a trusted owner adapter.

    A capture hash, chat summary, or a caller-provided claim of finality is not
    a replacement for these two accepted output pins. Does not select a run or
    override source, model, review, or release gates.
    """
    pins = (expected_receipt_sha256, expected_card_sha256)
    if not all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in pins):
        return {"status": "FINAL_CARD_PIN_MISMATCH"}
    return deliver_owner_card(registry, run_id, root,
                              configured_owner=configured_owner,
                              verified_private_context=verified_private_context,
                              upload=upload, send=send, _final_pins=pins)
