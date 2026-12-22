"""Task statuses and the sets the ledger and the groups decide with"""
from __future__ import annotations

STATUS_TODO = "todo"
STATUS_CLAIMED = "claimed"
STATUS_RUNNING = "running"
STATUS_REPORTED = "reported"
STATUS_VERIFIED = "verified"
STATUS_FAILED = "failed"
STATUS_INTERRUPTED = "interrupted"
STATUS_CANCELLED = "cancelled"
# The worker handed in a design and waits for the lead: approve or return
STATUS_DESIGNED = "designed"
# Cut into parts; dependants wait for every part
STATUS_SPLIT = "split"
# How close-task ends a task
CLOSED_DONE = "done"
CLOSED_AS = (CLOSED_DONE, "superseded", "cancelled")
# A worker holds the task: its files count as in use and its lease can expire
ACTIVE_STATUSES = (STATUS_CLAIMED, STATUS_RUNNING)
# A worker has the task, working or waiting for the lead: files stay in use, close and stop count it
HELD_STATUSES = (STATUS_CLAIMED, STATUS_RUNNING, STATUS_DESIGNED)
# A worker can take these over (failed only while retries remain)
CLAIMABLE_STATUSES = (STATUS_TODO, STATUS_INTERRUPTED, STATUS_FAILED)
# A failed or lost task counts its attempts against the retry cap (a lost worker is lost for good: no endless re-dispatch)
ATTEMPT_COUNTED_STATUSES = (STATUS_FAILED, STATUS_INTERRUPTED)
# Failing is possible while the work is held, and after a report the lead rejects
FAILABLE_STATUSES = (STATUS_CLAIMED, STATUS_RUNNING, STATUS_DESIGNED, STATUS_REPORTED)
# Interrupting also covers finished work sent back (a merge conflict after verify)
INTERRUPTIBLE_STATUSES = (STATUS_CLAIMED, STATUS_RUNNING, STATUS_DESIGNED, STATUS_REPORTED, STATUS_VERIFIED)
