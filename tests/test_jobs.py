import threading
import time

from najizni.jobs import DONE, FAILED, PAUSED, RUNNING, STOPPED, WAITING, JobManager


def blocking_task(gate: threading.Event, steps=3):
    """A task that waits for `gate` between steps and saves where it got to."""
    progress = {"step": 0}

    def run(job):
        while progress["step"] < steps:
            if job.should_stop():
                return None
            gate.wait(5)
            progress["step"] += 1
            job.progress(progress["step"], steps)
        return "finished"
    return run, progress


def until(cond, timeout=5):
    end = time.monotonic() + timeout
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    assert cond()


def test_runs_and_reports_result():
    changes = []
    done = []
    m = JobManager(on_change=lambda: changes.append(1), on_done=done.append)
    job = m.submit("Lecture 1", "summarize", "item-1", lambda j: (j.progress(1, 1), "ok")[1])
    m.wait()
    assert job.state == DONE and job.result == "ok" and job.fraction == 1.0
    assert changes and done == [job]


def test_parallel_limit_and_queue():
    gate = threading.Event()
    m = JobManager(max_parallel=2)
    jobs = [m.submit(f"f{i}", "summarize", f"item-{i}", blocking_task(gate)[0]) for i in range(3)]
    until(lambda: [j.state for j in jobs] == [RUNNING, RUNNING, WAITING])
    gate.set()
    m.wait()
    assert all(j.state == DONE for j in jobs)


def test_only_one_transcription_at_a_time():
    gate = threading.Event()
    m = JobManager(max_parallel=3)
    a = m.submit("a", "transcribe", "item-a", blocking_task(gate)[0])
    b = m.submit("b", "transcribe", "item-b", blocking_task(gate)[0])
    c = m.submit("c", "exam", "item-c", blocking_task(gate)[0])
    until(lambda: (a.state, b.state, c.state) == (RUNNING, WAITING, RUNNING))
    gate.set()
    m.wait()
    assert b.state == DONE


def test_same_task_for_same_file_is_not_started_twice():
    gate = threading.Event()
    m = JobManager()
    a = m.submit("a", "summarize", "item-a", blocking_task(gate)[0])
    assert m.submit("a", "summarize", "item-a", blocking_task(gate)[0]) is a
    assert m.submit("a", "exam", "item-a", blocking_task(gate)[0]) is not a
    gate.set()
    m.wait()


def test_pause_then_resume_continues():
    gate = threading.Event()
    m = JobManager()
    run, progress = blocking_task(gate, steps=3)
    job = m.submit("a", "summarize", "item-a", run)
    until(lambda: job.state == RUNNING)
    m.pause(job.id)
    gate.set()
    until(lambda: job.state == PAUSED)
    assert progress["step"] == 1  # stopped at the next checkpoint
    assert m.overall_progress() is None
    m.resume(job.id)
    m.wait()
    assert job.state == DONE and progress["step"] == 3


def test_stop_waiting_job_and_remove():
    gate = threading.Event()
    m = JobManager(max_parallel=1)
    a = m.submit("a", "summarize", "item-a", blocking_task(gate)[0])
    b = m.submit("b", "summarize", "item-b", blocking_task(gate)[0])
    m.stop(b.id)
    assert b.state == STOPPED
    m.remove(a.id)  # running: not removed
    assert a in m.jobs
    gate.set()
    m.wait()
    m.clear_finished()
    assert m.jobs == []


def test_failure_is_shown():
    def boom(job):
        raise RuntimeError("Ollama is not running.")
    m = JobManager()
    job = m.submit("a", "chat", "item-a", boom)
    m.wait()
    assert job.state == FAILED and job.error == "Ollama is not running."
    m.resume(job.id)  # try again
    m.wait()
    assert job.state == FAILED


def test_overall_progress_and_eta():
    gate = threading.Event()
    m = JobManager()
    job = m.submit("a", "summarize", "item-a", blocking_task(gate, steps=4)[0])
    until(lambda: job.state == RUNNING)
    job.progress(1, 4)
    assert m.overall_progress() == 0.25
    job.started -= 30  # 30 s for a quarter: about 90 s left
    assert 85 < job.eta_seconds() < 95
    gate.set()
    m.wait()


def test_wait_includes_the_done_hook():
    """wait() must not return between "done" and the next step being queued."""
    import threading as _t

    hook_started, release = _t.Event(), _t.Event()
    finished = []

    def on_done(job):
        hook_started.set()
        release.wait(2)
        finished.append(job.id)

    m = JobManager(on_done=on_done)
    m.submit("Lecture 1", "summarize", "item-1", lambda j: "ok")
    assert hook_started.wait(2)
    waiter = _t.Thread(target=m.wait)
    waiter.start()
    waiter.join(0.2)
    assert waiter.is_alive()  # still waiting while the hook runs
    release.set()
    waiter.join(2)
    assert not waiter.is_alive() and finished == [1]
