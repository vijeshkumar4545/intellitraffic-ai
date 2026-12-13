"""End-to-end Django integration test: upload -> worker AI analysis -> DB -> dashboard & CSV."""

import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accounts.models import SystemSettings
from alerts.models import Alert
from detection.models import TrafficRecord, VehicleDetection
from detection.services.worker_runner import process_single_job
from videos.models import AnalysisResult, ProcessingJob, VideoUpload


class EndToEndWorkflowTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="intellitraffic_test_media_")
        self.user = User.objects.create_user(
            username="operator1", password="StrongTestPassword123!"
        )
        self.client = Client()
        self.client.force_login(self.user)

    def tearDown(self):
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_full_upload_process_dashboard_analytics_and_delete(self):
        sample_path = Path(settings.BASE_DIR) / "sample_data" / "road_traffic_sample.mp4"
        self.assertTrue(sample_path.exists())

        with override_settings(MEDIA_ROOT=Path(self.temp_media), AUTO_START_WORKER=False):
            # 1. Configure settings via UI
            resp_set = self.client.post(
                reverse("accounts:settings"),
                {
                    "model_variant": "yolox_tiny",
                    "confidence_threshold": 0.35,
                    "nms_threshold": 0.45,
                    "frame_skip": 4,
                    "max_output_width": 640,
                    "low_max_vehicles": 3,
                    "medium_max_vehicles": 8,
                    "medium_occupancy_threshold": 0.10,
                    "high_occupancy_threshold": 0.20,
                },
            )
            self.assertEqual(resp_set.status_code, 302)
            self.assertEqual(SystemSettings.get_active().frame_skip, 4)

            # 2. Upload real sample video
            with open(sample_path, "rb") as fh:
                upload = SimpleUploadedFile(
                    "road_traffic_sample.mp4", fh.read(), content_type="video/mp4"
                )
            resp_up = self.client.post(
                reverse("videos:api_upload"),
                {
                    "video_file": upload,
                    "title": "Highway Test Clip",
                    "counting_line_y_ratio": "0.60",
                    "counting_line_direction": "both",
                },
            )
            self.assertEqual(resp_up.status_code, 200)
            up_json = resp_up.json()
            self.assertTrue(up_json["ok"])
            video_id = up_json["data"]["video_id"]

            # 3. Enqueue analysis job
            resp_start = self.client.post(
                reverse("videos:api_start", kwargs={"video_id": video_id}),
                {"counting_line_y_ratio": "0.60", "counting_line_direction": "both"},
            )
            self.assertEqual(resp_start.status_code, 200)
            job_id = resp_start.json()["data"]["job"]["id"]

            # 4. Run background worker job directly (synchronous deterministic execution)
            process_single_job(job_id)

            job = ProcessingJob.objects.get(pk=job_id)
            self.assertEqual(job.status, "completed", msg=job.error_message)
            self.assertEqual(job.progress_percent, 100)

            video = VideoUpload.objects.get(pk=video_id)
            self.assertTrue(bool(video.processed_file.name))
            self.assertTrue(Path(video.processed_file.path).exists())

            analysis = AnalysisResult.objects.get(job=job)
            self.assertGreater(analysis.total_vehicles, 0)
            self.assertGreater(VehicleDetection.objects.filter(analysis=analysis).count(), 0)
            self.assertGreater(TrafficRecord.objects.filter(analysis=analysis).count(), 0)

            # 5. Poll status API (simulates returning to Video Analysis page)
            resp_stat = self.client.get(
                reverse("videos:api_status", kwargs={"video_id": video_id})
            )
            self.assertEqual(resp_stat.status_code, 200)
            self.assertEqual(resp_stat.json()["data"]["job"]["status"], "completed")

            # 6. Verify all 9 dashboard pages return HTTP 200 with real DB data
            pages = [
                reverse("dashboard:overview"),
                reverse("videos:analysis"),
                reverse("videos:analysis_detail", kwargs={"video_id": video_id}),
                reverse("detection:monitoring"),
                reverse("analytics:traffic"),
                reverse("analytics:density"),
                reverse("alerts:list"),
                reverse("videos:history"),
                reverse("analytics:reports"),
                reverse("accounts:settings"),
            ]
            for url in pages:
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200, msg=f"Failed loading {url}")

            # 7. Verify analytics filters & CSV exports
            for csv_type in ("analyses", "daily", "detections", "alerts"):
                r_csv = self.client.get(
                    f"{reverse('analytics:export_csv')}?type={csv_type}&category=car"
                )
                self.assertEqual(r_csv.status_code, 200)
                self.assertIn("text/csv", r_csv["Content-Type"])

            # 8. Verify processed video download AND authenticated protected media streaming + Range
            r_dl = self.client.get(
                reverse("videos:download", kwargs={"video_id": video_id})
            )
            self.assertEqual(r_dl.status_code, 200)
            r_dl.close()

            r_media = self.client.get(video.processed_file.url)
            self.assertEqual(r_media.status_code, 200)
            r_media.close()

            r_range = self.client.get(
                video.processed_file.url, HTTP_RANGE="bytes=0-1023"
            )
            self.assertEqual(r_range.status_code, 206)
            self.assertIn("bytes 0-1023/", r_range["Content-Range"])
            r_range.close()

            # Other users must NOT be able to access someone else's media
            other = User.objects.create_user(username="other_op", password="OtherStrongPassword123!")
            other_client = Client()
            other_client.force_login(other)
            r_forbidden = other_client.get(video.processed_file.url)
            self.assertEqual(r_forbidden.status_code, 404)

            # Healthcheck endpoint
            r_health = Client().get("/health/")
            self.assertEqual(r_health.status_code, 200)
            self.assertEqual(r_health.json(), {"status": "ok"})

            # 9. Verify alert acknowledgment if any alert generated
            alert = Alert.objects.filter(analysis=analysis).first()
            if alert:
                r_ack = self.client.post(
                    reverse("alerts:acknowledge", kwargs={"alert_id": alert.pk})
                )
                self.assertEqual(r_ack.status_code, 302)
                alert.refresh_from_db()
                self.assertTrue(alert.is_acknowledged)

            # 10. Verify video deletion removes DB records & files
            processed_disk_path = Path(video.processed_file.path)
            r_del = self.client.post(
                reverse("videos:delete", kwargs={"video_id": video_id})
            )
            self.assertEqual(r_del.status_code, 302)
            self.assertFalse(VideoUpload.objects.filter(pk=video_id).exists())
            self.assertFalse(processed_disk_path.exists())

    def test_cancel_queued_job(self):
        sample_path = Path(settings.BASE_DIR) / "sample_data" / "road_traffic_sample.mp4"
        with override_settings(MEDIA_ROOT=Path(self.temp_media), AUTO_START_WORKER=False):
            with open(sample_path, "rb") as fh:
                upload = SimpleUploadedFile(
                    "road_traffic_sample.mp4", fh.read(), content_type="video/mp4"
                )
            resp_up = self.client.post(
                reverse("videos:api_upload"),
                {"video_file": upload, "title": "Cancel Test"},
            )
            video_id = resp_up.json()["data"]["video_id"]
            resp_start = self.client.post(
                reverse("videos:api_start", kwargs={"video_id": video_id})
            )
            job_id = resp_start.json()["data"]["job"]["id"]
            resp_cancel = self.client.post(
                reverse("videos:api_cancel", kwargs={"job_id": job_id})
            )
            self.assertEqual(resp_cancel.status_code, 200)
            self.assertEqual(resp_cancel.json()["data"]["job"]["status"], "cancelled")
