# A full workshop blocks bookings elsewhere

A booking succeeds in one workshop. A different workshop with available seats then returns FULL for a new attendee. Repair the SQLite storage module. Capacity and attendee uniqueness apply per workshop. Reusing an idempotency key must retain the existing replay and conflict semantics. Preserve the public function signatures and existing databases.

The starting package is in repo/. Use Python 3.11 or later. You can run the public smoke check with `python smoke.py` inside that directory. Submit a unified patch to seatclaim/db.py.
