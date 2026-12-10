#!/usr/bin/env python3
"""Tests for the MahsaNet client and the donation jobs (app/mahsanet.py, app/donate.py).

Standard library only. They run against mahsanet_stub.py, a local HTTP stand-in for
MahsaNet's API, and a fake of the reconcile that edits a temporary state the way the real
one does; nothing touches the network or a real key.

    python3 -I moav/admin/tests/test_mahsanet.py
"""

import io
import json
import logging
import os
import shutil
import socket
import stat
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
TMP = tempfile.mkdtemp(prefix="moav-test-")
os.environ["STATE_DIR"] = TMP
os.environ["_DAPPNODE_GLOBAL_PUBLIC_IP"] = "203.0.113.7"
os.environ.pop("MAHSANET_API_URL", None)
sys.path[:0] = [str(HERE), str(HERE.parent / "app")]

import donate  # noqa: E402
import mahsanet  # noqa: E402
import users  # noqa: E402
from mahsanet_stub import Stub  # noqa: E402

KEY = "stub-test-key-0000"
STATE = Path(TMP)
slept: list[float] = []
mahsanet.pacer.base = mahsanet.pacer.interval = 0
mahsanet.pacer.sleep = slept.append


def fake_reconcile(*action):
    """What bin/reconcile.sh does to state for create-donated, revoke and regenerate."""
    kind, args = action[0], action[1:]
    if kind == "create-donated":
        for name in args[1:]:
            d = STATE / "users" / name
            d.mkdir(parents=True)
            (d / "credentials.env").write_text(f"USER_ID={name}\nUSER_UUID=u-{name}-0\nCREATED_AT=2026-12-10T00:00:00Z\n")
            (d / "donated").write_text(f"DONATED_PROTOCOLS={args[0]}\n")
    elif kind == "revoke":
        (STATE / "revoked").mkdir(exist_ok=True)
        for name in args:
            shutil.move(STATE / "users" / name, STATE / "revoked" / f"{name}-20261210T000000Z")
    elif kind == "regenerate":
        f = STATE / "users" / args[0] / "credentials.env"
        f.write_text(f"USER_ID={args[0]}\nUSER_UUID=u-{args[0]}-{uuid.uuid4().hex[:8]}\nCREATED_AT=2026-12-10T00:00:00Z\n")
    elif kind == "create":
        for name in args:
            d = STATE / "users" / name
            d.mkdir(parents=True)
            (d / "credentials.env").write_text(f"USER_ID={name}\nCREATED_AT=2026-12-10T00:00:00Z\n")
    FAKE_CALLS.append(action)


FAKE_CALLS: list[tuple] = []
users._reconcile = fake_reconcile


def uuid_of(name):
    return (STATE / "users" / name / "credentials.env").read_text().split("USER_UUID=")[1].split("\n")[0]


def fake_links(user_id, protocols):
    uuid = uuid_of(user_id)
    return {p: f"vless://{uuid}@203.0.113.7:4443?type=tcp&security=reality#{user_id}-{p}" for p in protocols}


donate._links_for = fake_links
LINK = "vless://00000000-0000-0000-0000-000000000000@203.0.113.7:4443?type=tcp&security=reality#user"


class Base(unittest.TestCase):
    def setUp(self):
        for sub in ("users", "revoked", "admin"):
            shutil.rmtree(STATE / sub, ignore_errors=True)
        (STATE / "users").mkdir()
        FAKE_CALLS.clear()
        slept.clear()
        self.stub = Stub(KEY).start()
        os.environ["MAHSANET_API_URL"] = self.stub.url
        os.environ.pop("ENABLE_XHTTP", None)
        os.environ.pop("ENABLE_REALITY", None)
        mahsanet.pacer.reset()
        self.logs = io.StringIO()
        handler = logging.StreamHandler(self.logs)
        logging.getLogger().addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)

    def tearDown(self):
        try:
            self.stub.stop()
        except Exception:  # noqa: BLE001 - a test may have stopped it
            pass
        os.environ.pop("MAHSANET_API_URL", None)
        donate._remote_cache["value"] = None

    def key(self):
        donate.set_key(KEY)

    def say(self):
        self.said = []
        return self.said.append

    def ledger(self):
        return json.loads(donate.LEDGER_FILE.read_text())["configs"]


class Rules(unittest.TestCase):
    """What MoaV checks, as MoaV checks it (lib/donate.sh)."""

    def test_link_validation(self):
        self.assertTrue(mahsanet.validate_link(LINK, "reality"))
        self.assertTrue(mahsanet.validate_link(LINK, "xhttp"))
        self.assertFalse(mahsanet.validate_link("", "reality"))
        self.assertFalse(mahsanet.validate_link("vless://short@h#x", "reality"))           # under 50
        self.assertFalse(mahsanet.validate_link(LINK.replace("@", "%40"), "reality"))      # no @
        self.assertFalse(mahsanet.validate_link(LINK.replace("#user", ""), "reality"))     # no #
        self.assertFalse(mahsanet.validate_link(LINK.replace("vless", "trojan"), "reality"))
        self.assertFalse(mahsanet.validate_link(LINK, "hysteria2"))                        # not offered here
        self.assertFalse(mahsanet.validate_link(None, "reality"))
        self.assertTrue(mahsanet.validate_link("vless://" + "a" * 28 + "@h" + "#" * 12, "reality"))  # exactly 50
        self.assertFalse(mahsanet.validate_link("vless://" + "a" * 27 + "@h" + "#" * 12, "reality"))  # 49

    def test_ads_url(self):
        c = mahsanet.clean_ads_url
        self.assertEqual(c(""), "t.me/motherofallvpns")
        self.assertEqual(c(None), "t.me/motherofallvpns")
        self.assertEqual(c("  "), "t.me/motherofallvpns")
        self.assertEqual(c("https://t.me/x"), "t.me/x")                 # a scheme is stripped
        self.assertEqual(c("http://example.org/a"), "example.org/a")
        self.assertEqual(c("example.org/a"), "example.org/a")
        for bad in ("vless://u@h:1#x", "t.me/u@h", "https://u@h", "ftp://x.org", "a b", "x" * 201, "https://"):
            with self.assertRaises(ValueError, msg=bad):
                c(bad)

    def test_key_format_and_mask(self):
        self.assertTrue(mahsanet.valid_key_format("abcd1234"))
        for bad in ("short", "has space 123456", "new\nline12345", "x" * 257, "", None, 5):
            self.assertFalse(mahsanet.valid_key_format(bad), bad)
        self.assertEqual(mahsanet.mask("abcdefgh1234"), "…1234")

    def test_api_url_override(self):
        os.environ.pop("MAHSANET_API_URL", None)
        self.assertEqual(mahsanet.api_url(), (mahsanet.DEFAULT_API_URL, False))
        os.environ["MAHSANET_API_URL"] = "http://stub:8099/backend/api/v1/config"
        self.assertEqual(mahsanet.api_url(), ("http://stub:8099/backend/api/v1/config/", True))
        for bad in ("ftp://x/", "not a url", "http://user:pw@x/"):
            os.environ["MAHSANET_API_URL"] = bad
            self.assertEqual(mahsanet.api_url(), (mahsanet.DEFAULT_API_URL, False), bad)
        os.environ.pop("MAHSANET_API_URL")


class ClientTests(Base):
    def client(self, key=KEY):
        return mahsanet.Client(key)

    def test_check_key(self):
        self.client().check_key()
        with self.assertRaises(mahsanet.ApiError) as r:
            self.client("another-key-1234").check_key()
        self.assertTrue(r.exception.refused)
        self.assertEqual(self.stub.log[-1]["path"], "/backend/api/v1/config/?limit=1")

    def test_unreachable(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        with self.assertRaises(mahsanet.ApiError) as r:
            mahsanet.Client(KEY, f"http://127.0.0.1:{port}/x/").check_key()
        self.assertTrue(r.exception.unreachable)
        self.assertNotIn("127.0.0.1", r.exception.message)

    def test_donate_list_delete(self):
        c = self.client()
        made = c.donate(LINK, "t.me/x")
        self.assertEqual(made["id"], "1")
        self.assertTrue(made["hash"])
        sent = self.stub.state()[0]
        self.assertEqual((sent["pool"], sent["ads_url"], sent["use_mux"], sent["use_fragment"]), ("mahsa", "t.me/x", False, False))
        self.assertEqual(sent["fingerprint"]["scheme"], "vless")
        listing = c.list_configs(100)
        self.assertEqual(listing["count"], 1)
        self.assertEqual(listing["results"], [{"id": "1", "hash": made["hash"], "active": True}])  # no link kept
        self.assertEqual(c.active_count(), 1)
        c.delete(made["id"], made["hash"])
        self.assertEqual(self.stub.configs, {})
        self.assertIn(("DELETE", "/backend/api/v1/config/1/"), [(e["method"], e["path"]) for e in self.stub.log])
        c.delete("999")  # already gone: what was wanted
        with self.assertRaises(mahsanet.ApiError):
            c.delete(None, "bad id!")

    def test_delete_falls_back_to_the_hash(self):
        c = self.client()
        made = c.donate(LINK, "t.me/x")
        c.delete("777", made["hash"])  # the first id is not found, the second is
        self.assertEqual(self.stub.configs, {})

    def test_429_waits_retries_and_slows_down(self):
        self.stub.throttle_posts = 1
        mahsanet.pacer.base = 1.0
        mahsanet.pacer.reset()
        try:
            made = self.client().donate(LINK, "t.me/x")
        finally:
            mahsanet.pacer.base = 0
            mahsanet.pacer.reset()
        self.assertEqual(made["id"], "1")
        self.assertEqual([e["status"] for e in self.stub.log if e["method"] == "POST"], [429, 201])
        self.assertIn(3.0, slept)       # the server's "1 second" and two more
        self.assertGreaterEqual(max(slept), 3.0)

    def test_429_gives_up_after_two_retries_with_growing_waits(self):
        self.stub.throttle_posts = 9
        with self.assertRaises(mahsanet.ApiError) as r:
            self.client().donate(LINK, "t.me/x")
        self.assertEqual(r.exception.status, 429)
        self.assertEqual(len([e for e in self.stub.log if e["method"] == "POST"]), 3)
        self.assertEqual(slept, [3.0, 6.0])

    def test_quota_and_detail_are_cleaned(self):
        self.stub.fail_posts[1] = (400, {"detail": "You can submit up to 2 configs until a good-quality submission is made"})
        with self.assertRaises(mahsanet.ApiError) as r:
            self.client().donate(LINK, "t.me/x")
        self.assertTrue(r.exception.quota)
        self.stub.fail_posts[2] = (400, {"url": ["bad link vless://secret@host:1#x is not accepted"]})
        with self.assertRaises(mahsanet.ApiError) as r:
            self.client().donate(LINK, "t.me/x")
        self.assertNotIn("vless://", r.exception.message)
        self.assertNotIn("secret", r.exception.message)

    def test_a_redirect_is_not_followed_so_the_key_goes_nowhere_else(self):
        other = Stub(KEY).start()
        self.addCleanup(other.stop)
        self.stub.redirect_to = other.url + "?limit=1"
        with self.assertRaises(mahsanet.ApiError):
            self.client().check_key()
        self.assertEqual(other.log, [])


class KeyTests(Base):
    def test_set_key_stores_it_0600_and_shows_only_the_tail(self):
        view = donate.set_key("  " + KEY + " ")
        self.assertEqual(view, {"configured": True, "tail": "…0000"})
        self.assertEqual(stat.S_IMODE(donate.KEY_FILE.stat().st_mode), 0o600)
        self.assertEqual(donate.read_key(), KEY)
        self.assertNotIn(KEY, json.dumps(donate.view()))
        donate.remove_key()
        self.assertFalse(donate.key_view()["configured"])

    def test_a_refused_key_is_not_stored(self):
        with self.assertRaises(donate.DonateError) as r:
            donate.set_key("wrong-key-12345")
        self.assertEqual(r.exception.status, 403)
        self.assertIn("refused", r.exception.message)
        self.assertFalse(donate.KEY_FILE.exists())

    def test_an_unreachable_api_does_not_store_the_key(self):
        self.stub.stop()
        with self.assertRaises(donate.DonateError) as r:
            donate.set_key(KEY)
        self.assertEqual(r.exception.status, 502)
        self.assertIn("could not be reached", r.exception.message)
        self.assertFalse(donate.KEY_FILE.exists())

    def test_a_malformed_key_never_reaches_the_api(self):
        with self.assertRaises(donate.DonateError):
            donate.set_key("two words here")
        self.assertEqual(self.stub.log, [])

    def test_no_key_no_donation(self):
        with self.assertRaises(donate.DonateError) as r:
            donate.run_donate(self.say(), ["reality"], 1, "")
        self.assertIn("no MahsaNet API key", r.exception.message)
        self.assertEqual(users.list_users(), [])


class DonateTests(Base):
    def setUp(self):
        super().setUp()
        self.key()
        self.stub.log.clear()

    def test_two_users_both_protocols(self):
        users_made = donate.run_donate(self.say(), ["reality", "xhttp"], 2, "")["users"]
        self.assertEqual(users_made, ["mahsa-01", "mahsa-02"])
        self.assertEqual(len(self.stub.configs), 4)
        rows = self.ledger()
        self.assertEqual(len(rows), 4)
        self.assertEqual({(r["user"], r["protocol"]) for r in rows},
                         {(u, p) for u in users_made for p in ("reality", "xhttp")})
        self.assertTrue(all(r["host"] == "203.0.113.7" and r["donated_at"] and r["config_id"] for r in rows))
        self.assertEqual(stat.S_IMODE(donate.LEDGER_FILE.stat().st_mode), 0o600)
        # one reconcile for the whole batch
        self.assertEqual([a[0] for a in FAKE_CALLS], ["create-donated"])
        self.assertEqual(FAKE_CALLS[0][1], "reality,xhttp")
        # the stub got what MoaV sends
        self.assertTrue(all(c["ads_url"] == "t.me/motherofallvpns" and c["pool"] == "mahsa" for c in self.stub.state()))
        # the users are donated, listed after the owner's own
        users.create("alice", 1)
        listed = users.list_users()
        self.assertEqual([u.id for u in listed], ["alice", "mahsa-01", "mahsa-02"])
        self.assertEqual(listed[1].donated, ("reality", "xhttp"))
        self.assertEqual([p["key"] for p in users.protocols_for_users(listed[1])], ["reality", "xhttp"])

    def test_names_continue_after_revoked_ones(self):
        donate.run_donate(self.say(), ["reality"], 2, "")
        donate.run_withdraw(self.say(), "mahsa-02")
        self.assertEqual(donate.run_donate(self.say(), ["reality"], 1, "")["users"], ["mahsa-03"])

    def test_only_the_chosen_protocol_is_given(self):
        donate.run_donate(self.say(), ["xhttp"], 1, "")
        self.assertEqual(FAKE_CALLS[0][1], "xhttp")
        self.assertEqual(users.get_user("mahsa-01").donated, ("xhttp",))
        self.assertEqual([r["protocol"] for r in self.ledger()], ["xhttp"])

    def test_the_ledger_is_written_after_each_success_and_before_the_next_post(self):
        seen = []

        def before_post(number):
            rows = json.loads(donate.LEDGER_FILE.read_text())["configs"] if donate.LEDGER_FILE.exists() else []
            seen.append((number, len(rows)))

        self.stub.on_post = before_post
        donate.run_donate(self.say(), ["reality", "xhttp"], 2, "")
        self.assertEqual(seen, [(1, 0), (2, 1), (3, 2), (4, 3)])  # each post finds every earlier one on the ledger

    def test_a_failed_post_keeps_what_succeeded_and_reports_the_rest(self):
        self.stub.fail_posts[3] = (500, {"detail": "boom"})
        say = self.say()
        result = donate.run_donate(say, ["reality", "xhttp"], 2, "")
        self.assertEqual(result["donated"], 3)
        self.assertEqual(len(self.ledger()), 3)
        self.assertEqual(len(self.stub.configs), 3)          # the ledger and MahsaNet agree
        self.assertTrue(any("mahsa-02/Reality" in e and "500" in e for e in result["errors"]))
        self.assertEqual({u.id for u in users.list_users()}, {"mahsa-01", "mahsa-02"})  # mahsa-02 kept: XHTTP went

    def test_a_user_nothing_was_donated_for_is_revoked_again(self):
        for n in range(1, 5):
            self.stub.fail_posts[n] = (500, {})
        result = donate.run_donate(self.say(), ["reality", "xhttp"], 2, "")
        self.assertEqual(result["donated"], 0)
        self.assertEqual(users.list_users(), [])
        self.assertFalse(donate.LEDGER_FILE.exists() and self.ledger())
        self.assertEqual([a[0] for a in FAKE_CALLS], ["create-donated", "revoke"])

    def test_a_quota_stops_the_run(self):
        self.stub.fail_posts[3] = (400, {"detail": "You can submit up to 2 configs"})
        result = donate.run_donate(self.say(), ["reality", "xhttp"], 3, "")
        self.assertEqual(result["donated"], 2)
        self.assertEqual(len([e for e in self.stub.log if e["method"] == "POST"]), 3)  # no fourth post
        self.assertEqual([u.id for u in users.list_users()], ["mahsa-01"])              # 02 and 03 revoked

    def test_a_ledger_that_cannot_be_written_takes_the_config_back(self):
        calls = []
        real = donate.record

        def record(row, ads=None):
            calls.append(row)
            if len(calls) == 2:
                raise OSError("disk full")
            real(row, ads)

        donate.record = record
        self.addCleanup(setattr, donate, "record", real)
        result = donate.run_donate(self.say(), ["reality", "xhttp"], 1, "")
        self.assertEqual(len(self.ledger()), 1)
        self.assertEqual(len(self.stub.configs), 1)          # the second was deleted again: never unknown to the ledger
        self.assertTrue(any("taken back" in e for e in result["errors"]))

    def test_a_key_that_stops_working_makes_no_user(self):
        self.stub.key = "something-else-1"
        with self.assertRaises(donate.DonateError) as r:
            donate.run_donate(self.say(), ["reality"], 1, "")
        self.assertEqual(r.exception.status, 403)
        self.assertEqual(users.list_users(), [])

    def test_bad_requests_make_nothing(self):
        for args in ((["reality"], 0, ""), (["reality"], 6, ""), (["reality"], True, ""), (["reality"], "1", ""),
                     ([], 1, ""), (["wireguard"], 1, ""), (["reality", "reality"], 1, ""), ("reality", 1, ""),
                     (["reality"], 1, "t.me/u@h"), (["reality"], 1, "vless://x@y")):
            with self.assertRaises(donate.DonateError, msg=args):
                donate.run_donate(self.say(), *args)
        os.environ["ENABLE_XHTTP"] = "false"
        with self.assertRaises(donate.DonateError):
            donate.run_donate(self.say(), ["xhttp"], 1, "")
        self.assertEqual(users.list_users(), [])
        self.assertEqual([e for e in self.stub.log if e["method"] == "POST"], [])

    def test_the_ads_url_is_sent_cleaned(self):
        donate.run_donate(self.say(), ["reality"], 1, "https://example.org/help")
        self.assertEqual(self.stub.state()[0]["ads_url"], "example.org/help")
        self.assertEqual(donate.ads_url_used(), "example.org/help")

    def test_a_ledger_that_cannot_be_read_stops_everything(self):
        donate.LEDGER_FILE.parent.mkdir(exist_ok=True)
        donate.LEDGER_FILE.write_text("{not json")
        with self.assertRaises(donate.DonateError):
            donate.run_donate(self.say(), ["reality"], 1, "")
        self.assertEqual(donate.LEDGER_FILE.read_text(), "{not json")   # left as it was
        self.assertEqual(users.list_users(), [])

    def test_nothing_secret_in_the_log_or_the_job_lines(self):
        say = self.say()
        donate.run_donate(say, ["reality", "xhttp"], 1, "")
        text = self.logs.getvalue() + "\n".join(self.said) + json.dumps(donate.view())
        self.assertNotIn(KEY, text)
        self.assertNotIn("vless://", text)
        self.assertNotIn("u-mahsa", text)  # a credential
        self.assertNotIn(KEY, donate.LEDGER_FILE.read_text())
        self.assertNotIn("vless://", donate.LEDGER_FILE.read_text())


class WithdrawTests(Base):
    def setUp(self):
        super().setUp()
        self.key()
        donate.run_donate(self.say(), ["reality", "xhttp"], 2, "")
        self.stub.log.clear()

    def test_withdraw_deletes_at_mahsanet_then_revokes(self):
        FAKE_CALLS.clear()
        result = donate.run_withdraw(self.say(), "mahsa-01")
        self.assertEqual(result, {"deleted": 2, "left": 0})
        self.assertEqual(len([e for e in self.stub.log if e["method"] == "DELETE"]), 2)
        self.assertEqual(len(self.stub.configs), 2)
        self.assertEqual([u.id for u in users.list_users()], ["mahsa-02"])
        self.assertEqual({r["user"] for r in self.ledger()}, {"mahsa-02"})
        self.assertEqual([a[0] for a in FAKE_CALLS], ["revoke"])  # one reconcile

    def test_withdraw_works_with_mahsanet_down_and_retries_later(self):
        port = self.stub.port
        self.stub.stop()
        result = donate.run_withdraw(self.say(), "mahsa-01")
        self.assertEqual(result, {"deleted": 0, "left": 2})
        self.assertEqual([u.id for u in users.list_users()], ["mahsa-02"])          # revoked here anyway
        pending = [r for r in self.ledger() if r.get("to_delete")]
        self.assertEqual({r["user"] for r in pending}, {"mahsa-01"})
        self.assertEqual(len(pending), 2)
        self.assertEqual([r["user"] for r in donate.view()["pending"]], ["mahsa-01", "mahsa-01"])
        # it did not wait out a timeout per config: the first failure ended the attempts
        # MahsaNet is back (a new stub with the same configs on the same port)
        self.stub = Stub(KEY, port).start()
        os.environ["MAHSANET_API_URL"] = self.stub.url
        for r in pending:
            self.stub.configs[r["config_id"]] = {"id": int(r["config_id"]), "hash": "h" + r["config_id"], "is_active": True,
                                                  "ads_url": "", "pool": "mahsa", "use_mux": False, "use_fragment": False,
                                                  "fingerprint": {}}
        self.assertEqual(donate.run_retry(self.say()), {"deleted": 2, "left": 0})
        self.assertEqual({r["user"] for r in self.ledger()}, {"mahsa-02"})
        self.assertEqual(self.stub.configs, {})

    def test_withdraw_without_a_key_marks_the_configs(self):
        donate.remove_key()
        donate.run_withdraw(self.say(), "mahsa-01")
        self.assertEqual(len([r for r in self.ledger() if r.get("to_delete")]), 2)
        self.assertEqual([e for e in self.stub.log if e["method"] == "DELETE"], [])
        self.assertEqual(donate.run_retry(self.say()), {"deleted": 0, "left": 2})  # no key: still marked

    def test_a_config_that_is_already_gone_is_not_a_failure(self):
        self.stub.configs.clear()
        self.assertEqual(donate.run_withdraw(self.say(), "mahsa-01"), {"deleted": 2, "left": 0})

    def test_withdraw_of_an_own_user_is_refused(self):
        users.create("alice", 1)
        with self.assertRaises(donate.DonateError) as r:
            donate.run_withdraw(self.say(), "alice")
        self.assertEqual(r.exception.status, 404)

    def test_regenerate_deletes_old_and_posts_new(self):
        old = {r["config_id"] for r in self.ledger() if r["user"] == "mahsa-01"}
        before = uuid_of("mahsa-01")
        other = uuid_of("mahsa-02")
        FAKE_CALLS.clear()
        result = donate.run_regenerate(self.say(), "mahsa-01")
        self.assertEqual(result["donated"], 2)
        self.assertEqual([a[0] for a in FAKE_CALLS], ["regenerate"])
        self.assertNotEqual(uuid_of("mahsa-01"), before)
        self.assertEqual(uuid_of("mahsa-02"), other)
        new = {r["config_id"] for r in self.ledger() if r["user"] == "mahsa-01"}
        self.assertEqual(len(new), 2)
        self.assertFalse(old & new)
        deleted = {e["path"].split("/")[-2] for e in self.stub.log if e["method"] == "DELETE"}
        self.assertEqual(deleted, old)
        self.assertEqual(len(self.stub.configs), 4)
        self.assertEqual(len(self.ledger()), 4)

    def test_regenerate_with_mahsanet_down_changes_nothing(self):
        before = uuid_of("mahsa-01")
        self.stub.stop()
        with self.assertRaises(donate.DonateError):
            donate.run_regenerate(self.say(), "mahsa-01")
        self.assertEqual(uuid_of("mahsa-01"), before)
        self.assertEqual(len(self.ledger()), 4)
        self.assertFalse(any(r.get("to_delete") for r in self.ledger()))

    def test_regenerating_a_donated_user_with_no_configs_donates_it(self):
        donate.drop(next(r for r in self.ledger() if r["user"] == "mahsa-01" and r["protocol"] == "reality"))
        donate.drop(next(r for r in self.ledger() if r["user"] == "mahsa-01" and r["protocol"] == "xhttp"))
        self.assertEqual(donate.run_regenerate(self.say(), "mahsa-01")["donated"], 2)


class StatusTests(Base):
    def test_status_by_config_and_when_unreachable(self):
        self.key()
        donate.run_donate(self.say(), ["reality"], 1, "")
        cid = self.ledger()[0]["config_id"]
        self.assertEqual(donate.remote_status()["statuses"], {cid: "active"})
        self.stub.configs[cid]["is_active"] = False
        donate._remote_cache["value"] = None
        self.assertEqual(donate.remote_status()["statuses"], {cid: "inactive"})
        self.stub.configs.clear()
        donate._remote_cache["value"] = None
        self.assertEqual(donate.remote_status()["statuses"], {cid: "not listed"})
        self.stub.stop()
        donate._remote_cache["value"] = None
        down = donate.remote_status()
        self.assertFalse(down["reachable"])
        self.assertEqual(down["statuses"], {cid: "unknown"})

    def test_no_key_no_remote_status(self):
        self.assertEqual(donate.remote_status(), {"configured": False})
        self.assertEqual(self.stub.log, [])

    def test_view_marks_a_donated_user_whose_post_failed(self):
        self.key()
        self.stub.fail_posts[2] = (500, {})
        donate.run_donate(self.say(), ["reality", "xhttp"], 1, "")
        table = donate.view()["table"]
        self.assertEqual([(r["protocol"], bool(r["config_id"])) for r in table], [("reality", True), ("xhttp", False)])


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
