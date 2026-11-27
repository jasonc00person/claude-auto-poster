#!/usr/bin/env python3
"""Regression tests for post_to_zernio.py against a local mock Zernio API.

Nothing here touches the real Zernio account: every run points the script at
a throwaway env file whose ZERNIO_API_URL is a mock server on 127.0.0.1.
Run it through run.sh (it puts the toolbox's python + ffmpeg on PATH):

    bash .claude/skills/auto-poster/tests/run.sh
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "post_to_zernio.py"
TZ = "America/Chicago"
ACCOUNTS = {
    "instagram": "a" * 24, "tiktok": "b" * 24, "youtube": "c" * 24,
    "linkedin": "d" * 24, "facebook": "e" * 24, "threads": "f" * 24,
}


class MockZernio(BaseHTTPRequestHandler):
    state = None  # set by the test class

    def log_message(self, *args):
        pass

    def _send(self, code, body=None):
        raw = b"" if body is None else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _record(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        self.state["requests"].append((self.command, self.path, body))
        return body

    def do_HEAD(self):
        self._record()
        self._send(200)

    def do_PUT(self):
        self._record()
        self._send(200)

    def do_GET(self):
        self._record()
        path = urlparse(self.path).path
        posts = self.state["posts"]
        if path == "/posts":
            listed = [] if self.state.get("list_misses") else list(posts.values())
            return self._send(200, {"posts": listed})
        if path.startswith("/posts/"):
            post = posts.get(path.rsplit("/", 1)[-1])
            if self.state.get("publish_on_get") and post:
                for pf in post["platforms"]:
                    pf["status"] = "published"
            if self.state.get("fail_on_get") and post:
                for pf in post["platforms"]:
                    pf.update(status="failed", errorMessage="Media processing failed")
            return self._send(200, {"post": post}) if post else self._send(404, {"error": "not found"})
        self._send(404, {"error": "no route"})

    def do_POST(self):
        body = self._record()
        path = urlparse(self.path).path
        base = f"http://127.0.0.1:{self.server.server_port}"
        if path == "/media/presign":
            name = json.loads(body)["filename"]
            return self._send(200, {"uploadUrl": f"{base}/upload/{name}", "publicUrl": f"{base}/media/{name}"})
        if path != "/posts":
            return self._send(404, {"error": "no route"})

        payload = json.loads(body)
        if len(self.state["payloads"]) >= self.state.get("refuse_creates_after", 10**9):
            return self._send(429, {"error": "Too many requests"})
        self.state["payloads"].append(payload)
        mode = self.state.get("create", "ok")
        post_id = f"{len(self.state['posts']) + 1:024x}"
        now = datetime.now(ZoneInfo("UTC"))
        scheduled = payload.get("scheduledFor")
        if scheduled:
            due = datetime.fromisoformat(scheduled)
            if due.tzinfo is None:
                due = due.replace(tzinfo=ZoneInfo(payload["timezone"]))
            scheduled = due.astimezone(ZoneInfo("UTC")).isoformat().replace("+00:00", "Z")
        live = payload.get("publishNow")
        post = {
            "_id": post_id,
            "content": payload.get("content"),
            "createdAt": now.isoformat().replace("+00:00", "Z"),
            "scheduledFor": scheduled,
            "status": "published" if live else "scheduled",
            "mediaItems": payload.get("mediaItems", []),
            "platforms": [
                {"platform": t["platform"], "status": ("published" if live and mode != "pending" else "pending"),
                 **({"platformSpecificData": t["platformSpecificData"]} if "platformSpecificData" in t else {})}
                for t in payload["platforms"]
            ],
        }
        if mode == "partial":
            post["status"] = "partial"
            for pf in post["platforms"]:
                if pf["platform"] == "tiktok":
                    pf.update(status="failed", errorMessage="TikTok direct posting is at capacity right now.")
        self.state["posts"][post_id] = post
        if mode == "partial":
            return self._send(207, {"post": post, "error": "Some platforms failed", "message": "partial"})
        if mode == "existing":
            return self._send(200, {"existingPost": post})
        if mode == "empty":
            return self._send(200, {})
        self._send(201, {"message": "ok", "post": post})


class AutoPosterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="autoposter-test-"))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MockZernio)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        cls.env = cls.tmp / "test.env"
        lines = ["ZERNIO_API_KEY=test-key", f"ZERNIO_API_URL={cls.base}", f"ZERNIO_TIMEZONE={TZ}"]
        lines += [f"ZERNIO_ACCOUNT_{p.upper()}={i}" for p, i in ACCOUNTS.items()]
        cls.env.write_text("\n".join(lines) + "\n")

        def make(name, size):
            out = cls.tmp / name
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=30:duration=2",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)],
                check=True,
            )
            return out

        cls.vert = make("vert.mp4", "1080x1920")
        cls.land = make("land.mp4", "1920x1080")
        cls.square = make("square.mp4", "1080x1080")
        # Phone-style vertical: stored landscape, displayed portrait via rotation metadata.
        cls.rotated = cls.tmp / "rotated.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation:v:0", "90", "-i", str(cls.land),
                        "-c", "copy", str(cls.rotated)], check=True)
        cls.big = cls.tmp / "big.mp4"
        with open(cls.big, "wb") as f:
            f.truncate(301 * 1000 * 1000)
        cls.reels = cls.tmp / "reels.mp4"  # a Reels-size export: over the old 100 MB gate, under Meta's 300
        with open(cls.reels, "wb") as f:
            f.truncate(163 * 1000 * 1000)
        cls.uhd = make("uhd.mp4", "2160x3840")

        def still(name, size):
            out = cls.tmp / name
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=1",
                            "-frames:v", "1", str(out)], check=True)
            return out

        cls.story_png = still("story.png", "1080x1920")
        cls.story_2x = still("story-2x.png", "2160x3840")  # carousel-generator renders at 2x
        cls.wide_jpg = still("wide.jpg", "1920x1080")
        cls.story_clip = cls.tmp / "story-clip.mp4"  # 5 s: inside the 3-60 s Story window
        cls.long_clip = cls.tmp / "long-clip.mp4"    # 61 s: one second over
        for out, seconds in ((cls.story_clip, 5), (cls.long_clip, 61)):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                            f"testsrc=size=270x480:rate=2:duration={seconds}",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
        cls.heic = cls.tmp / "photo.heic"
        cls.heic.write_bytes(b"not really a heic")
        cls.big_story = cls.tmp / "big-story.mp4"
        with open(cls.big_story, "wb") as f:
            f.truncate(101 * 1000 * 1000)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        MockZernio.state = {"requests": [], "payloads": [], "posts": {}}
        (self.tmp / ".cache" / "auto-poster" / "held-story-sets.json").unlink(missing_ok=True)

    def run_script(self, *args, env_file=None):
        cmd = [sys.executable, str(SCRIPT), *map(str, args), "--env-file", str(env_file or self.env)]
        # HOME in the temp dir: the held-story-set registry must never touch the real ~/.cache.
        env = {**os.environ, "HOME": str(self.tmp)}
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=env)

    def json_out(self, proc):
        return json.loads(proc.stdout)

    def local_due(self, **delta):
        due = datetime.now(ZoneInfo(TZ)) + timedelta(**delta)
        return due.strftime("%Y-%m-%dT%H:%M:00")

    # --- publish results -------------------------------------------------

    def test_partial_publish_exits_2_and_shows_platform_error(self):
        # 207 carries both `post` and `error`; the post exists even when the
        # recent-posts lookup can't see it. Must report it, not claim failure.
        MockZernio.state.update(create="partial", list_misses=True)
        proc = self.run_script(self.vert, "--caption", "hi")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        tiktok = [p for p in self.json_out(proc)["result"]["platforms"] if p["platform"] == "tiktok"][0]
        self.assertIn("at capacity", tiktok["error"])
        self.assertIn("tiktok", proc.stderr)
        self.assertEqual(len(MockZernio.state["payloads"]), 1)

    def test_idempotent_replay_existing_post_is_success(self):
        MockZernio.state.update(create="existing", list_misses=True)
        proc = self.run_script(self.vert, "--caption", "hi")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(self.json_out(proc)["result"]["post_id"])

    def test_reconcile_lists_newest_created_first(self):
        # Default GET /posts sort is scheduled-desc: future scheduled posts
        # would crowd a just-created post out of the first page.
        MockZernio.state.update(create="empty")
        proc = self.run_script(self.vert, "--caption", "reconcile me")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lists = [p for m, p, _ in MockZernio.state["requests"] if m == "GET" and urlparse(p).path == "/posts"]
        self.assertTrue(lists and all("sortBy=created-desc" in p for p in lists), lists)

    def test_wait_polls_the_post_by_id(self):
        MockZernio.state.update(create="pending", publish_on_get=True, list_misses=True)
        proc = self.run_script(self.vert, "--caption", "hi", "--wait-seconds", "12")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(all(p["status"] == "published" for p in self.json_out(proc)["result"]["platforms"]))

    def test_rerun_of_a_landed_post_is_refused_before_upload(self):
        # An interrupted run can still post; a re-run re-uploads (new media URL),
        # so Zernio's content-hash 409 can't catch it. Hit 2026-06-29.
        self.assertEqual(self.run_script(self.vert, "--caption", "same one").returncode, 0)
        MockZernio.state["requests"].clear()
        proc = self.run_script(self.vert, "--caption", "same one")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("already", proc.stderr.lower())
        self.assertFalse([r for r in MockZernio.state["requests"] if r[0] in ("PUT", "POST")])

    def test_retry_of_only_the_failed_platform_is_allowed(self):
        MockZernio.state.update(create="partial")
        self.assertEqual(self.run_script(self.vert, "--caption", "same one").returncode, 2)
        MockZernio.state.update(create="ok")
        proc = self.run_script(self.vert, "--caption", "same one", "--platforms", "tiktok", "--tiktok-draft")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_status_command_reports_failures(self):
        MockZernio.state.update(create="partial")
        post_id = self.json_out(self.run_script(self.vert, "--caption", "hi"))["result"]["post_id"]
        proc = self.run_script("--status", post_id)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("at capacity", proc.stdout)

    # --- scheduling -----------------------------------------------------

    def assert_refused_before_any_network(self, proc, needle):
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(needle, proc.stderr.lower())
        self.assertEqual(MockZernio.state["requests"], [], "must refuse before presign/upload/post")

    def test_schedule_in_the_past_is_refused(self):
        # Zernio publishes a past scheduledFor immediately.
        proc = self.run_script(self.vert, "--caption", "x", "--mode", "customScheduled",
                               "--due-at", self.local_due(hours=-3))
        self.assert_refused_before_any_network(proc, "past")

    def test_schedule_past_upload_ttl_is_refused(self):
        # Zernio deletes an unpublished upload after 7 days.
        proc = self.run_script(self.vert, "--caption", "x", "--mode", "customScheduled",
                               "--due-at", self.local_due(days=8))
        self.assert_refused_before_any_network(proc, "7 days")

    def test_schedule_bad_timezone_is_refused(self):
        proc = self.run_script(self.vert, "--caption", "x", "--mode", "customScheduled",
                               "--due-at", self.local_due(days=1), "--timezone", "America/Chicgo")
        self.assert_refused_before_any_network(proc, "timezone")

    def test_schedule_unparseable_due_at_is_refused(self):
        proc = self.run_script(self.vert, "--caption", "x", "--mode", "customScheduled",
                               "--due-at", "tomorrow 3pm")
        self.assert_refused_before_any_network(proc, "due-at")

    def test_schedule_ok_reports_local_time_and_utc(self):
        due = self.local_due(days=1)
        proc = self.run_script(self.vert, "--caption", "sched", "--mode", "customScheduled", "--due-at", due)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = self.json_out(proc)
        payload = MockZernio.state["payloads"][0]
        self.assertEqual(payload["scheduledFor"], due)
        self.assertEqual(payload["timezone"], TZ)
        self.assertNotIn("publishNow", payload)
        self.assertIn(due[11:16], out["scheduled_local"])
        expected_utc = datetime.fromisoformat(due).replace(tzinfo=ZoneInfo(TZ)).astimezone(ZoneInfo("UTC"))
        self.assertEqual(datetime.fromisoformat(out["result"]["scheduled_for"].replace("Z", "+00:00")), expected_utc)

    def test_schedule_with_explicit_offset_is_accepted(self):
        due = (datetime.now(ZoneInfo("UTC")) + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:00Z")
        proc = self.run_script(self.vert, "--caption", "x", "--mode", "customScheduled", "--due-at", due)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    # --- caption limits -------------------------------------------------

    def test_threads_caption_over_500_is_refused(self):
        proc = self.run_script(self.vert, "--caption", "x" * 600, "--platforms", "instagram,threads")
        self.assert_refused_before_any_network(proc, "threads")

    def test_threads_caption_override_goes_to_custom_content(self):
        proc = self.run_script(self.vert, "--caption", "x" * 600, "--platforms", "instagram,threads",
                               "--threads-caption", "short one", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        targets = {t["platform"]: t for t in self.json_out(proc)["payload"]["platforms"]}
        self.assertEqual(targets["threads"].get("customContent"), "short one")
        self.assertNotIn("customContent", targets["instagram"])

    def test_instagram_caption_over_2200_is_refused(self):
        proc = self.run_script(self.vert, "--caption", "x" * 2300, "--platforms", "instagram")
        self.assert_refused_before_any_network(proc, "instagram")

    # --- media gates ----------------------------------------------------

    def test_instagram_file_over_300mb_is_refused(self):
        proc = self.run_script(self.big, "--caption", "x", "--platforms", "instagram")
        self.assert_refused_before_any_network(proc, "300 mb")

    def test_instagram_4k_source_is_refused(self):
        proc = self.run_script(self.uhd, "--caption", "x", "--platforms", "instagram")
        self.assert_refused_before_any_network(proc, "2160x3840")

    def test_instagram_reels_size_export_passes_the_gate(self):
        proc = self.run_script(self.reels, "--caption", "x", "--platforms", "instagram", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def dry_platforms(self, video):
        proc = self.run_script(video, "--caption", "x", "--platforms", "youtube,instagram", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return [t["platform"] for t in self.json_out(proc)["payload"]["platforms"]]

    def test_youtube_gate(self):
        self.assertIn("youtube", self.dry_platforms(self.vert))
        self.assertNotIn("youtube", self.dry_platforms(self.land))
        # YouTube counts square as a Short, and a phone clip's rotation flag
        # makes a landscape-stored file display vertical.
        self.assertIn("youtube", self.dry_platforms(self.square))
        self.assertIn("youtube", self.dry_platforms(self.rotated))

    def test_youtube_visibility_goes_to_platform_specific_data(self):
        proc = self.run_script(self.land, "--caption", "desc", "--platforms", "youtube", "--yt-long-form",
                               "--yt-title", "T", "--yt-visibility", "private", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        yt = self.json_out(proc)["payload"]["platforms"][0]
        self.assertEqual(yt["platformSpecificData"], {"title": "T", "visibility": "private"})

    # --- instagram story ------------------------------------------------

    def story_dry(self, media, *extra):
        proc = self.run_script(media, "--ig-story", "--dry-run", *extra)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc, self.json_out(proc)["payload"]

    def test_story_goes_to_instagram_only_as_a_story(self):
        # No --platforms: the default is every account in the env. A Story must
        # never fan the same file out as a Reel, a Short, a TikTok...
        _, payload = self.story_dry(self.story_png)
        self.assertEqual(payload["platforms"], [{
            "platform": "instagram", "accountId": ACCOUNTS["instagram"],
            "platformSpecificData": {"contentType": "story"},
        }])
        self.assertEqual(payload["mediaItems"], [{"type": "image", "url": str(self.story_png)}])

    def test_story_video_is_a_video_item(self):
        _, payload = self.story_dry(self.story_clip)
        self.assertEqual(payload["mediaItems"][0]["type"], "video")
        self.assertEqual(payload["platforms"][0]["platformSpecificData"], {"contentType": "story"})

    def test_story_drops_the_caption_with_a_warning(self):
        proc, payload = self.story_dry(self.story_png, "--caption", "nobody will see this")
        self.assertEqual(payload["content"], "")
        self.assertIn("no caption", proc.stderr)

    def test_story_2x_render_is_not_caught_by_the_4k_video_gate(self):
        self.story_dry(self.story_2x)

    def test_story_off_ratio_media_warns_but_posts(self):
        proc, _ = self.story_dry(self.wide_jpg)
        self.assertIn("1920x1080", proc.stderr)

    def test_story_with_other_platforms_is_refused(self):
        proc = self.run_script(self.story_png, "--ig-story", "--platforms", "instagram,tiktok")
        self.assert_refused_before_any_network(proc, "story only")

    def test_story_with_collaborators_is_refused(self):
        proc = self.run_script(self.story_png, "--ig-story", "--ig-collaborators", "somebrand")
        self.assert_refused_before_any_network(proc, "collaborators")

    def test_story_video_over_60s_is_refused(self):
        proc = self.run_script(self.long_clip, "--ig-story")
        self.assert_refused_before_any_network(proc, "60 seconds")

    def test_story_video_over_100mb_is_refused(self):
        proc = self.run_script(self.big_story, "--ig-story")
        self.assert_refused_before_any_network(proc, "100 mb")

    def test_story_unsupported_format_is_refused(self):
        proc = self.run_script(self.heic, "--ig-story")
        self.assert_refused_before_any_network(proc, ".heic")

    def test_story_image_uploads_and_posts(self):
        proc = self.run_script(self.story_png, "--ig-story")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        presign = [json.loads(b) for m, p, b in MockZernio.state["requests"] if p == "/media/presign"][0]
        self.assertEqual(presign["contentType"], "image/png")
        payload = MockZernio.state["payloads"][0]
        self.assertTrue(payload["publishNow"])
        self.assertEqual(payload["mediaItems"][0]["type"], "image")
        self.assertEqual([t["platform"] for t in payload["platforms"]], ["instagram"])
        self.assertEqual(payload["platforms"][0]["platformSpecificData"], {"contentType": "story"})
        self.assertEqual(self.json_out(proc)["platforms"], ["instagram"])

    def test_story_can_be_scheduled(self):
        due = self.local_due(days=1)
        proc = self.run_script(self.story_clip, "--ig-story", "--mode", "customScheduled", "--due-at", due)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = MockZernio.state["payloads"][0]
        self.assertEqual(payload["scheduledFor"], due)
        self.assertEqual(payload["platforms"][0]["platformSpecificData"], {"contentType": "story"})

    # --- story sets: order -------------------------------------------------

    def creates(self):
        return [p for m, p, b in MockZernio.state["requests"] if m == "POST" and p == "/posts"]

    def seed_story(self, status, due):
        """A Story post already in Zernio, scheduled or in flight, at `due`."""
        utc = due.astimezone(ZoneInfo("UTC")).isoformat().replace("+00:00", "Z")
        MockZernio.state["posts"]["f" * 24] = {
            "_id": "f" * 24, "content": "", "createdAt": utc, "scheduledFor": utc, "status": status,
            "mediaItems": [], "platforms": [{"platform": "instagram", "status": "pending",
                                             "platformSpecificData": {"contentType": "story"}}],
        }

    def test_story_set_posts_each_story_only_after_the_one_before_is_live(self):
        # 2026-11-27: three Stories scheduled a minute apart went up in reverse.
        MockZernio.state.update(create="pending", publish_on_get=True)
        files = [self.story_png, self.story_clip, self.story_2x]
        proc = self.run_script(*files, "--ig-story")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        stories = self.json_out(proc)["stories"]
        self.assertEqual([s["media"] for s in stories], [str(f) for f in files])
        self.assertTrue(all(s["result"]["platforms"][0]["status"] == "published" for s in stories))
        # Every create after the first comes after a poll that saw the previous one live.
        reqs = [(m, p) for m, p, b in MockZernio.state["requests"]]
        posts = [i for i, r in enumerate(reqs) if r == ("POST", "/posts")]
        self.assertEqual(len(posts), 3)
        for n, (prev, nxt) in enumerate(zip(posts, posts[1:]), 1):
            self.assertIn(("GET", f"/posts/{n:024x}"), reqs[prev:nxt])
        media = [p["mediaItems"][0]["url"].rsplit("/", 1)[-1] for p in MockZernio.state["payloads"]]
        self.assertEqual(media, [f.name for f in files])
        self.assertTrue(all(p["publishNow"] for p in MockZernio.state["payloads"]))

    def test_story_set_stops_at_a_story_that_fails(self):
        MockZernio.state.update(create="pending", fail_on_get=True)
        proc = self.run_script(self.story_png, self.story_clip, self.story_2x, "--ig-story")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertEqual(len(self.creates()), 1, "nothing may post after a failed Story")
        self.assertIn("Media processing failed", proc.stderr)
        self.assertIn(f"{self.story_clip.name}, {self.story_2x.name}", proc.stderr)

    def test_story_set_that_errors_midway_still_says_what_posted(self):
        # A re-run of the whole set would post the live ones again, so the record must survive an error.
        MockZernio.state.update(create="pending", publish_on_get=True, refuse_creates_after=1)
        proc = self.run_script(self.story_png, self.story_clip, self.story_2x, "--ig-story")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        stories = self.json_out(proc)["stories"]
        self.assertEqual([(s["order"], s["live"]) for s in stories], [(1, True)])
        self.assertIn(f"Posted: {self.story_png.name}", proc.stderr)
        self.assertIn(f"Not posted: {self.story_2x.name}", proc.stderr)
        self.assertIn("may have posted", proc.stderr)
        held = self.tmp / ".cache" / "auto-poster" / "held-story-sets.json"
        self.assertEqual(json.loads(held.read_text()), [], "a finished set must leave the registry")

    def test_story_near_a_held_set_is_refused(self):
        # A held set lives only in its process until its time, so Zernio can't show it to the guard.
        due = datetime.now(ZoneInfo(TZ)).replace(second=0, microsecond=0) + timedelta(days=1)
        held = self.tmp / ".cache" / "auto-poster" / "held-story-sets.json"
        held.parent.mkdir(parents=True, exist_ok=True)
        held.write_text(json.dumps([{"pid": os.getpid(), "start": due.isoformat(),
                                     "end": (due + timedelta(minutes=45)).isoformat(), "files": ["a.mp4", "b.mp4"]}]))
        proc = self.run_script(self.story_clip, "--ig-story", "--mode", "customScheduled",
                               "--due-at", (due + timedelta(minutes=50)).strftime("%Y-%m-%dT%H:%M:00"))
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("held on this machine", proc.stderr)
        self.assertEqual(self.creates(), [])
        # A held set whose process is gone no longer blocks anything.
        held.write_text(json.dumps([{"pid": 999999, "start": due.isoformat(),
                                     "end": (due + timedelta(minutes=45)).isoformat(), "files": ["a.mp4"]}]))
        proc = self.run_script(self.story_clip, "--ig-story", "--mode", "customScheduled",
                               "--due-at", (due + timedelta(minutes=50)).strftime("%Y-%m-%dT%H:%M:00"))
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_story_set_checks_every_file_before_uploading(self):
        proc = self.run_script(self.story_png, self.long_clip, "--ig-story")
        self.assert_refused_before_any_network(proc, "60 seconds")

    def test_story_set_dry_run_lists_the_order_without_network(self):
        due = self.local_due(days=1)
        proc = self.run_script(self.story_png, self.story_clip, "--ig-story", "--dry-run",
                               "--mode", "customScheduled", "--due-at", due)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = self.json_out(proc)
        self.assertTrue(out["scheduled_local"])
        self.assertEqual([s["order"] for s in out["stories"]], [1, 2])
        # Held locally, so each one goes to Zernio as publish-now at the due time.
        self.assertTrue(all(s["payload"].get("publishNow") for s in out["stories"]))
        self.assertTrue(all("scheduledFor" not in s["payload"] for s in out["stories"]))
        self.assertEqual(MockZernio.state["requests"], [])

    def test_story_set_refuses_queue_and_draft(self):
        for mode in ("addToQueue", "draft"):
            MockZernio.state["requests"] = []
            proc = self.run_script(self.story_png, self.story_clip, "--ig-story", "--mode", mode)
            self.assert_refused_before_any_network(proc, "out of order")

    def test_several_files_need_ig_story(self):
        proc = self.run_script(self.vert, self.vert, "--caption", "x")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--ig-story", proc.stderr)
        self.assertEqual(MockZernio.state["requests"], [])

    def test_story_scheduled_near_another_story_is_refused(self):
        due = datetime.now(ZoneInfo(TZ)).replace(second=0, microsecond=0) + timedelta(days=1)
        self.seed_story("scheduled", due + timedelta(minutes=1))
        proc = self.run_script(self.story_clip, "--ig-story", "--mode", "customScheduled",
                               "--due-at", due.strftime("%Y-%m-%dT%H:%M:00"))
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("one set", proc.stderr.lower())
        self.assertEqual(self.creates(), [])
        self.assertFalse([p for m, p, b in MockZernio.state["requests"] if p == "/media/presign"])

    def test_story_while_another_is_processing_is_refused(self):
        self.seed_story("publishing", datetime.now(ZoneInfo("UTC")) - timedelta(minutes=2))
        proc = self.run_script(self.story_png, "--ig-story")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertEqual(self.creates(), [])

    def test_story_45_minutes_from_another_is_allowed(self):
        due = datetime.now(ZoneInfo(TZ)).replace(second=0, microsecond=0) + timedelta(days=1)
        self.seed_story("scheduled", due + timedelta(minutes=45))
        proc = self.run_script(self.story_clip, "--ig-story", "--mode", "customScheduled",
                               "--due-at", due.strftime("%Y-%m-%dT%H:%M:00"))
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_single_story_waits_until_live(self):
        # Without this, two back-to-back Story calls race each other at Instagram.
        MockZernio.state.update(create="pending", publish_on_get=True)
        proc = self.run_script(self.story_png, "--ig-story")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.json_out(proc)["result"]["platforms"][0]["status"], "published")

    def test_reel_payload_carries_no_story_flag(self):
        proc = self.run_script(self.vert, "--caption", "x", "--platforms", "instagram", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("platformSpecificData", self.json_out(proc)["payload"]["platforms"][0])

    # --- env ------------------------------------------------------------

    def test_list_accounts_line_pasted_verbatim_still_parses(self):
        # --list-accounts prints `KEY=id    # platform: name`; pasting that
        # line as-is must not smuggle the comment into the account id.
        env = self.tmp / "comment.env"
        env.write_text(self.env.read_text() + f"ZERNIO_ACCOUNT_TIKTOK={'9' * 24}    # tiktok: Some Name\n")
        proc = self.run_script(self.vert, "--caption", "x", "--platforms", "tiktok", "--dry-run", env_file=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.json_out(proc)["payload"]["platforms"][0]["accountId"], "9" * 24)


if __name__ == "__main__":
    unittest.main(verbosity=2)
