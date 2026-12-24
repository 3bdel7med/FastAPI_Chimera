from __future__ import annotations

import asyncio

from fast_chimera.api.jobs import JobReporter, JobStore


def test_job_store_creates_public_job() -> None:
    store = JobStore()
    job = store.create("build")
    assert store.get(job.id) is job
    assert job.public()["status"] == "queued"
    assert job.public()["kind"] == "build"


def test_job_reporter_records_engine_events() -> None:
    async def scenario() -> None:
        job = JobStore().create("build")
        reporter = JobReporter(job)

        class Spec:
            path = "app/main.py"

        reporter.file_started(Spec())
        reporter.check("syntax", True)
        await asyncio.sleep(0)
        assert [event["event"] for event in job.events] == ["file_started", "check"]
        assert job.events[0]["path"] == "app/main.py"

    asyncio.run(scenario())
