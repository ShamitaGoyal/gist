"""Run one ingestion job at a time in this process.

The upload route saves the PDF and enqueues the existing ingestion service.
A second submit for a document that is already queued or running is ignored.
"""

import logging
import queue
import threading
import time

from app.services.ingestion_service import IngestionError


logger = logging.getLogger("gist.ingestion")


class IngestionQueue:
    def __init__(self, ingestion):
        self.ingestion = ingestion
        self._queue = queue.Queue()
        self._lock = threading.Lock()
        self._pending = set()
        self._worker = threading.Thread(
            target=self._run,
            name="gist-ingestion",
            daemon=True,
        )
        self._worker.start()

    def submit(self, pdf_path, document_id):
        """Enqueue one document. Return False when that id is already queued."""

        with self._lock:
            if document_id in self._pending:
                return False
            self._pending.add(document_id)
        self._queue.put((str(pdf_path), document_id))
        return True

    def wait(self, timeout=120):
        """Block until queued jobs finish or the timeout elapses."""

        deadline = time.perf_counter() + timeout
        while True:
            with self._lock:
                busy = bool(self._pending) or self._queue.unfinished_tasks
            if not busy:
                return True
            if time.perf_counter() >= deadline:
                return False
            time.sleep(0.01)

    def _run(self):
        while True:
            pdf_path, document_id = self._queue.get()
            try:
                self.ingestion.ingest_document(pdf_path, document_id)
            except IngestionError:
                logger.exception("Ingestion failed for document %s", document_id)
            except Exception as exc:
                logger.exception("Ingestion failed for document %s", document_id)
                self._record_unexpected(document_id, pdf_path, exc)
            finally:
                with self._lock:
                    self._pending.discard(document_id)
                self._queue.task_done()

    def _record_unexpected(self, document_id, pdf_path, exc):
        try:
            record = self.ingestion.registry.get_document(document_id)
        except Exception:
            record = None
        if record is not None and record.get("ingestion_status") != "processing":
            return
        try:
            self.ingestion.registry.record_failure(document_id, pdf_path, exc)
        except Exception:
            logger.exception("Could not record ingestion failure for %s", document_id)
