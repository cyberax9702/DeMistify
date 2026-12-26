"""Who may change feedback, who may vote, and what a public site leaves out."""

from __future__ import annotations

import json
import unittest
from unittest import mock
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from google.api_core.exceptions import NotFound

import no_local_env  # noqa: F401
from demistify.api.app import create_app
from demistify.feedback import BucketBackend, FeedbackStore, MemoryBackend
from test_answer_safety import CONFIG

ME, OTHER = "a" * 32, "b" * 32


class Feedback(unittest.TestCase):
    def setUp(self):
        self.backend = MemoryBackend()
        self.app = create_app(pipeline=MagicMock(), config=CONFIG, password="", feedback=FeedbackStore(self.backend))
        self.client = TestClient(self.app)
        self.post = self.call("POST", "/v1/feedback", text="Add Tagalog", author=ME).json()
        self.url = f"/v1/feedback/{self.post['id']}"

    def call(self, method, url, **body):
        return self.client.request(method, url, json=body)

    def shown(self):
        return self.client.get("/v1/feedback").json()["items"]

    def test_only_the_writer_can_edit_or_remove(self):
        for body in ({"author": OTHER}, {}, {"code": "made-up"}):
            with self.subTest(body=body):
                self.assertEqual(self.call("PUT", self.url, text="Hacked", **body).status_code, 403)
                self.assertEqual(self.call("POST", self.url + "/remove", **body).status_code, 403)
        self.assertEqual(self.shown()[0]["text"], "Add Tagalog")
        self.assertEqual(self.call("PUT", self.url, text="Add Hindi", author=ME).json()["text"], "Add Hindi")
        self.assertEqual(self.call("POST", self.url + "/remove", author=ME).status_code, 200)
        self.assertEqual((self.shown(), self.backend.items), ([], {}))

    def test_the_owner_can_too_and_a_tester_cannot(self):
        tracker = self.app.state.tracker
        tester, owner = tracker.invite("Ana", ["en"]), tracker.invite("GV", ["en"], admin=True)
        self.assertEqual(self.call("POST", self.url + "/remove", code=tester, author=OTHER).status_code, 403)
        self.assertEqual(self.call("POST", self.url + "/remove", code=owner, author=OTHER).status_code, 200)

    def test_posts_from_before_this_rule_are_the_owners(self):
        key = "c" * 32
        self.backend.write(key, json.dumps({"id": key, "kind": "comment", "name": "", "text": "Old", "created": 1, "updated": 1}))
        self.assertEqual(self.call("POST", f"/v1/feedback/{key}/remove", author=ME).status_code, 403)
        self.assertEqual(self.call("POST", f"/v1/feedback/{key}/remove").status_code, 403)

    def test_a_reply_can_be_removed_by_its_writer_only(self):
        reply = self.call("POST", self.url + "/replies", text="Me too", author=OTHER).json()["replies"][0]
        self.assertEqual(self.call("POST", self.url + "/remove", reply_id=reply["id"], author=ME).status_code, 403)
        self.assertEqual(self.call("POST", self.url + "/remove", reply_id=reply["id"], author=OTHER).json()["replies"], [])
        self.assertEqual(self.call("POST", self.url + "/remove", reply_id="nope", author=OTHER).status_code, 404)

    def test_who_wrote_it_is_never_shown_or_stored_as_is(self):
        self.call("POST", self.url + "/replies", text="Me too", author=OTHER)
        page = self.client.get("/v1/feedback").text
        self.assertNotIn("author", page)
        self.assertNotIn(ME, "".join(self.backend.items.values()))

    def test_blank_posts_are_refused(self):
        for text in (" ", "\n\t ", "\u200b\u2060", "\u00a0", "\u2800", "\u3164"):
            with self.subTest(text=text):
                self.assertEqual(self.call("POST", "/v1/feedback", text=text, author=ME).status_code, 400)
                self.assertEqual(self.call("POST", self.url + "/replies", text=text).status_code, 400)
                self.assertEqual(self.call("PUT", self.url, text=text, author=ME).status_code, 400)
        self.assertEqual(self.call("POST", "/v1/feedback", text="👍").status_code, 200)

    def test_one_script_cannot_cast_many_votes(self):
        codes = [self.call("POST", self.url + "/vote", voter=f"{n:032x}", value=1).status_code for n in range(20)]
        self.assertEqual(codes.count(200), 3)
        self.assertEqual(self.shown()[0]["up"], 3)
        # The same browser can still change its mind
        self.assertEqual(self.call("POST", self.url + "/vote", voter=f"{0:032x}", value=0).json()["up"], 2)


    def test_the_page_is_told_who_the_owner_is_and_codes_cannot_be_guessed(self):
        owner = self.app.state.tracker.invite("GV", ["en"], admin=True)
        tester = self.app.state.tracker.invite("Tess", ["en"])
        shown = lambda code: self.client.get("/v1/feedback", headers={"X-Tester-Code": code}).json()["owner"]  # noqa: E731
        self.assertEqual([shown(owner), shown(tester), shown("")], [True, False, False])
        for n in range(30):
            shown(f"guess {n}")
        self.assertFalse(shown(owner))  # locked for a few minutes, so a right guess is not confirmed


class BucketDeletes(unittest.TestCase):
    """The bucket keeps earlier versions, so removing a post has to remove those as well."""

    def setUp(self):
        self.bucket = BucketBackend.__new__(BucketBackend)
        self.bucket.bucket, self.bucket.folder, self.bucket.wait = MagicMock(), "feedback", {}
        versions = []
        for name, generation, deleted in (("x", 1, True), ("x", 2, None), ("xy", 3, None)):
            blob = MagicMock(generation=generation, time_deleted=deleted)
            blob.name = f"feedback/{name}.json"
            versions.append(blob)
        self.versions = versions
        self.bucket.bucket.list_blobs.return_value = versions

    def deleted(self):
        return [c.kwargs["generation"] for c in self.bucket.bucket.blob.call_args_list]

    def test_every_version_goes(self):
        # Someone replies while the post is being removed, which saves one more version
        late = MagicMock(generation=9, time_deleted=None)
        late.name = "feedback/x.json"
        self.bucket.bucket.list_blobs.side_effect = [self.versions, [late], []]
        self.bucket.delete("x")
        self.assertTrue(self.bucket.bucket.list_blobs.call_args.kwargs["versions"])
        self.assertEqual(self.deleted(), [1, 2, 9])

    def test_already_removed_is_not_an_error(self):
        self.bucket.bucket.blob.return_value.delete.side_effect = NotFound("gone")
        self.bucket.forget_versions("x")
        self.versions[0].download_as_text.side_effect = NotFound("gone")
        self.assertEqual(len(self.bucket.read_all()), 2)

    def test_removing_a_reply_clears_earlier_versions_even_on_a_second_try(self):
        backend = MemoryBackend()
        store = FeedbackStore(backend)
        post = store.add(kind="comment", name="", text="Hi", author=ME)
        reply = store.reply(post["id"], name="", text="My number is private", author=ME)["replies"][0]["id"]
        with mock.patch.object(backend, "forget_versions", side_effect=[OSError("down"), None]) as forget:
            with self.assertRaises(OSError):
                store.remove(post["id"], reply_id=reply, author=ME)
            with self.assertRaises(PermissionError):
                store.remove(post["id"], reply_id=reply, author=OTHER)
            self.assertIsNone(store.remove(post["id"], reply_id="f" * 32, author=OTHER))
            self.assertEqual(forget.call_count, 1)  # nobody else can clear a post's earlier versions
            saved = store.remove(post["id"], reply_id=reply, author=ME)
        self.assertEqual((forget.call_count, saved["replies"], "removed" in saved), (2, [], False))

    def test_after_a_reply_is_removed_only_earlier_versions_go(self):
        self.bucket.forget_versions("x")
        self.assertEqual(self.deleted(), [1])


class PublicSite(unittest.TestCase):
    def app(self, password="", **env):
        with mock.patch.dict("os.environ", env):
            return create_app(pipeline=MagicMock(), config=CONFIG, password=password, feedback=FeedbackStore(MemoryBackend()))

    def test_a_server_without_a_password_refuses_to_start(self):
        for env in ({"K_SERVICE": "demistify"}, {"APP_ENV": "production"}, {"K_SERVICE": "x", "SITE_PUBLIC": "false"}):
            with self.subTest(env=env), self.assertRaisesRegex(RuntimeError, "SITE_PASSWORD is not set"):
                self.app(**env)
        self.app(password="long enough", K_SERVICE="x")
        self.app(K_SERVICE="x", SITE_PUBLIC="true")
        self.app()  # on your own computer nothing changes

    def test_a_public_site_has_no_tester_tabs(self):
        client = TestClient(self.app(SITE_PUBLIC="true"))
        self.assertIn('data-tester-tabs="off"', client.get("/").text)
        for method, url in (("GET", "/v1/feedback"), ("POST", "/v1/feedback"), ("GET", "/v1/results"),
                            ("POST", "/v1/results"), ("POST", f"/v1/feedback/{'c' * 32}/remove"),
                            ("POST", f"/v1/feedback/{'c' * 32}/vote"), ("POST", f"/v1/feedback/{'c' * 32}/replies"),
                            ("PUT", f"/v1/feedback/{'c' * 32}")):
            with self.subTest(method=method, url=url):
                self.assertEqual(client.request(method, url, json={"text": "x"}).status_code, 404)

    def test_testers_keep_them(self):
        for client in (TestClient(self.app()), TestClient(self.app(SITE_PUBLIC="true", SHOW_TESTER_TABS="true"))):
            self.assertNotIn('data-tester-tabs="off"', client.get("/").text)
            self.assertEqual(client.get("/v1/feedback").status_code, 200)


if __name__ == "__main__":
    unittest.main()
